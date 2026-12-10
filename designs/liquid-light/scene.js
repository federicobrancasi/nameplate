// Liquid Light: the scene. An aurora of light behind the name, and a drop of liquid glass with a small droplet
// that drifts over it. Numbers are the original design's (13-liquid-light), in its 1440 x 720 design space;
// the name, the role and the drop's path come from the layout that build.py computes for each person.
const W = 1440, H = 720, U = W / 1692;

const PALETTE = {
	// pairs per ribbon: [edge colour, top colour]. Dark: emitted light. Light: what the light leaves behind.
	dark: ['#3ff0d2', '#6b4dff', '#3d8bff', '#b44dff', '#ff6cc4', '#7a5cff'],
	light: ['#5fdcc8', '#9a86ff', '#7fb2ff', '#d68cff', '#ff8cc6', '#a993ff'],
};

export function hero({ theme, layout, period }) {
	const dark = theme === 'dark';
	const drop = layout.drop;
	return {
		W, H, period,
		bg: dark ? '#0d1117' : '#ffffff',
		frostSigma: 14 * U,
		aurora: {
			palette: PALETTE[theme],
			palK: dark ? 1 : 1.6,
			gain: dark ? 1.2 : 1.45,
			fade: 210 * U,
			halo: 0.55,
			maskIn: 0.42,
			ribbons: [
				[0.20, -0.16, 0.17, 1.25],
				[-0.02, 0.10, 0.12, 0.75],
				[0.36, -0.32, 0.10, 0.7],
			],
			blobs: [
				[-0.62, -0.18, 0.36, 0.22],
				[0.70, 0.08, 0.40, 0.22],
				[0.05, 0.34, 0.30, 0.16],
				[0, 0, 0, 0],
			],
		},
		// what lies on the light (and is bent by the glass): the name and the role, as path data in design units
		ink(ctx) {
			for (const it of layout.ink[theme]) {
				ctx.fillStyle = it.fill;
				ctx.globalAlpha = it.alpha;
				ctx.save();
				ctx.translate(it.x, it.y);
				ctx.fill(new Path2D(it.d));
				ctx.restore();
			}
			ctx.globalAlpha = 1;
		},
		glass(th) {
			const R = 168 * U, r = 56 * U;
			const cx = drop.cx + drop.A * Math.sin(th);
			const cy = drop.cy + 0.045 * H * Math.sin(2 * th);
			const phi = -th + 2.2;
			const dist = R + r + (-12 + 56 * Math.cos(2 * th + 0.6)) * U;
			return {
				shapes: [
					{ x: cx, y: cy, hw: R, hh: R, r: R, profile: 1, bezel: R, thick: 90 * U },
					{ x: cx + dist * Math.cos(phi), y: cy + dist * Math.sin(phi), hw: r, hh: r, r, profile: 1, bezel: r, thick: 34 * U },
				],
				material: {
					k: 36 * U, thick: 90 * U, refr: 1.35, ior: 1.5, disp: 0.045, light: [-0.55, -0.83],
					spec: dark ? 1.2 : 1.0, rim: dark ? 0.9 : 0.8, refl: dark ? 0.7 : 0.12, glow: dark ? 1 : 0,
					shadow: dark ? 0.34 : 0.2, shadowBlur: 34 * U, shadowOff: [16 * U, 34 * U], edgeLine: dark ? 0 : 0.4, caustic: dark ? 0.55 : 0,
				},
			};
		},
	};
}

// A link button: the original's pill (13-liquid-light, scenes.js), a frosted liquid-glass capsule over a small light,
// in its 360 x 128 design space; `pill.w` makes it wider for a long label (its two lights spread with it). The label
// is vector in the SVG, on top.
const HUES = {
	// [dark: emitted light], [light: what the light leaves behind]
	azure: { dark: ['#3d8bff', '#6b4dff', '#3ff0d2'], light: ['#6fa8ff', '#9a86ff', '#5fdcc8'] },
	violet: { dark: ['#b44dff', '#ff6cc4', '#6b4dff'], light: ['#c98cff', '#ff8cc6', '#9a86ff'] },
	teal: { dark: ['#3ff0d2', '#3d8bff', '#6bffa8'], light: ['#4fd8c0', '#6fa8ff', '#7fe0a0'] },
	ember: { dark: ['#ff8a4d', '#ff6cc4', '#ffc857'], light: ['#ffab7a', '#ff8cc6', '#ffd27a'] },
};

export function pill({ theme, pill: p }) {
	const w = p.w, h = 128, m = 16, k = w / 360, g = k ** 0.75;
	const dark = theme === 'dark';
	const hue = HUES[p.hue][theme];
	return {
		W: w, H: h, period: 6,
		bg: dark ? '#0d1117' : '#ffffff',
		frostSigma: 12,
		outFade: 8,
		aurora: {
			palette: [hue[0], hue[1], hue[1], hue[2], hue[2], hue[0]],
			palK: dark ? 1 : 2.0,
			gain: dark ? 1.0 : 1.5,
			fade: 10,
			maskIn: 0.7,
			halo: 0,
			seed: p.seed ?? 0,
			ribbons: [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]],
			blobs: [[-0.55 * k, 0.05, 0.34 * g, 0.55], [0.6 * k, -0.05, 0.32 * g, 0.45], [0, 0.3, 0.3 * g, 0.25], [0, 0, 0, 0]],
		},
		glass() {
			return {
				shapes: [{ x: w / 2, y: h / 2 - 2, hw: w / 2 - m, hh: h / 2 - m, r: h / 2 - m, profile: 0, frost: 0.7, bezel: 24, thick: 28 }],
				material: {
					k: 10, thick: 28, refr: 1.2, ior: 1.5, disp: 0.04, light: [-0.6, -0.8],
					spec: dark ? 0.6 : 0.5, rim: dark ? 0.7 : 0.9, refl: dark ? 0.5 : 0.2, glow: 0,
					veil: dark ? ['#0d1117', 0.35] : ['#ffffff', 0.3],
					shadow: dark ? 0.3 : 0.12, shadowBlur: 9, shadowOff: [0, 6], edgeLine: dark ? 0 : 0.3,
				},
			};
		},
	};
}
