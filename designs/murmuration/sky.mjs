// Draws one frame of the hero sky: a soft dusk (dark) or dawn (light) glow, and the flock over it.
// Runs in headless Chrome (render.mjs drives it). Positions come from simulate.mjs.
//
// Each bird is drawn as its wing silhouette seen from the ground: a small ellipse spanned by its wings
// and its body, projected through a perspective camera. A bird that banks into a turn tilts its wings,
// so its silhouette grows or thins; that is why dark waves ripple through a real murmuration, and they
// do here too. Far birds fade into the sky, and every bird gives way around the letters of the name.

import { MODEL } from './boids.mjs';

export const CAMERA = { F: 1300, Y0: 200 };  // focal length and the screen row of the flock's mean height (hero px)
const PC = Math.cos(MODEL.pitch), PS = Math.sin(MODEL.pitch);

/** World position -> [screen x, screen y, depth scale] in hero px. */
export function project(x, y, z, W = 846) {
	const yc = y * PC - z * PS, dc = y * PS + z * PC, k = CAMERA.F / (CAMERA.F + dc);
	return [W / 2 + x * k, CAMERA.Y0 - yc * k, k, dc];
}

export const PALETTES = {
	dark: {
		page: [13, 17, 23],
		// Blue hour, after the sun has set: deep blue overhead, the pink Belt of Venus where the flock wheels,
		// and the darker band of the Earth's shadow low down, where the name stands.
		sky: [
			[0.00, [40, 46, 82]],
			[0.20, [54, 58, 100]],
			[0.38, [76, 70, 112]],
			[0.52, [102, 78, 112]],
			[0.62, [124, 87, 105]],
			[0.72, [88, 68, 92]],
			[0.82, [40, 42, 64]],
			[1.00, [22, 26, 38]],
		],
		bird: [6, 7, 12], alpha: 0.95, fog: 0.12,
	},
	light: {
		page: [255, 255, 255],
		// Dawn: the same bands, pale.
		sky: [
			[0.00, [222, 228, 246]],
			[0.16, [214, 220, 242]],
			[0.32, [216, 213, 238]],
			[0.48, [234, 210, 222]],
			[0.60, [246, 202, 192]],
			[0.71, [238, 214, 214]],
			[0.82, [226, 230, 242]],
			[1.00, [240, 243, 249]],
		],
		bird: [50, 56, 78], alpha: 0.88, fog: 0.15,
	},
};

const lerp = (a, b, t) => a + (b - a) * t;
const mix = (a, b, t) => a.map((v, i) => lerp(v, b[i], t));
const rgb = c => `rgb(${c.map(v => Math.round(v)).join(',')})`;
const smooth = (e0, e1, x) => { const t = Math.min(1, Math.max(0, (x - e0) / (e1 - e0))); return t * t * (3 - 2 * t); };

let S; // the scene

// Every canvas is a CPU canvas: without a GPU, Chrome would otherwise draw them through its software GPU, ten
// times slower.
const CPU = { willReadFrequently: true };

export function init({ theme, scale, name, N, bird }) {
	const P = { ...PALETTES[theme], ...(bird ?? {}) };
	const W = name.W, H = name.H;  // hero size in CSS px
	const cw = Math.round(W * scale), ch = Math.round(H * scale);
	const canvas = document.createElement('canvas');
	canvas.width = cw; canvas.height = ch;
	document.body.appendChild(canvas);
	const ctx = canvas.getContext('2d', CPU);

	// Sky: horizontal bands of colour, dissolving into the page in a soft rounded shape (no box).
	const sky = new OffscreenCanvas(cw, ch);
	const s = sky.getContext('2d', CPU);
	const img = s.createImageData(cw, ch);
	const lin = v => {
		const st = P.sky;
		let k = 1;
		while (k < st.length - 1 && st[k][0] < v) k++;
		const [o0, c0] = st[k - 1], [o1, c1] = st[k];
		return mix(c0, c1, Math.min(1, Math.max(0, (v - o0) / (o1 - o0))));
	};
	// Linear between the stops, then softened, so no band has an edge.
	const rows = Array.from({ length: ch }, (_, y) => lin(y / ch));
	const R = Math.round(ch * 0.06);
	const band = rows.map((_, y) => {
		const acc = [0, 0, 0];
		let n = 0;
		for (let q = -R; q <= R; q++) { const r = rows[Math.min(ch - 1, Math.max(0, y + q))]; acc[0] += r[0]; acc[1] += r[1]; acc[2] += r[2]; n++; }
		return acc.map(v => v / n);
	});
	for (let y = 0; y < ch; y++) {
		const v = y / ch, c = band[y];
		for (let x = 0; x < cw; x++) {
			const u = x / cw;
			// An elliptical glow, centred low, with a long falloff so it has no edge, plus a soft floor.
			// It reaches the page colour exactly at every edge of the image, so the image itself has no edge.
			const r = Math.hypot((u - 0.5) / 0.5, (v - 0.56) / 0.8);
			const e = (1 - smooth(0.28, 1.0, r)) * smooth(0, 0.18, v) * (1 - smooth(0.88, 1.0, v));
			const k = (y * cw + x) * 4;
			// A tiny ordered dither keeps the long gradients from banding.
			const d = (((x * 7 + y * 13) % 8) / 8 - 0.5) * 1.0;
			for (let q = 0; q < 3; q++) img.data[k + q] = lerp(P.page[q], c[q], e) + d;
			img.data[k + 3] = 255;
		}
	}
	s.putImageData(img, 0, 0);

	// Where the birds give way: around the letters (grown a little and blurred) and at the hero's edges.
	const clear = new OffscreenCanvas(cw, ch);
	const m = clear.getContext('2d', CPU);
	m.filter = `blur(${(7 * scale).toFixed(1)}px)`;
	m.setTransform(scale, 0, 0, scale, 0, 0);
	m.fillStyle = '#000'; m.strokeStyle = '#000';
	m.lineWidth = 7; m.lineJoin = 'round';
	for (const d of name.themes[theme].d) { const p = new Path2D(d); m.fill(p); m.stroke(p); }
	const mask = m.getImageData(0, 0, cw, ch).data;
	const keep = new Float32Array(cw * ch);
	for (let y = 0; y < ch; y++) {
		const v = y / ch;
		const vert = smooth(0.0, 0.07, v) * (1 - smooth(0.9, 0.99, v));
		for (let x = 0; x < cw; x++) {
			const u = x / cw;
			const side = smooth(0, 0.07, u) * smooth(0, 0.07, 1 - u);
			keep[y * cw + x] = vert * side * (1 - 0.94 * Math.min(1, mask[(y * cw + x) * 4 + 3] / 255 * 1.6));
		}
	}

	const birds = new OffscreenCanvas(cw, ch);
	S = { theme, P, W, scale, cw, ch, canvas, ctx, sky, keep, N, birds, bctx: birds.getContext('2d', CPU) };
	return { cw, ch };
}

/**
 * Draw a frame. pos, prev, next: Float32Array(N*3) positions at this frame and its neighbours, dt seconds apart.
 * Returns nothing; the canvas holds the frame.
 */
export function draw(pos, prev, next, dt, soften = 0) {
	const { P, scale, cw, ch, keep, N } = S;
	const { F } = CAMERA;
	const ctx = S.bctx;
	ctx.setTransform(1, 0, 0, 1, 0, 0);
	ctx.clearRect(0, 0, cw, ch);

	const g = 520;  // px/s²: how hard gravity pulls against the lift; sets how far birds bank in a turn
	const span = 2.6, len = 1.3;  // wing span and body length, hero px at mean depth
	ctx.fillStyle = rgb(P.bird);

	// Back to front, so near birds sit over far ones.
	const order = new Uint32Array(N);
	const zs = new Float32Array(N);
	for (let i = 0; i < N; i++) { order[i] = i; zs[i] = pos[i * 3 + 1] * PS + pos[i * 3 + 2] * PC; }
	order.sort((a, b) => zs[b] - zs[a]);

	for (let o = 0; o < N; o++) {
		const i = order[o];
		const x = pos[i * 3], y = pos[i * 3 + 1], z = pos[i * 3 + 2];
		const [qx, qy, k, dc] = project(x, y, z, S.W);
		const px = qx * scale, py = qy * scale;
		if (px < -10 || px > cw + 10 || py < -10 || py > ch + 10) continue;
		const kk = keep[Math.min(ch - 1, Math.max(0, py | 0)) * cw + Math.min(cw - 1, Math.max(0, px | 0))];
		if (kk < 0.02) continue;
		// Velocity and acceleration from the neighbouring frames.
		const vx = (next[i * 3] - prev[i * 3]) / (2 * dt), vy = (next[i * 3 + 1] - prev[i * 3 + 1]) / (2 * dt), vz = (next[i * 3 + 2] - prev[i * 3 + 2]) / (2 * dt);
		const ax = (next[i * 3] - 2 * x + prev[i * 3]) / (dt * dt), ay = (next[i * 3 + 1] - 2 * y + prev[i * 3 + 1]) / (dt * dt), az = (next[i * 3 + 2] - 2 * z + prev[i * 3 + 2]) / (dt * dt);
		const sp = Math.hypot(vx, vy, vz) + 1e-6;
		const fx = vx / sp, fy = vy / sp, fz = vz / sp;
		// Lift balances gravity plus the turn: the wings' normal leans into the turn.
		const al = ax * fx + ay * fy + az * fz;
		let nx = ax - al * fx, ny = ay - al * fy + g, nz = az - al * fz;
		const nl = Math.hypot(nx, ny, nz) + 1e-6; nx /= nl; ny /= nl; nz /= nl;
		// Span axis: across the body, in the wing plane.
		let wx = fy * nz - fz * ny, wy = fz * nx - fx * nz, wz = fx * ny - fy * nx;
		const wl = Math.hypot(wx, wy, wz) + 1e-6; wx /= wl; wy /= wl; wz /= wl;
		// Seen from the viewer (F behind the flock, looking up): how open the wings look.
		const dx = x, dy = y + F * PS, dz = z + F * PC, dl = Math.hypot(dx, dy, dz);
		const open = Math.abs((nx * dx + ny * dy + nz * dz) / dl);
		const fog = 1 - P.fog * smooth(-280, 380, dc);
		// Birds whose wings face the viewer look bigger and darker: as a turn ripples through the flock,
		// so does a dark wave.
		const a = P.alpha * fog * kk * (0.45 + 0.55 * open);
		if (a < 0.01) continue;
		const sc = k * scale * (0.8 + 0.35 * open);
		// Conjugate half-axes of the projected silhouette (screen y points down), plus a hair of thickness
		// so an edge-on bird stays a thin dash instead of vanishing.
		const wyc = wy * PC - wz * PS, fyc = fy * PC - fz * PS;
		const ux = wx * span * 0.5 * sc, uy = -wyc * span * 0.5 * sc;
		const ul = Math.hypot(ux, uy) + 1e-6, th = 0.32 * sc;
		const bx = fx * len * 0.5 * sc - uy / ul * th, by = -fyc * len * 0.5 * sc + ux / ul * th;
		ctx.globalAlpha = Math.min(1, a);
		ctx.setTransform(ux, uy, bx, by, px, py);
		ctx.beginPath();
		ctx.arc(0, 0, 1, 0, Math.PI * 2);
		ctx.fill();
	}
	ctx.setTransform(1, 0, 0, 1, 0, 0);
	ctx.globalAlpha = 1;
	// The birds over the sky, softened by a fraction of a pixel: distant birds are never razor-sharp, and
	// the encoder spends its bits on them rather than on their edges.
	if (soften > 0) blurBirds(soften);
	const out = S.ctx;
	out.drawImage(S.sky, 0, 0);
	out.drawImage(S.birds, 0, 0);
}

/**
 * A Gaussian blur of the bird layer, done here rather than with a canvas filter: on a CPU canvas Chrome draws a
 * blur this small as no blur at all. Every bird has the same colour, so blurring the coverage (alpha) is the
 * whole blur.
 */
function blurBirds(sigma) {
	const { cw, ch, bctx, P } = S;
	const img = bctx.getImageData(0, 0, cw, ch), d = img.data;
	const R = Math.ceil(sigma * 3), k = [];
	for (let i = -R; i <= R; i++) k.push(Math.exp(-i * i / (2 * sigma * sigma)));
	const sum = k.reduce((a, b) => a + b, 0);
	for (let i = 0; i < k.length; i++) k[i] /= sum;
	const a = new Float32Array(cw * ch), b = new Float32Array(cw * ch);
	for (let i = 0; i < cw * ch; i++) a[i] = d[i * 4 + 3];
	for (let y = 0; y < ch; y++) {
		const row = y * cw;
		for (let x = 0; x < cw; x++) {
			let v = 0;
			for (let i = -R; i <= R; i++) { const xx = x + i; if (xx >= 0 && xx < cw) v += a[row + xx] * k[i + R]; }
			b[row + x] = v;
		}
	}
	for (let y = 0; y < ch; y++) {
		for (let x = 0; x < cw; x++) {
			let v = 0;
			for (let i = -R; i <= R; i++) { const yy = y + i; if (yy >= 0 && yy < ch) v += b[yy * cw + x] * k[i + R]; }
			const o = (y * cw + x) * 4;
			d[o] = P.bird[0]; d[o + 1] = P.bird[1]; d[o + 2] = P.bird[2]; d[o + 3] = Math.round(v);
		}
	}
	bctx.putImageData(img, 0, 0);
}

async function encode(canvas) {
	const blob = await canvas.convertToBlob?.() ?? await new Promise(r => canvas.toBlob(r, 'image/png'));
	const buf = new Uint8Array(await blob.arrayBuffer());
	let s = '';
	for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
	return btoa(s);
}

export const png = () => encode(S.canvas);
/** The sky alone, without birds. */
export const skyPng = () => encode(S.sky);
