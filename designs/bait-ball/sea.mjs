// Draws one frame of the hero: the water, the light shafts and the school. Runs in headless Chrome
// (src/render.mjs drives it); the fish come from src/school.py.
//
// What you see of a sardine is mostly a mirror. Its flanks are silvered (guanine plates) and nearly vertical,
// so a fish swimming level reflects the water beside it and all but vanishes. When it rolls, the mirror tilts
// and catches the bright water overhead, or the sun itself: that is the flash. So each fish here is drawn with
// the light its flank reflects towards the viewer: the reflected ray is traced into a simple underwater light
// field (dim sideways, dark below, bright above, brightest towards the refracted sun, and only inside a shaft
// of sunlight). Fish roll into their turns and each also rolls a little on its own, so the near side of the
// mill glitters, the far side is dark, and flashes run through the ball as it turns.
// The ball also shades itself: fish low in the ball get less light, and the shafts below it are dimmed.

export const CAM = { D: 100, F: 900, pitch: 0.16, cx: 423, cy: 236 };

const SB = Math.sin(CAM.pitch), CB = Math.cos(CAM.pitch);
const CPOS = [0, -CAM.D * SB, -CAM.D * CB];

export const THEMES = {
	dark: {
		page: [13, 17, 23],
		// The water, top to bottom: the glow of the surface far above, fading to black at depth.
		water: [[0.0, [30, 92, 136]], [0.22, [17, 64, 104]], [0.5, [9, 39, 70]], [0.78, [5, 21, 40]], [1.0, [4, 12, 22]]],
		window: { cx: 0.5, cy: 0.40, rx: 0.56, ry: 0.78, edge: 0.4 },
		shaft: [70, 150, 190], shaftGain: 0.55, front: 0.2,
		// The bright water overhead, as a silvered flank reflects it.
		sky: [205, 230, 244], tint: [0.94, 0.97, 1.0], sun: [255, 250, 236],
		down: 1.1, floor: 0.45, glint: 1.0, fog: [0.08, 0.62], dim: 0.9,
		snow: [150, 190, 215], snowA: 0.42, glow: 0.5, glowWhite: 0.5,
	},
	light: {
		page: [255, 255, 255],
		// Bright turquoise shallows: pale where the sun comes in, deepest around the school, and pale again
		// low down, where the white sand of the bottom throws the light back up.
		water: [[0.0, [198, 245, 239]], [0.24, [124, 221, 220]], [0.5, [72, 192, 208]], [0.72, [104, 206, 214]], [0.9, [186, 236, 230]], [1.0, [222, 247, 242]]],
		window: { cx: 0.5, cy: 0.40, rx: 0.56, ry: 0.78, edge: 0.4 },
		shaft: [90, 70, 40], shaftGain: 0.5, front: 0.18,
		sky: [255, 255, 255], tint: [0.66, 0.8, 0.9], sun: [255, 255, 250],
		down: 0.9, floor: 0.5, glint: 1.0, fog: [0.14, 0.72], dim: 0.9,
		snow: [255, 255, 255], snowA: 0.55, glow: 0.35, glowWhite: 0.8,
	},
};

const DITH = 1.2;
const FISH = 0.72;  // drawn length of a fish, in body lengths of the simulation (smaller fish, more of a shimmer)
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const smooth = (e0, e1, x) => { const t = clamp((x - e0) / (e1 - e0), 0, 1); return t * t * (3 - 2 * t); };

let S;

/** World (BL) -> camera coordinates. */
function cam(x, y, z) {
	return [x, y * CB - z * SB, y * SB + z * CB + CAM.D];
}

// The sun, refracted: high up and a little to the left and behind the viewer.
const SUN = (() => { const v = [-0.32, 0.9, -0.28]; const l = Math.hypot(...v); return v.map(c => c / l); })();

// Every canvas is a CPU canvas: without a GPU, Chrome would otherwise draw them through its software GPU, ten
// times slower.
const CPU = { willReadFrequently: true };

export function init({ theme, scale, name, N, frames, period }) {
	const P = THEMES[theme];
	const W = name.W, H = name.H;
	const cw = Math.round(W * scale), ch = Math.round(H * scale);
	const canvas = document.createElement('canvas');
	canvas.width = cw; canvas.height = ch;
	document.body.appendChild(canvas);
	const ctx = canvas.getContext('2d', CPU);

	// Water colour (no vignette) and the window that dissolves it into the page, per pixel.
	const water = new Float32Array(cw * ch * 3), win = new Float32Array(cw * ch);
	const lin = v => {
		const st = P.water;
		let k = 1;
		while (k < st.length - 1 && st[k][0] < v) k++;
		const [o0, c0] = st[k - 1], [o1, c1] = st[k];
		const t = smooth(o0, o1, v);
		return c0.map((c, i) => c + (c1[i] - c) * t);
	};
	const w = P.window;
	for (let y = 0; y < ch; y++) {
		const v = y / ch, c = lin(v);
		for (let x = 0; x < cw; x++) {
			const u = x / cw, i = y * cw + x;
			water[i * 3] = c[0]; water[i * 3 + 1] = c[1]; water[i * 3 + 2] = c[2];
			const r = Math.hypot((u - w.cx) / w.rx, (v - w.cy) / w.ry);
			win[i] = (1 - smooth(1 - w.edge, 1.0, r)) * smooth(0, 0.1, u) * smooth(0, 0.1, 1 - u) * smooth(0, 0.06, v) * (1 - smooth(0.93, 1.0, v));
		}
	}

	// Where the water stays calm: around the letters of the name (grown and blurred).
	const clear = new OffscreenCanvas(cw, ch);
	const m = clear.getContext('2d', CPU);
	m.filter = `blur(${(9 * scale).toFixed(1)}px)`;
	m.setTransform(scale, 0, 0, scale, 0, 0);
	m.fillStyle = '#000'; m.strokeStyle = '#000';
	m.lineWidth = 9; m.lineJoin = 'round';
	for (const d of name.themes[theme].d) { const p = new Path2D(d); m.fill(p); m.stroke(p); }
	const md = m.getImageData(0, 0, cw, ch).data;
	const calm = new Float32Array(cw * ch);
	for (let i = 0; i < cw * ch; i++) calm[i] = Math.min(1, md[i * 4 + 3] / 255 * 1.5);

	// Light shafts: bands of sunlight fanning down from far above, each swaying and shimmering on its own,
	// with whole cycles per loop so they loop too.
	const rnd = mulberry(11);
	const shafts = [];
	const O = [W * 0.30, -1400];
	const th0 = Math.atan2(W * 0.06 - O[0], H - O[1]), th1 = Math.atan2(W * 0.98 - O[0], H - O[1]);
	for (let j = 0; j < 11; j++) {
		shafts.push({
			th: th0 + (th1 - th0) * (j + 0.5 + (rnd() - 0.5) * 0.7) / 11,
			w: 0.0035 + rnd() * 0.009, a: 0.35 + rnd() * 0.65,
			sm: 1 + Math.floor(rnd() * 2), sp: rnd() * 6.283, sa: 0.0025 + rnd() * 0.004,
			im: 1 + Math.floor(rnd() * 3), ip: rnd() * 6.283,
		});
	}
	// Marine snow: specks that drift down a little while they fade in and out; each lives once per loop.
	const snow = Array.from({ length: 70 }, () => ({ x: rnd() * W, y: rnd() * H * 0.95, ph: rnd(), r: 0.35 + rnd() * 0.5, d: 6 + rnd() * 10, k: 0.3 + rnd() * 0.7 }));

	const fish = new OffscreenCanvas(cw, ch);
	const glow = new OffscreenCanvas(cw, ch);
	const front = new OffscreenCanvas(cw, ch);
	S = { theme, P, W, H, scale, cw, ch, canvas, ctx, water, win, calm, shafts, O, snow, N, frames, period,
		fish, fctx: fish.getContext('2d', CPU), glow, gctx: glow.getContext('2d', CPU),
		front, frctx: front.getContext('2d', CPU),
		img: ctx.createImageData(cw, ch), shade: new Float32Array(Math.ceil(cw / 4) * Math.ceil(ch / 4)) };
	return { cw, ch };
}

function mulberry(a) {
	return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}

function shaftAt(x, y, ph) {
	const { shafts, O, H } = S;
	const th = Math.atan2(x - O[0], y - O[1]);
	let s = 0;
	for (const j of shafts) {
		const c = j.th + j.sa * Math.sin(j.sm * ph + j.sp);
		const d = (th - c) / j.w;
		if (d > -3 && d < 3) s += j.a * (0.55 + 0.45 * Math.sin(j.im * ph + j.ip)) * Math.exp(-d * d);
	}
	return s * (0.25 + 0.75 * Math.exp(-y / (H * 0.55)));
}

/**
 * Draw frame `f` from `d` (Float32Array, N fish x stride: pos 3, vel 3, acc 3, roll, tail sin, tail cos, size).
 */
export function draw(d, f, stride) {
	const { P, scale, cw, ch, water, win, calm, N, W, H } = S;
	const ph = 2 * Math.PI * f / S.frames;
	const F = CAM.F;

	// 1. Project every fish, and find how much light reaches it: fish further down a column of the ball
	//    sit in the shadow of the ones above (counted on a coarse grid seen from above).
	const sx = new Float32Array(N), sy = new Float32Array(N), sz = new Float32Array(N), lit = new Float32Array(N);
	const byY = new Uint32Array(N);
	for (let i = 0; i < N; i++) byY[i] = i;
	byY.sort((a, b) => d[b * stride + 1] - d[a * stride + 1]);
	const G = 2.4, cells = new Map();
	for (let o = 0; o < N; o++) {
		const i = byY[o], b = i * stride;
		const key = Math.round(d[b] / G) * 1000 + Math.round(d[b + 2] / G);
		const n = cells.get(key) ?? 0;
		cells.set(key, n + 1);
		lit[i] = Math.exp(-0.075 * n);
	}
	for (let i = 0; i < N; i++) {
		const b = i * stride;
		const [X, Y, Z] = cam(d[b], d[b + 1], d[b + 2]);
		sx[i] = CAM.cx + F * X / Z; sy[i] = CAM.cy - F * Y / Z; sz[i] = Z;
	}

	// 2. The ball's shadow in the water below it: the projected school, accumulated down each column.
	const gw = Math.ceil(cw / 4), gh = Math.ceil(ch / 4), shade = S.shade;
	shade.fill(0);
	for (let i = 0; i < N; i++) {
		const gx = Math.floor(sx[i] * scale / 4), gy = Math.floor(sy[i] * scale / 4);
		if (gx >= 0 && gx < gw && gy >= 0 && gy < gh) shade[gy * gw + gx] += 1;
	}
	const trans = new Float32Array(gw * gh);
	for (let x = 0; x < gw; x++) {
		let acc = 0;
		for (let y = 0; y < gh; y++) {
			let s = 0;
			for (let q = -2; q <= 2; q++) s += shade[y * gw + clamp(x + q, 0, gw - 1)];
			acc += s / 5;
			trans[y * gw + x] = Math.exp(-0.022 * acc / scale / scale);
		}
	}
	const T = (x, y) => trans[clamp(Math.floor(y / 4), 0, gh - 1) * gw + clamp(Math.floor(x / 4), 0, gw - 1)];

	// 3. The water: its colour, the shafts (dimmed in the ball's shadow), the window into the page.
	const img = S.img.data, page = P.page;
	const shaftImg = new Float32Array(cw * ch);
	for (let y = 0; y < ch; y++) {
		for (let x = 0; x < cw; x++) {
			const i = y * cw + x;
			const s = shaftAt(x / scale, y / scale, ph) * T(x, y) * P.shaftGain;
			shaftImg[i] = s;
			const e = win[i], dith = (((x * 7 + y * 13) % 8) / 8 - 0.5) * DITH;
			for (let c = 0; c < 3; c++) {
				// Dark water: the shaft adds its blue light. Bright shallows: it lifts the water towards white.
				const v = S.theme === 'dark' ? water[i * 3 + c] + P.shaft[c] * s : water[i * 3 + c] + (255 - water[i * 3 + c]) * Math.min(1, s * 0.9);
				img[i * 4 + c] = page[c] + (v - page[c]) * e + dith;
			}
			img[i * 4 + 3] = 255;
		}
	}
	S.ctx.putImageData(S.img, 0, 0);

	// 4. Marine snow.
	const ctx = S.ctx;
	for (const p of S.snow) {
		const life = ((f / S.frames) + p.ph) % 1;
		const a = Math.sin(Math.PI * life) ** 2 * P.snowA * p.k;
		const x = p.x, y = p.y + p.d * life;
		const e = win[clamp(Math.round(y * scale), 0, ch - 1) * cw + clamp(Math.round(x * scale), 0, cw - 1)];
		ctx.globalAlpha = a * e;
		ctx.fillStyle = `rgb(${P.snow.join(',')})`;
		ctx.beginPath(); ctx.arc(x * scale, y * scale, p.r * scale, 0, 6.283); ctx.fill();
	}
	ctx.globalAlpha = 1;

	// 5. The fish, far to near.
	const order = new Uint32Array(N);
	for (let i = 0; i < N; i++) order[i] = i;
	order.sort((a, b) => sz[b] - sz[a]);
	const fc = S.fctx, gc = S.gctx;
	fc.setTransform(1, 0, 0, 1, 0, 0); fc.clearRect(0, 0, cw, ch);
	gc.setTransform(1, 0, 0, 1, 0, 0); gc.clearRect(0, 0, cw, ch);
	const tint = P.tint, sun = P.sun;
	for (let o = 0; o < N; o++) {
		const i = order[o], b = i * stride;
		const px = sx[i] * scale, py = sy[i] * scale;
		if (px < -20 || px > cw + 20 || py < -20 || py > ch + 20) continue;
		const pi = clamp(Math.round(py), 0, ch - 1) * cw + clamp(Math.round(px), 0, cw - 1);
		const e = win[pi];
		if (e < 0.01) continue;
		const x = d[b], y = d[b + 1], z = d[b + 2];
		let vx = d[b + 3], vy = d[b + 4], vz = d[b + 5];
		const sp = Math.hypot(vx, vy, vz) + 1e-6; vx /= sp; vy /= sp; vz /= sp;
		// Up, square to the heading; side = forward x up.
		let ux = -vy * vx, uy = 1 - vy * vy, uz = -vy * vz;
		const ul = Math.hypot(ux, uy, uz) + 1e-6; ux /= ul; uy /= ul; uz /= ul;
		let qx = vy * uz - vz * uy, qy = vz * ux - vx * uz, qz = vx * uy - vy * ux;
		// Roll: into the turn (lateral acceleration), plus the fish's own.
		const alat = d[b + 6] * qx + d[b + 7] * qy + d[b + 8] * qz;
		const roll = Math.atan(0.28 * alat) + d[b + 9];
		const cr = Math.cos(roll), sr = Math.sin(roll);
		const nux = cr * ux + sr * qx, nuy = cr * uy + sr * qy, nuz = cr * uz + sr * qz;
		qx = vy * nuz - vz * nuy; qy = vz * nux - vx * nuz; qz = vx * nuy - vy * nux;
		ux = nux; uy = nuy; uz = nuz;
		// The view ray and the flank that faces the viewer.
		let dx = x - CPOS[0], dy = y - CPOS[1], dz = z - CPOS[2];
		const dl = Math.hypot(dx, dy, dz); dx /= dl; dy /= dl; dz /= dl;
		let dn = dx * qx + dy * qy + dz * qz;
		let nx = qx, ny = qy, nz = qz;
		if (dn > 0) { nx = -nx; ny = -ny; nz = -nz; dn = -dn; }
		const edge = Math.abs(dn);  // 1: flank square to the viewer; 0: end on
		// Mirror: the fish shows the light that arrives along r.
		const rx = dx - 2 * dn * nx, ry = dy - 2 * dn * ny, rz = dz - 2 * dn * nz;
		const el = ry;
		const sh = shaftAt(sx[i], sy[i], ph);
		const sunDot = Math.max(0, rx * SUN[0] + ry * SUN[1] + rz * SUN[2]);
		const L = lit[i], Lu = 0.25 + 0.75 * L;
		const glint = P.glint * Math.pow(sunDot, 24) * (0.25 + sh) * 3.2 * L;
		const wc = [water[pi * 3], water[pi * 3 + 1], water[pi * 3 + 2]];
		// The reflected light: the water beside the fish when the mirror is level, the bright water overhead
		// as it tilts up (less of it low in the ball, in the school's own shadow), dark water as it tilts down.
		const up = el > 0 ? Math.pow(el, 0.9) : 0, below = el < 0 ? Math.max(P.floor, 1 + P.down * el) : 1;
		// Mostly mirror; partly the fish's own dark back and pale belly, seen more when it is end on.
		const mirror = 0.55 + 0.45 * edge;
		const col = [0, 0, 0];
		for (let c = 0; c < 3; c++) {
			const ref = (wc[c] + (P.sky[c] * Lu - wc[c]) * up) * below;
			let v = tint[c] * (ref * mirror + (1 - mirror) * 0.55 * wc[c]) + sun[c] * glint;
			if (v > 190) v = 190 + 65 * (1 - Math.exp(-(v - 190) / 65));
			col[c] = v;
		}
		// Depth haze, the calm water behind the letters, and the window into the page.
		const fog = P.fog[0] + (P.fog[1] - P.fog[0]) * smooth(70, 132, sz[i]);
		const cm = P.dim * calm[pi];
		const lum = (col[0] + col[1] + col[2]) / 3;
		for (let c = 0; c < 3; c++) {
			let v = col[c] + (wc[c] - col[c]) * fog;
			v = v + (wc[c] - v) * cm;
			col[c] = page[c] + (v - page[c]) * e;
		}
		fc.fillStyle = `rgb(${col[0] | 0},${col[1] | 0},${col[2] | 0})`;
		// Body: the outline of an ellipsoid (length 1, height 0.19, width 0.12 BL), projected.
		const Z = sz[i], kk = F * scale / Z * d[b + 12] * FISH;
		const [CX, CY] = cam(x, y, z);
		const pr = (ax, ay, az) => {
			const [X, Y, Zc] = [ax, ay * CB - az * SB, ay * SB + az * CB];
			return [kk * (X - CX * Zc / Z), -kk * (Y - CY * Zc / Z)];
		};
		const pf = pr(vx, vy, vz), pu = pr(ux, uy, uz), pq = pr(qx, qy, qz);
		const a1 = 0.5, a2 = 0.095, a3 = 0.06;
		const sxx = pf[0] * pf[0] * a1 * a1 + pu[0] * pu[0] * a2 * a2 + pq[0] * pq[0] * a3 * a3;
		const sxy = pf[0] * pf[1] * a1 * a1 + pu[0] * pu[1] * a2 * a2 + pq[0] * pq[1] * a3 * a3;
		const syy = pf[1] * pf[1] * a1 * a1 + pu[1] * pu[1] * a2 * a2 + pq[1] * pq[1] * a3 * a3;
		const ca = Math.sqrt(sxx) + 1e-6, cb = sxy / ca, cc = Math.sqrt(Math.max(1e-6, syy - cb * cb));
		const bx = px + pf[0] * 0.08, by = py + pf[1] * 0.08;
		fc.setTransform(ca, cb, 0, cc, bx, by);
		fc.beginPath(); fc.arc(0, 0, 1, 0, 6.283); fc.fill();
		// Tail: a forked fin behind the body, swept side to side by the tail beat.
		const tb = 0.32 * d[b + 10];
		const tf = [pf[0] * Math.cos(tb) + pq[0] * Math.sin(tb), pf[1] * Math.cos(tb) + pq[1] * Math.sin(tb)];
		fc.setTransform(tf[0], tf[1], pu[0], pu[1], px - pf[0] * 0.36, py - pf[1] * 0.36);
		fc.beginPath(); fc.moveTo(0.02, 0); fc.lineTo(-0.15, 0.085); fc.lineTo(-0.1, 0); fc.lineTo(-0.15, -0.085); fc.closePath(); fc.fill();
		// A flash blooms a little.
		const g = (lum - 150) / 105 * (1 - cm) * e;
		if (g > 0) {
			gc.globalAlpha = Math.min(1, g) * P.glow;
			const wh = P.glowWhite;
			gc.fillStyle = `rgb(${col.map(v => (v + (255 - v) * wh) | 0).join(',')})`;
			gc.setTransform(ca * 2.2, cb * 2.2, 0, cc * 2.2 + 1.2 * scale, bx, by);
			gc.beginPath(); gc.arc(0, 0, 1, 0, 6.283); gc.fill();
		}
	}
	fc.setTransform(1, 0, 0, 1, 0, 0);
	gc.setTransform(1, 0, 0, 1, 0, 0);
	gc.globalAlpha = 1;
	ctx.setTransform(1, 0, 0, 1, 0, 0);
	ctx.drawImage(S.fish, 0, 0);
	ctx.globalCompositeOperation = 'lighter';
	ctx.filter = `blur(${(2.2 * scale).toFixed(1)}px)`;
	ctx.drawImage(S.glow, 0, 0);
	ctx.filter = 'none';
	ctx.globalCompositeOperation = 'source-over';
	// 6. Shafts in front of the school too (the light is in all the water between it and the viewer).
	if (P.front > 0) {
		const fi = S.frctx.createImageData(cw, ch), fd = fi.data;
		for (let i = 0; i < cw * ch; i++) {
			const a = Math.min(1, shaftImg[i] * P.front * 2.0) * win[i] * (1 - calm[i] * 0.8);
			const c = S.theme === 'dark' ? P.shaft : [255, 255, 255];
			fd[i * 4] = c[0]; fd[i * 4 + 1] = c[1]; fd[i * 4 + 2] = c[2]; fd[i * 4 + 3] = a * 255;
		}
		S.frctx.putImageData(fi, 0, 0);
		ctx.drawImage(S.front, 0, 0);
	}
}

export async function png() {
	const blob = await new Promise(r => S.canvas.toBlob(r, 'image/png'));
	const buf = new Uint8Array(await blob.arrayBuffer());
	let s = '';
	for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
	return btoa(s);
}
