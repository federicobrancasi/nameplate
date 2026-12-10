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
