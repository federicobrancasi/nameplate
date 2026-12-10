// The wind tunnel: a 2D lattice-Boltzmann (D2Q9) flow past the dot-matrix name.
//
//   cc -O3 -pthread -o lbm lbm.c -lm
//   ./lbm mask out NX NY U TAU CS SPONGE_X SPONGE_TAU WARM SAMPLES STEPS_PER_SAMPLE CX CY CW CH RAMP THREADS
//
// Inflow from the left at speed U, a zero-gradient outlet on the right behind a sponge layer that damps the wake,
// and free-slip walls top and bottom. The letters are solid (half-way bounce-back). Regularized BGK collision with
// a Smagorinsky eddy viscosity, stable at low viscosity. The inflow ramps up over RAMP steps, with a small, brief
// sideways nudge that breaks the symmetry so the wakes start shedding sooner. After WARM steps, the velocity in the
// crop rectangle (cells) is written every STEPS_PER_SAMPLE steps as float16 [ux plane, uy plane], in lattice units.
// Rows are shared out between THREADS POSIX threads.
#include <math.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static const int CX[9] = {0, 1, 0, -1, 0, 1, -1, -1, 1};
static const int CY[9] = {0, 0, 1, 0, -1, 1, 1, -1, -1};
static const int OPP[9] = {0, 3, 4, 1, 2, 7, 8, 5, 6};
static const int MIRY[9] = {0, 1, 4, 3, 2, 8, 7, 6, 5};  // same cx, flipped cy
static const float W[9] = {4.f / 9, 1.f / 9, 1.f / 9, 1.f / 9, 1.f / 9, 1.f / 36, 1.f / 36, 1.f / 36, 1.f / 36};

static int NX, NY, CW, CH, CXO, CYO, K, NT;
static long WARM, SAMPLES, RAMP;
static float U, CS;
static float *fa, *fb, *taus;
static uint8_t *solid;
static uint16_t *buf;
static FILE *out;
static time_t w0;

static inline void feq(float rho, float ux, float uy, float *o) {
	float uu = 1.5f * (ux * ux + uy * uy);
	for (int i = 0; i < 9; i++) {
		float cu = 3.f * (CX[i] * ux + CY[i] * uy);
		o[i] = W[i] * rho * (1.f + cu + 0.5f * cu * cu - uu);
	}
}

// float -> IEEE half, round to nearest (velocities here are small and finite)
static inline uint16_t h16(float f) {
	uint32_t x;
	memcpy(&x, &f, 4);
	uint32_t sign = (x >> 16) & 0x8000u, mant = x & 0x7fffffu;
	int e = (int)((x >> 23) & 0xff) - 127 + 15;
	if (e >= 31) return (uint16_t)(sign | 0x7c00u);
	if (e <= 0) {
		if (e < -10) return (uint16_t)sign;
		mant |= 0x800000u;
		int shift = 14 - e;
		uint32_t h = mant >> shift;
		if ((mant >> (shift - 1)) & 1u) h++;
		return (uint16_t)(sign | h);
	}
	uint32_t h = sign | ((uint32_t)e << 10) | (mant >> 13);
	if (mant & 0x1000u) h++;
	return (uint16_t)h;
}

// One cell the general way: walls, the inlet and outlet, and bounce-back next to the letters.
static void cell(const float *src, float *dst, int x, int y, const float *fin) {
	size_t N = (size_t)NX * NY, k = (size_t)y * NX + x;
	float f[9], fe[9];
	if (solid[k]) {
		for (int i = 0; i < 9; i++) dst[i * N + k] = 0.f;
		return;
	}
	for (int i = 0; i < 9; i++) {
		int xs = x - CX[i], ys = y - CY[i], ii = i;
		if (ys < 0 || ys >= NY) {  // free-slip wall: specular reflection
			ys = y;
			ii = MIRY[i];
		}
		if (xs < 0) { f[i] = fin[i]; continue; }
		if (xs >= NX) { f[i] = src[i * N + k]; continue; }
		size_t ks = (size_t)ys * NX + xs;
		f[i] = solid[ks] ? src[OPP[i] * N + k] : src[ii * N + ks];
	}
	float rho = 0, mx = 0, my = 0;
	for (int i = 0; i < 9; i++) {
		rho += f[i];
		mx += f[i] * CX[i];
		my += f[i] * CY[i];
	}
	float ux = mx / rho, uy = my / rho;
	feq(rho, ux, uy, fe);
	float pxx = 0, pxy = 0, pyy = 0;
	for (int i = 0; i < 9; i++) {
		float d = f[i] - fe[i];
		pxx += d * CX[i] * CX[i];
		pxy += d * CX[i] * CY[i];
		pyy += d * CY[i] * CY[i];
	}
	float q = sqrtf(pxx * pxx + 2.f * pxy * pxy + pyy * pyy);
	float t0 = taus[x];
	float tau = 0.5f * (t0 + sqrtf(t0 * t0 + 18.f * 1.41421356f * CS * CS * q / rho));
	float keep = 1.f - 1.f / tau;
	// regularized collision: keep only the second-order (stress) part of the non-equilibrium populations
	for (int i = 0; i < 9; i++) {
		float qxx = CX[i] * CX[i] - 1.f / 3.f, qyy = CY[i] * CY[i] - 1.f / 3.f, qxy = (float)(CX[i] * CY[i]);
		float fneq = 4.5f * W[i] * (qxx * pxx + 2.f * qxy * pxy + qyy * pyy);
		dst[i * N + k] = fe[i] + keep * fneq;
	}
}

// Cells x0..x1-1 of row y that are fluid, with only fluid neighbours, away from the domain's edges: the same
// collision written so the compiler can vectorize it.
static void plain(const float *src, float *dst, int y, int x0, int x1) {
	size_t N = (size_t)NX * NY, row = (size_t)y * NX;
	const float *restrict s0 = src + row, *restrict s1 = src + N + row - 1, *restrict s2 = src + 2 * N + row - NX,
		*restrict s3 = src + 3 * N + row + 1, *restrict s4 = src + 4 * N + row + NX, *restrict s5 = src + 5 * N + row - NX - 1,
		*restrict s6 = src + 6 * N + row - NX + 1, *restrict s7 = src + 7 * N + row + NX + 1, *restrict s8 = src + 8 * N + row + NX - 1;
	float *restrict d0 = dst + row, *restrict d1 = dst + N + row, *restrict d2 = dst + 2 * N + row, *restrict d3 = dst + 3 * N + row,
		*restrict d4 = dst + 4 * N + row, *restrict d5 = dst + 5 * N + row, *restrict d6 = dst + 6 * N + row,
		*restrict d7 = dst + 7 * N + row, *restrict d8 = dst + 8 * N + row;
	const float *restrict tx = taus;
	const float w0 = 4.f / 9, w1 = 1.f / 9, w2 = 1.f / 36, c = 18.f * 1.41421356f * CS * CS;
	for (int x = x0; x < x1; x++) {
		float f0 = s0[x], f1 = s1[x], f2 = s2[x], f3 = s3[x], f4 = s4[x], f5 = s5[x], f6 = s6[x], f7 = s7[x], f8 = s8[x];
		float rho = f0 + f1 + f2 + f3 + f4 + f5 + f6 + f7 + f8;
		float ir = 1.f / rho;
		float ux = (f1 - f3 + f5 - f6 - f7 + f8) * ir, uy = (f2 - f4 + f5 + f6 - f7 - f8) * ir;
		// the non-equilibrium stress, from the second moments of f and of the equilibrium
		float pxx = f1 + f3 + f5 + f6 + f7 + f8 - rho * (1.f / 3.f + ux * ux);
		float pyy = f2 + f4 + f5 + f6 + f7 + f8 - rho * (1.f / 3.f + uy * uy);
		float pxy = f5 - f6 + f7 - f8 - rho * ux * uy;
		float q = sqrtf(pxx * pxx + 2.f * pxy * pxy + pyy * pyy);
		float t0 = tx[x];
		float tau = 0.5f * (t0 + sqrtf(t0 * t0 + c * q * ir));
		float keep = 1.f - 1.f / tau;
		float uu = 1.5f * (ux * ux + uy * uy), base = 1.f - uu;
		float ax = 3.f * ux, ay = 3.f * uy, ap = ax + ay, am = ax - ay;
		float nxx = keep * 4.5f * (2.f / 3.f * pxx - 1.f / 3.f * pyy), nyy = keep * 4.5f * (2.f / 3.f * pyy - 1.f / 3.f * pxx);
		float n0 = keep * 4.5f * (-1.f / 3.f) * (pxx + pyy);
		float nd = keep * 4.5f * (2.f / 3.f * (pxx + pyy)), nx2 = keep * 4.5f * 2.f * pxy;
		d0[x] = w0 * (rho * base + n0);
		d1[x] = w1 * (rho * (base + ax + 0.5f * ax * ax) + nxx);
		d3[x] = w1 * (rho * (base - ax + 0.5f * ax * ax) + nxx);
		d2[x] = w1 * (rho * (base + ay + 0.5f * ay * ay) + nyy);
		d4[x] = w1 * (rho * (base - ay + 0.5f * ay * ay) + nyy);
		d5[x] = w2 * (rho * (base + ap + 0.5f * ap * ap) + nd + nx2);
		d7[x] = w2 * (rho * (base - ap + 0.5f * ap * ap) + nd + nx2);
		d6[x] = w2 * (rho * (base - am + 0.5f * am * am) + nd - nx2);
		d8[x] = w2 * (rho * (base + am + 0.5f * am * am) + nd - nx2);
	}
}

// Row y: the plain runs between the cells that need the general treatment.
static uint8_t *special;
static void rows(const float *src, float *dst, int y0, int y1, const float *fin) {
	for (int y = y0; y < y1; y++) {
		const uint8_t *sp = special + (size_t)y * NX;
		int x = 0;
		while (x < NX) {
			if (sp[x]) { cell(src, dst, x, y, fin); x++; continue; }
			int e = x;
			while (e < NX && !sp[e]) e++;
			plain(src, dst, y, x, e);
			x = e;
		}
	}
}

// A reusable barrier (macOS has no pthread_barrier_t).
static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv = PTHREAD_COND_INITIALIZER;
static int waiting;
static unsigned gen;
static void barrier(void) {
	pthread_mutex_lock(&mu);
	unsigned g = gen;
	if (++waiting == NT) {
		waiting = 0;
		gen++;
		pthread_cond_broadcast(&cv);
	} else
		while (g == gen) pthread_cond_wait(&cv, &mu);
	pthread_mutex_unlock(&mu);
}

static void *worker(void *arg) {
	int id = (int)(intptr_t)arg;
	int y0 = (int)((long)NY * id / NT), y1 = (int)((long)NY * (id + 1) / NT);
	int c0 = (int)((long)CH * id / NT), c1 = (int)((long)CH * (id + 1) / NT);
	size_t N = (size_t)NX * NY;
	long total = WARM + SAMPLES * K;
	float fin[9];
	for (long t = 0; t < total; t++) {
		const float *src = (t & 1) ? fb : fa;
		float *dst = (t & 1) ? fa : fb;
		float r = t < RAMP ? (float)t / (float)RAMP : 1.f;
		float vy = t < 2 * RAMP ? 0.06f * U * sinf((float)t * 6.3f / (float)RAMP) : 0.f;
		feq(1.f, U * r * r * (3.f - 2.f * r), vy, fin);
		rows(src, dst, y0, y1, fin);
		barrier();
		if (t >= WARM && (t - WARM) % K == K - 1) {
			for (int j = c0; j < c1; j++)
				for (int i = 0; i < CW; i++) {
					size_t k = (size_t)(CYO + j) * NX + (CXO + i);
					float rho = 0, mx = 0, my = 0;
					if (!solid[k])
						for (int q = 0; q < 9; q++) {
							float v = dst[q * N + k];
							rho += v; mx += v * CX[q]; my += v * CY[q];
						}
					buf[(size_t)j * CW + i] = h16(rho > 0 ? mx / rho : 0.f);
					buf[(size_t)CW * CH + (size_t)j * CW + i] = h16(rho > 0 ? my / rho : 0.f);
				}
			barrier();
			if (id == 0) fwrite(buf, sizeof(uint16_t), (size_t)2 * CW * CH, out);
		}
		if (id == 0 && t % 4000 == 0) {
			float umax = 0;
			for (size_t k = 0; k < N; k += 7) {
				if (solid[k]) continue;
				float rho = 0, mx = 0, my = 0;
				for (int q = 0; q < 9; q++) { float v = dst[q * N + k]; rho += v; mx += v * CX[q]; my += v * CY[q]; }
				if (!isfinite(rho)) { fprintf(stderr, "lbm: diverged at step %ld\n", t); exit(2); }
				float u = sqrtf(mx * mx + my * my) / rho;
				if (u > umax) umax = u;
			}
			fprintf(stderr, "lbm: step %ld/%ld  umax %.4f  %lds\n", t, total, umax, (long)(time(NULL) - w0));
		}
	}
	return NULL;
}

int main(int argc, char **argv) {
	if (argc < 19) {
		fprintf(stderr, "usage: lbm mask out NX NY U TAU CS SPONGE_X SPONGE_TAU WARM SAMPLES K CX CY CW CH RAMP THREADS\n");
		return 1;
	}
	NX = atoi(argv[3]);
	NY = atoi(argv[4]);
	U = (float)atof(argv[5]);
	float tau0 = (float)atof(argv[6]);
	CS = (float)atof(argv[7]);
	int spx = atoi(argv[8]);
	float sptau = (float)atof(argv[9]);
	WARM = atol(argv[10]);
	SAMPLES = atol(argv[11]);
	K = atoi(argv[12]);
	CXO = atoi(argv[13]); CYO = atoi(argv[14]); CW = atoi(argv[15]); CH = atoi(argv[16]);
	RAMP = atol(argv[17]);
	NT = atoi(argv[18]);
	if (NT < 1) NT = 1;
	if (NT > NY) NT = NY;
	size_t N = (size_t)NX * NY;

	solid = malloc(N);
	FILE *mf = fopen(argv[1], "rb");
	if (!mf || fread(solid, 1, N, mf) != N) { fprintf(stderr, "lbm: bad mask\n"); return 1; }
	fclose(mf);
	special = malloc(N);
	for (int y = 0; y < NY; y++)
		for (int x = 0; x < NX; x++) {
			int sp = x == 0 || x == NX - 1 || y == 0 || y == NY - 1 || solid[(size_t)y * NX + x];
			for (int i = 1; i < 9 && !sp; i++) sp = solid[(size_t)(y - CY[i]) * NX + (x - CX[i])];
			special[(size_t)y * NX + x] = (uint8_t)sp;
		}
	fa = malloc(9 * N * sizeof(float));
	fb = malloc(9 * N * sizeof(float));
	taus = malloc(NX * sizeof(float));
	buf = malloc((size_t)2 * CW * CH * sizeof(uint16_t));
	if (!fa || !fb || !taus || !buf) { fprintf(stderr, "lbm: out of memory\n"); return 1; }
	for (int x = 0; x < NX; x++) {
		float s = x < spx ? 0.f : (float)(x - spx) / (NX - spx);
		taus[x] = tau0 + (sptau - tau0) * s * s;
	}
	float fe[9];
	feq(1.f, 0.f, 0.f, fe);  // start at rest; the inflow ramps up
	for (size_t k = 0; k < N; k++)
		for (int i = 0; i < 9; i++) fa[i * N + k] = solid[k] ? 0.f : fe[i];

	out = fopen(argv[2], "wb");
	if (!out) { fprintf(stderr, "lbm: cannot write %s\n", argv[2]); return 1; }
	w0 = time(NULL);
	pthread_t th[256];
	if (NT > 256) NT = 256;
	for (int i = 1; i < NT; i++) pthread_create(&th[i], NULL, worker, (void *)(intptr_t)i);
	worker((void *)0);
	for (int i = 1; i < NT; i++) pthread_join(th[i], NULL);
	fclose(out);
	fprintf(stderr, "lbm: done in %lds\n", (long)(time(NULL) - w0));
	return 0;
}
