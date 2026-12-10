// Height fields for "liquid chrome": draw a shape into a 2D canvas, then inflate it.

// Felzenszwalb & Huttenlocher squared distance transform, 1D.
function dt1(f, n, d, v, z) {
	let k = 0;
	v[0] = 0;
	z[0] = -1e30;
	z[1] = 1e30;
	for (let q = 1; q < n; q++) {
		let s = (f[q] + q * q - (f[v[k]] + v[k] * v[k])) / (2 * q - 2 * v[k]);
		while (s <= z[k]) {
			k--;
			s = (f[q] + q * q - (f[v[k]] + v[k] * v[k])) / (2 * q - 2 * v[k]);
		}
		k++;
		v[k] = q;
		z[k] = s;
		z[k + 1] = 1e30;
	}
	k = 0;
	for (let q = 0; q < n; q++) {
		while (z[k + 1] < q) k++;
		d[q] = (q - v[k]) * (q - v[k]) + f[v[k]];
	}
}

// Distance (px) from every pixel where inside(i) is true to the nearest pixel where it's false.
export function edt(inside, w, h) {
	const INF = 1e12;
	const g = new Float64Array(w * h);
	for (let i = 0; i < w * h; i++) g[i] = inside[i] ? INF : 0;
	const n = Math.max(w, h);
	const f = new Float64Array(n), d = new Float64Array(n), z = new Float64Array(n + 1);
	const v = new Int32Array(n);
	for (let x = 0; x < w; x++) {
		for (let y = 0; y < h; y++) f[y] = g[y * w + x];
		dt1(f, h, d, v, z);
		for (let y = 0; y < h; y++) g[y * w + x] = d[y];
	}
	for (let y = 0; y < h; y++) {
		for (let x = 0; x < w; x++) f[x] = g[y * w + x];
		dt1(f, w, d, v, z);
		for (let x = 0; x < w; x++) g[y * w + x] = Math.sqrt(d[x]);
	}
	return g;
}

export function blur(src, w, h, sigma) {
	if (sigma <= 0) return src;
	const r = Math.ceil(sigma * 3);
	const k = new Float32Array(2 * r + 1);
	let sum = 0;
	for (let i = -r; i <= r; i++) sum += k[i + r] = Math.exp(-(i * i) / (2 * sigma * sigma));
	for (let i = 0; i < k.length; i++) k[i] /= sum;
	const tmp = new Float32Array(w * h), out = new Float32Array(w * h);
	for (let y = 0; y < h; y++) {
		const row = y * w;
		for (let x = 0; x < w; x++) {
			let a = 0;
			for (let i = -r; i <= r; i++) {
				const xx = Math.min(w - 1, Math.max(0, x + i));
				a += src[row + xx] * k[i + r];
			}
			tmp[row + x] = a;
		}
	}
	for (let x = 0; x < w; x++) {
		for (let y = 0; y < h; y++) {
			let a = 0;
			for (let i = -r; i <= r; i++) {
				const yy = Math.min(h - 1, Math.max(0, y + i));
				a += tmp[yy * w + x] * k[i + r];
			}
			out[y * w + x] = a;
		}
	}
	return out;
}

// draw(ctx) paints the shape in white. Returns RGBA float data:
//   r: height in px (rounded "inflated" profile), g: coverage, b: outline coverage, a: soft shadow.
export function makeField(w, h, draw, { radius = 40, smooth = 0.3, outline = 7, shadowBlur = 18, shadowDy = 14, round = 0 } = {}) {
	const cv = new OffscreenCanvas(w, h);
	const ctx = cv.getContext('2d');
	ctx.fillStyle = '#fff';
	ctx.strokeStyle = '#fff';
	draw(ctx);
	const px = ctx.getImageData(0, 0, w, h).data;
	let cov = new Float32Array(w * h);
	for (let i = 0; i < w * h; i++) cov[i] = px[i * 4 + 3] / 255;
	if (round > 0) {
		// melt the corners: blur and re-threshold, like a liquid surface tension
		const b = blur(cov, w, h, round);
		const k = round * 2.5;
		for (let i = 0; i < w * h; i++) cov[i] = Math.min(1, Math.max(0, (b[i] - 0.5) * k + 0.5));
	}
	const inside = new Uint8Array(w * h);
	for (let i = 0; i < w * h; i++) inside[i] = cov[i] > 0.5 ? 1 : 0;
	const din = edt(inside, w, h);
	const outside = new Uint8Array(w * h);
	for (let i = 0; i < w * h; i++) outside[i] = 1 - inside[i];
	const dout = edt(outside, w, h);
	const hgt = new Float32Array(w * h);
	for (let i = 0; i < w * h; i++) {
		// signed distance, sub-pixel from coverage
		const d = inside[i] ? din[i] - 0.5 : 0;
		const t = Math.min(1, Math.max(0, d / radius));
		hgt[i] = radius * Math.sqrt(1 - (1 - t) * (1 - t));
	}
	const hs = blur(hgt, w, h, radius * smooth);
	const ol = new Float32Array(w * h);
	for (let i = 0; i < w * h; i++) {
		const d = inside[i] ? 0 : dout[i];
		ol[i] = Math.min(1, Math.max(0, outline + 0.5 - d));
	}
	const sh0 = new Float32Array(w * h);
	for (let i = 0; i < w * h; i++) {
		const y = Math.floor(i / w) - shadowDy;
		sh0[i] = y >= 0 ? Math.max(cov[y * w + (i % w)], 0) : 0;
	}
	const sh = blur(sh0, w, h, shadowBlur);
	const out = new Float32Array(w * h * 4);
	for (let i = 0; i < w * h; i++) {
		out[i * 4] = hs[i] * (inside[i] ? 1 : 0.0);
		out[i * 4 + 1] = cov[i];
		out[i * 4 + 2] = Math.max(ol[i], cov[i]);
		out[i * 4 + 3] = sh[i];
	}
	return out;
}
