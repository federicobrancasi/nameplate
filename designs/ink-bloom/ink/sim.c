// Ink in water, on the CPU: the same scheme as sim.html (stable fluids on a coarse water grid, vorticity
// confinement, Jacobi pressure projection, gravity on the ink, a slow divergence-free stir, sponges at the
// edges) carrying two inks on a fine grid with a sharp, limited MacCormack advection.
//
//   cc -O3 -ffast-math -o sim sim.c -lm
//   ./sim <out dir> key=value ... pour=t,dur,x,y,r,ink0,ink1,vy,vx,wob,seed [pour=...]
//
// Writes <out>/f0000.u16 ...: the visible window, two inks per pixel as 16-bit, square-root encoded
// (density 0..8), rows top to bottom. Textures follow GL conventions (texel centres at (i + .5) / w,
// y up, bilinear sampling clamped to the edge), so the numbers match the shaders in sim.html.
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef struct { int w, h, c; float *d; } Tex;

static Tex tex(int w, int h, int c) {
	Tex t = {w, h, c, calloc((size_t)w * h * c, sizeof(float))};
	if (!t.d) { fprintf(stderr, "out of memory\n"); exit(1); }
	return t;
}

static inline int clampi(int v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : v; }
static inline float clampf(float v, float lo, float hi) { return v < lo ? lo : v > hi ? hi : v; }
static inline float fractf(float v) { return v - floorf(v); }
static inline float smooth(float a, float b, float x) { float t = clampf((x - a) / (b - a), 0.f, 1.f); return t * t * (3.f - 2.f * t); }
static inline float edge(float a, float x) { return a > 0.f ? 1.f - smooth(0.f, a, x) : 0.f; }

// Bilinear sample of a 2-channel texture at texel coordinates (sx, sy) = uv * size - .5.
static inline void bil2(const Tex *t, float sx, float sy, float *o) {
	float fx0 = floorf(sx), fy0 = floorf(sy);
	int x0 = (int)fx0, y0 = (int)fy0;
	float fx = sx - fx0, fy = sy - fy0;
	int xa = clampi(x0, 0, t->w - 1), xb = clampi(x0 + 1, 0, t->w - 1);
	int ya = clampi(y0, 0, t->h - 1), yb = clampi(y0 + 1, 0, t->h - 1);
	const float *a = t->d + ((size_t)ya * t->w + xa) * 2, *b = t->d + ((size_t)ya * t->w + xb) * 2;
	const float *c = t->d + ((size_t)yb * t->w + xa) * 2, *d = t->d + ((size_t)yb * t->w + xb) * 2;
	float w00 = (1 - fx) * (1 - fy), w10 = fx * (1 - fy), w01 = (1 - fx) * fy, w11 = fx * fy;
	o[0] = a[0] * w00 + b[0] * w10 + c[0] * w01 + d[0] * w11;
	o[1] = a[1] * w00 + b[1] * w10 + c[1] * w01 + d[1] * w11;
}

static inline float at1(const Tex *t, int x, int y) { return t->d[(size_t)clampi(y, 0, t->h - 1) * t->w + clampi(x, 0, t->w - 1)]; }
static inline const float *at2(const Tex *t, int x, int y) { return t->d + ((size_t)clampi(y, 0, t->h - 1) * t->w + clampi(x, 0, t->w - 1)) * 2; }

// ---- noise, as in the shaders
static inline float hash(float px, float py) {
	px = fractf(px * 123.34f); py = fractf(py * 456.21f);
	float d = px * (px + 45.32f) + py * (py + 45.32f);
	px += d; py += d;
	return fractf(px * py);
}
static inline float vnoise(float px, float py) {
	float ix = floorf(px), iy = floorf(py), fx = px - ix, fy = py - iy;
	fx = fx * fx * (3.f - 2.f * fx); fy = fy * fy * (3.f - 2.f * fy);
	float a = hash(ix, iy), b = hash(ix + 1, iy), c = hash(ix, iy + 1), d = hash(ix + 1, iy + 1);
	return (a + (b - a) * fx) + ((c + (d - c) * fx) - (a + (b - a) * fx)) * fy;
}
static inline float fbm(float px, float py) {
	float s = 0.f, a = .5f;
	for (int k = 0; k < 4; k++) { s += a * vnoise(px, py); px = px * 2.03f + 17.1f; py = py * 2.03f + 17.1f; a *= .5f; }
	return s;
}

// ---- parameters
typedef struct { float t, dur, x, y, r, ink0, ink1, vy, vx, wob, seed; } Pour;
static struct {
	float outW, outH, ml, mr, mt, mb, simScale, dyeScale, readScale, fps, substeps, timeScale, capture, warm;
	float gravity, coralW, damp, stir, stirPeriod, stirPhase, vorticity, jacobi, pressureKeep, inkFade;
	Pour pours[8];
	int npours;
} P;

static void param(const char *kv) {
	const char *eq = strchr(kv, '=');
	if (!eq) return;
	size_t n = (size_t)(eq - kv);
	float v = (float)atof(eq + 1);
#define K(name) if (n == strlen(#name) && !strncmp(kv, #name, n)) { P.name = v; return; }
	K(outW) K(outH) K(ml) K(mr) K(mt) K(mb) K(simScale) K(dyeScale) K(readScale) K(fps) K(substeps) K(timeScale)
	K(capture) K(warm) K(gravity) K(coralW) K(damp) K(stir) K(stirPeriod) K(stirPhase) K(vorticity) K(jacobi)
	K(pressureKeep) K(inkFade)
#undef K
	if (n == 4 && !strncmp(kv, "pour", 4) && P.npours < 8) {
		Pour *q = &P.pours[P.npours++];
		sscanf(eq + 1, "%f,%f,%f,%f,%f,%f,%f,%f,%f,%f,%f", &q->t, &q->dur, &q->x, &q->y, &q->r, &q->ink0, &q->ink1,
			   &q->vy, &q->vx, &q->wob, &q->seed);
	}
}

static float DW, DH;

// A soft blob of ink (or momentum), torn by noise, added in place.
static void splat(Tex *t, float px, float py, float v0, float v1, float radius, float rough, float seed) {
	float reach = radius * 7.2f;  // exp(-q) is below 1e-22 further out
	int i0 = clampi((int)floorf((px - reach / DW) * t->w), 0, t->w - 1), i1 = clampi((int)ceilf((px + reach / DW) * t->w), 0, t->w - 1);
	int j0 = clampi((int)floorf((py - reach / DH) * t->h), 0, t->h - 1), j1 = clampi((int)ceilf((py + reach / DH) * t->h), 0, t->h - 1);
	for (int j = j0; j <= j1; j++)
		for (int i = i0; i <= i1; i++) {
			float x = (((i + .5f) / t->w) - px) * DW, y = (((j + .5f) / t->h) - py) * DH;
			float q = (x * x + y * y) / (radius * radius);
			float n = 1.f;
			if (rough > 0.f) n = 1.f + (2.2f * smooth(.35f, .85f, fbm(x / radius * 2.2f + seed, y / radius * 2.2f + seed)) - 1.f) * rough;
			float e = expf(-q) * n;
			float *o = t->d + ((size_t)j * t->w + i) * 2;
			o[0] += v0 * e;
			o[1] += v1 * e;
		}
}

// Area-average a region (uv) of src into dst with n x n bilinear taps per texel.
static void down(Tex *dst, const Tex *src, float vx0, float vy0, float vx1, float vy1, int n) {
	float spx = (vx1 - vx0) / dst->w, spy = (vy1 - vy0) / dst->h, k = 1.f / (n * n);
	for (int j = 0; j < dst->h; j++)
		for (int i = 0; i < dst->w; i++) {
			float u = vx0 + (vx1 - vx0) * (i + .5f) / dst->w, v = vy0 + (vy1 - vy0) * (j + .5f) / dst->h;
			float s0 = 0, s1 = 0, o[2];
			for (int b = 0; b < n; b++)
				for (int a = 0; a < n; a++) {
					float fu = ((a + .5f) / n - .5f) * spx, fv = ((b + .5f) / n - .5f) * spy;
					bil2(src, (u + fu) * src->w - .5f, (v + fv) * src->h - .5f, o);
					s0 += o[0]; s1 += o[1];
				}
			float *d = dst->d + ((size_t)j * dst->w + i) * 2;
			d[0] = s0 * k; d[1] = s1 * k;
		}
}

static inline float psi(float x, float y, float c, float s) {
	return sinf(x * 1.3f + 1.7f * c) * cosf(y * 1.1f - 1.3f * s) + .6f * sinf(x * .7f - y * 1.6f + 2.f * s + .8f * c);
}

int main(int argc, char **argv) {
	if (argc < 2) { fprintf(stderr, "usage: sim <out dir> key=value ... pour=...\n"); return 1; }
	const char *outdir = argv[1];
	for (int i = 2; i < argc; i++) param(argv[i]);
	DW = P.outW + P.ml + P.mr; DH = P.outH + P.mt + P.mb;
	int sw = (int)lroundf(DW * P.simScale), sh = (int)lroundf(DH * P.simScale);
	int dw = (int)lroundf(DW * P.dyeScale), dh = (int)lroundf(DH * P.dyeScale);
	int RW = (int)lroundf(P.outW * P.readScale), RH = (int)lroundf(P.outH * P.readScale);
	Tex vel = tex(sw, sh, 2), vel2 = tex(sw, sh, 2), dyeLo = tex(sw, sh, 2);
	Tex curl = tex(sw, sh, 1), dv = tex(sw, sh, 1), pres = tex(sw, sh, 1), pres2 = tex(sw, sh, 1);
	Tex dye = tex(dw, dh, 2), hat = tex(dw, dh, 2), mac = tex(dw, dh, 2), disp = tex(dw, dh, 2);
	Tex out = tex(RW, RH, 2);
	float view[4] = {P.ml / DW, P.mb / DH, (P.ml + P.outW) / DW, (P.mb + P.outH) / DH};
	float sub = P.substeps, dt = P.timeScale / (P.fps * sub);
	float sponge[4] = {P.mb / DH * .6f, P.mt / DH * .3f, P.ml / DW, P.mr / DW};
	int nlo = (int)fminf(8.f, ceilf(P.dyeScale / P.simScale));
	int nread = (int)fminf(8.f, fmaxf(1.f, ceilf(P.dyeScale / P.readScale)));
	float bottom = P.mb / DH;
	float *fadeRow = malloc(sizeof(float) * dh);
	for (int j = 0; j < dh; j++) fadeRow[j] = expf(-(P.inkFade + edge(bottom, (j + .5f) / dh) * 1.6f) * dt);
	float *damp = malloc(sizeof(float) * sw * sh);
	for (int j = 0; j < sh; j++)
		for (int i = 0; i < sw; i++) {
			float u = (i + .5f) / sw, v = (j + .5f) / sh;
			float sp = edge(sponge[0], v) + edge(sponge[1], 1.f - v) + edge(sponge[2], u) + edge(sponge[3], 1.f - u);
			damp[j * sw + i] = expf(-(P.damp + 3.f * sp) * dt);
		}
	double time_ = 0;
	int total = (int)lround((P.warm + P.capture) / P.timeScale * P.fps), first = (int)lround(P.warm / P.timeScale * P.fps);
	uint16_t *enc = malloc(sizeof(uint16_t) * RW * RH * 2);
	char path[4096];
	time_t w0 = time(NULL);

	for (int f = 0; f < total; f++) {
		for (int s = 0; s < (int)sub; s++) {
			float t = (float)time_;
			float ph = t / P.stirPeriod * 6.2831853f + P.stirPhase;
			for (int k = 0; k < P.npours; k++) {
				Pour *q = &P.pours[k];
				float local = t - q->t;
				if (local < 0 || local > q->dur) continue;
				float kk = local / q->dur, env = powf(fmaxf(0.f, sinf(3.14159265f * kk)), .7f);  // float sin(pi) is a hair below 0
				float wob = q->wob * sinf(local * 2.1f + q->seed) + .5f * q->wob * sinf(local * 5.3f + 2 * q->seed);
				float px = (P.ml + q->x * P.outW + wob) / DW, py = 1.f - (P.mt * q->y) / DH;
				splat(&vel, px, py, q->vx * env, -q->vy * env, q->r * 1.3f, 0.f, 0.f);
				splat(&dye, px, py, q->ink0 * env * dt * 60.f, q->ink1 * env * dt * 60.f, q->r, .9f, q->seed + local * 3.f);
			}
			down(&dyeLo, &dye, 0, 0, 1, 1, nlo);
			// forces: gravity on the ink, the stir, damping and sponges
			float c = cosf(ph), sn = sinf(ph), e = .01f;
			for (int j = 0; j < sh; j++)
				for (int i = 0; i < sw; i++) {
					float *v = vel.d + ((size_t)j * sw + i) * 2;
					const float *d = dyeLo.d + ((size_t)j * sw + i) * 2;
					v[1] -= P.gravity * (d[0] + P.coralW * d[1]) * dt;
					float x = (i + .5f) / sw * DW / 260.f, y = (j + .5f) / sh * DH / 260.f;
					float p0 = psi(x, y, c, sn);
					v[0] += P.stir * (psi(x, y + e, c, sn) - p0) / e * dt;
					v[1] += P.stir * -(psi(x + e, y, c, sn) - p0) / e * dt;
					float k = damp[j * sw + i];
					v[0] *= k; v[1] *= k;
				}
			// curl, then vorticity confinement
			for (int j = 0; j < sh; j++)
				for (int i = 0; i < sw; i++) {
					float L = at2(&vel, i - 1, j)[1], R = at2(&vel, i + 1, j)[1], T = at2(&vel, i, j + 1)[0], B = at2(&vel, i, j - 1)[0];
					curl.d[j * sw + i] = .5f * (R - L - T + B);
				}
			for (int j = 0; j < sh; j++)
				for (int i = 0; i < sw; i++) {
					float L = at1(&curl, i - 1, j), R = at1(&curl, i + 1, j), T = at1(&curl, i, j + 1), B = at1(&curl, i, j - 1), C = curl.d[j * sw + i];
					float fx = .5f * (fabsf(T) - fabsf(B)), fy = .5f * (fabsf(R) - fabsf(L));
					float len = sqrtf(fx * fx + fy * fy) + 1e-4f;
					fx = fx / len * P.vorticity * C; fy = -(fy / len * P.vorticity * C);
					float *v = vel.d + ((size_t)j * sw + i) * 2;
					v[0] += fx * dt; v[1] += fy * dt;
				}
			// divergence (the walls reflect), pressure, projection
			for (int j = 0; j < sh; j++)
				for (int i = 0; i < sw; i++) {
					const float *C = vel.d + ((size_t)j * sw + i) * 2;
					float L = i > 0 ? at2(&vel, i - 1, j)[0] : -C[0], R = i < sw - 1 ? at2(&vel, i + 1, j)[0] : -C[0];
					float T = j < sh - 1 ? at2(&vel, i, j + 1)[1] : -C[1], B = j > 0 ? at2(&vel, i, j - 1)[1] : -C[1];
					dv.d[j * sw + i] = .5f * (R - L + T - B);
				}
			for (size_t k = 0; k < (size_t)sw * sh; k++) pres.d[k] *= P.pressureKeep;
			for (int it = 0; it < (int)P.jacobi; it++) {
				for (int j = 0; j < sh; j++)
					for (int i = 0; i < sw; i++)
						pres2.d[j * sw + i] = .25f * (at1(&pres, i - 1, j) + at1(&pres, i + 1, j) + at1(&pres, i, j + 1) + at1(&pres, i, j - 1) - dv.d[j * sw + i]);
				Tex tmp = pres; pres = pres2; pres2 = tmp;
			}
			for (int j = 0; j < sh; j++)
				for (int i = 0; i < sw; i++) {
					float *v = vel.d + ((size_t)j * sw + i) * 2;
					v[0] -= .5f * (at1(&pres, i + 1, j) - at1(&pres, i - 1, j));
					v[1] -= .5f * (at1(&pres, i, j + 1) - at1(&pres, i, j - 1));
				}
			// the water carries itself
			for (int j = 0; j < sh; j++)
				for (int i = 0; i < sw; i++) {
					const float *v = vel.d + ((size_t)j * sw + i) * 2;
					float u = (i + .5f) / sw - dt * v[0] / DW, w = (j + .5f) / sh - dt * v[1] / DH;
					bil2(&vel, u * sw - .5f, w * sh - .5f, vel2.d + ((size_t)j * sw + i) * 2);
				}
			{ Tex tmp = vel; vel = vel2; vel2 = tmp; }
			// the ink: MacCormack with the min/max limiter, then the fade
			for (int j = 0; j < dh; j++)
				for (int i = 0; i < dw; i++) {
					float u = (i + .5f) / dw, w = (j + .5f) / dh, v[2];
					bil2(&vel, u * sw - .5f, w * sh - .5f, v);
					float *d = disp.d + ((size_t)j * dw + i) * 2;
					d[0] = dt * v[0] / DW * dw; d[1] = dt * v[1] / DH * dh;  // in ink texels
					bil2(&dye, i - d[0], j - d[1], hat.d + ((size_t)j * dw + i) * 2);
				}
			for (int j = 0; j < dh; j++) {
				float fr = fadeRow[j];
				for (int i = 0; i < dw; i++) {
					size_t k = ((size_t)j * dw + i) * 2;
					const float *d = disp.d + k;
					float bar[2];
					bil2(&hat, i + d[0], j + d[1], bar);
					float sx = i - d[0], sy = j - d[1];
					int x0 = (int)floorf(sx), y0 = (int)floorf(sy);
					const float *a = at2(&dye, x0, y0), *b = at2(&dye, x0 + 1, y0), *c2 = at2(&dye, x0, y0 + 1), *e2 = at2(&dye, x0 + 1, y0 + 1);
					for (int ch = 0; ch < 2; ch++) {
						float r = hat.d[k + ch] + .5f * (dye.d[k + ch] - bar[ch]);
						float lo = fminf(fminf(a[ch], b[ch]), fminf(c2[ch], e2[ch])), hi = fmaxf(fmaxf(a[ch], b[ch]), fmaxf(c2[ch], e2[ch]));
						mac.d[k + ch] = clampf(r, lo, hi) * fr;
					}
				}
			}
			{ Tex tmp = dye; dye = mac; mac = tmp; }
			time_ += dt;
		}
		if (f < first) continue;
		down(&out, &dye, view[0], view[1], view[2], view[3], nread);
		for (int y = 0; y < RH; y++) {
			const float *src = out.d + (size_t)(RH - 1 - y) * RW * 2;
			uint16_t *dst = enc + (size_t)y * RW * 2;
			for (int x = 0; x < 2 * RW; x++) dst[x] = (uint16_t)lroundf(sqrtf(clampf(src[x] / 8.f, 0.f, 1.f)) * 65535.f);
		}
		snprintf(path, sizeof path, "%s/f%04d.u16", outdir, f - first);
		FILE *fo = fopen(path, "wb");
		if (!fo || fwrite(enc, sizeof(uint16_t), (size_t)RW * RH * 2, fo) != (size_t)RW * RH * 2) { fprintf(stderr, "cannot write %s\n", path); return 1; }
		fclose(fo);
	}
	printf("{\"frames\": %d, \"seconds\": %ld, \"sim\": [%d, %d], \"dye\": [%d, %d], \"read\": [%d, %d]}\n",
		   total - first, (long)(time(NULL) - w0), sw, sh, dw, dh, RW, RH);
	return 0;
}
