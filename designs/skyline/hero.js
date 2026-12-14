// Hero: a person's real GitHub contribution calendar for the last year, lifted into a city of light.
// One slender column per day (weeks x 7 weekdays, like the profile graph); height = that day's
// contributions, linear. Top caps use GitHub's own contribution greens. Canvas 2D, frame by frame.
//
// The name, role and totals are vector text that build.py lays over this image. Under them this draws a
// soft halo in the page colour, so they stay readable when a busy stretch of the year rises behind them.
export const W = 1700, H = 1160, FPS = 20, LOOP = 8;
const TOP = 22; // content is laid out in a 1700 x 1100 box, moved down by TOP
const MIN_SCALE = 24; // a quiet year stays low: the tallest column stands for at least this many contributions

let D, L, theme, ctx, glow, gctx, halo, cols, byDay, P, pal, busiest, scaleMax, tag, S = 1;

const DEG = Math.PI / 180;
const TH = 18 * DEG, PH = 32 * DEG;
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const easeOut = x => 1 - (1 - clamp(x)) ** 3;
const easeInOut = x => { x = clamp(x); return x < 0.5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2; };
const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
const rgb = (c, a = 1) => `rgba(${c.map(v => Math.round(clamp(v, 0, 255))).join(',')},${a})`;
function ramp(stops, s) {
	for (let i = 1; i < stops.length; i++) {
		if (s <= stops[i][0]) {
			const [s0, c0] = stops[i - 1], [s1, c1] = stops[i];
			return mix(hex(c0), hex(c1), (s - s0) / (s1 - s0));
		}
	}
	return hex(stops.at(-1)[1]);
}

const PALETTES = {
	dark: {
		bg: [13, 17, 23], ink: [230, 237, 243], muted: [145, 152, 161], faint: [88, 98, 110],
		dot: 'rgba(120,135,150,0.42)', floorLine: 'rgba(120,135,150,0.28)',
		ghostTop: [24, 32, 42], ghostFront: [17, 23, 31], ghostLeft: [14, 19, 26], ghostEdge: 'rgba(130,160,185,0.16)',
		ramp: [[0, '#0e4429'], [0.3, '#006d32'], [0.55, '#26a641'], [0.8, '#39d353'], [1, '#b8f8c4']],
		accent: [63, 185, 80], glow: true,
	},
	light: {
		bg: [255, 255, 255], ink: [31, 35, 40], muted: [89, 99, 110], faint: [150, 160, 170],
		dot: 'rgba(140,150,160,0.6)', floorLine: 'rgba(140,150,160,0.45)',
		ghostTop: [255, 255, 255], ghostFront: [255, 255, 255], ghostLeft: [255, 255, 255], ghostEdge: 'rgba(110,120,130,0.30)',
		ramp: [[0, '#9be9a8'], [0.33, '#40c463'], [0.66, '#30a14e'], [1, '#216e39']],
		accent: [26, 127, 55], glow: false,
	},
};

// o: { theme, data (contributions.py), layout: { halo: [text runs under the vector text], keep: [[x0, y0, x1, y1]] },
//      scale: frame pixels per canvas unit (1 when not given), size: [w, h] of the frames in pixels }
export function setup(o) {
	D = o.data;
	L = o.layout ?? { halo: [], keep: [] };
	theme = o.theme ?? 'dark';
	pal = PALETTES[theme];
	S = o.scale ?? 1;
	const [w, h] = o.size ?? [Math.ceil(W * S), Math.ceil(H * S)];
	const cv = document.getElementById('c');
	cv.width = w; cv.height = h;
	ctx = cv.getContext('2d');
	glow = document.createElement('canvas');
	glow.width = w; glow.height = h;
	gctx = glow.getContext('2d');

	// Fit the weeks x 7 calendar between L and R; its front-left corner sits at y = BOTTOM.
	const Lx = 60, R = 1640, BOTTOM = 1030, HMAX = 540;
	const c = (R - Lx) / (D.weeks * Math.cos(TH) + 7 * Math.sin(TH));
	const oy = BOTTOM - 7 * c * Math.cos(TH) * Math.sin(PH);
	scaleMax = Math.max(D.max, MIN_SCALE);
	const hw = HMAX / (scaleMax * Math.cos(PH)); // world units per contribution
	P = { c, ox: Lx, oy, hw };

	// Time-warped sweep: quiet weeks pass quickly, busy days get more time.
	const max = Math.max(D.max, 1);
	const wts = D.days.map(d => 0.05 + Math.sqrt(d.count / max));
	const sum = wts.reduce((a, b) => a + b, 0);
	let acc = 0;
	cols = D.days.map((d, i) => {
		const start = acc / sum;
		acc += wts[i];
		const inset = 0.19 * c;
		const x0 = d.week * c + inset, x1 = (d.week + 1) * c - inset;
		const z0 = d.weekday * c + inset, z1 = (d.weekday + 1) * c - inset;
		const depth = -((x0 + x1) / 2) * Math.sin(TH) + ((z0 + z1) / 2) * Math.cos(TH);
		return { ...d, i, x0, x1, z0, z1, h: d.count * hw, s: (d.count / scaleMax) ** 0.6, start, depth };
	});
	byDay = cols.slice();
	busiest = D.busiest ? cols.find(k => k.date === D.busiest.date) : null;
	cols.sort((a, b) => a.depth - b.depth);
	halo = haloLayer();
	tag = placeBusiest();
	return { fps: FPS, loop: LOOP, total: D.total, c, busiest: tag && { side: tag.side, ring: tag.ring } };
}

function proj(X, Y, Z) {
	const xr = X * Math.cos(TH) + Z * Math.sin(TH);
	const zr = -X * Math.sin(TH) + Z * Math.cos(TH);
	return [P.ox + xr, P.oy - Y * Math.cos(PH) + zr * Math.sin(PH)];
}

function poly(g, pts) {
	g.beginPath();
	pts.forEach(([x, y], k) => (k ? g.lineTo(x, y) : g.moveTo(x, y)));
	g.closePath();
}

// Draw in canvas units, moved down by dy, onto the frame's pixels.
const at = (g, dy = 0) => g.setTransform(S, 0, 0, S, 0, S * dy);
const hits = (a, b, m = 0) => a[0] < b[2] + m && b[0] < a[2] + m && a[1] < b[3] + m && b[1] < a[3] + m;
const clear = (box, m = 14) => !L.keep.some(k => hits(box, k, m));

// The page colour under the vector text, blurred: drawn once, laid over every frame.
function haloLayer() {
	if (!L.halo.length) return null;
	const cv = document.createElement('canvas');
	cv.width = ctx.canvas.width; cv.height = ctx.canvas.height;
	const g = cv.getContext('2d');
	at(g, TOP);
	g.textBaseline = 'alphabetic';
	g.lineJoin = 'round';
	for (const r of L.halo) {
		g.font = `${r.weight} ${r.size}px ${r.family}`;
		g.letterSpacing = `${r.tracking ?? 0}px`;
		g.textAlign = r.align ?? 'left';
		g.filter = `blur(${(Math.max(3, r.size * 0.05) * S).toFixed(2)}px)`;
		g.fillStyle = g.strokeStyle = rgb(pal.bg);
		g.lineWidth = Math.max(8, r.size * 0.2);
		for (let k = 0; k < 2; k++) { g.strokeText(r.text, r.x, r.y); g.fillText(r.text, r.x, r.y); }
	}
	return cv;
}

// Timeline (s): hold 0-1.9, drain 1.9-2.4, sweep from 2.45 (all columns settled by ~7.1), hold to 8.
const DRAIN0 = 1.9, DRAIN1 = 2.4, SWEEP0 = 2.45, SWEEP = 4.0;
const sweepStart = col => SWEEP0 + SWEEP * col.start;
function state(col, t) {
	if (t < DRAIN0) return { f: 1, heat: 0 };
	if (t < DRAIN1) {
		const lag = (1 - col.week / Math.max(1, D.weeks - 1)) * 0.25;
		return { f: 1 - easeInOut((t - DRAIN0 - lag) / (DRAIN1 - DRAIN0 - 0.25)), heat: 0 };
	}
	const st = sweepStart(col);
	if (t < st) return { f: 0, heat: 0 };
	const dur = 0.3 + 0.5 * (col.count / Math.max(D.max, 1));
	const dt = t - st;
	// Heat snaps off below 0.2 so the last step is big enough for the WebP encoder to keep.
	const heat = Math.exp(-dt / 0.45);
	return { f: easeOut(dt / dur), heat: heat < 0.2 ? 0 : heat };
}

function faces(col, h) {
	const { x0, x1, z0, z1 } = col;
	return {
		top: [proj(x0, h, z0), proj(x1, h, z0), proj(x1, h, z1), proj(x0, h, z1)],
		front: [proj(x0, 0, z1), proj(x1, 0, z1), proj(x1, h, z1), proj(x0, h, z1)],
		left: [proj(x0, 0, z0), proj(x0, 0, z1), proj(x0, h, z1), proj(x0, h, z0)],
	};
}

function vgrad(g, pts, cBottom, cTop) {
	const yb = Math.max(...pts.map(p => p[1])), yt = Math.min(...pts.map(p => p[1]));
	const gr = g.createLinearGradient(0, yb, 0, yt);
	gr.addColorStop(0, cBottom);
	gr.addColorStop(1, cTop);
	return gr;
}

function hatch(g, pts, color, step, slope) {
	g.save();
	poly(g, pts);
	g.clip();
	const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
	const xa = Math.min(...xs) - 2, xb = Math.max(...xs) + 2, ya = Math.min(...ys), yb = Math.max(...ys);
	g.strokeStyle = color;
	g.lineWidth = 0.9;
	g.beginPath();
	const span = (xb - xa) * slope;
	// The lines sit on a grid fixed to the canvas, not to the face: a rising column only uncovers more of them, so
	// a frame changes just the column's top and the flipbook stays small.
	const k0 = xa * slope + Math.floor((ya - Math.abs(span) - step - xa * slope) / step) * step;
	for (let k = k0; k < yb + Math.abs(span); k += step) { g.moveTo(xa, k); g.lineTo(xb, k + span); }
	g.stroke();
	g.restore();
}

function ghost(g, col) {
	const f = faces(col, col.h);
	for (const [pts, c] of [[f.left, pal.ghostLeft], [f.front, pal.ghostFront], [f.top, pal.ghostTop]]) {
		poly(g, pts);
		g.fillStyle = rgb(c);
		g.fill();
		g.strokeStyle = pal.ghostEdge;
		g.lineWidth = 1;
		g.stroke();
	}
}

function litDark(g, col, f, heat) {
	const base = ramp(pal.ramp, col.s);
	const hot = mix(base, [255, 255, 255], 0.85 * heat);
	const h = col.h * f;
	const fc = faces(col, h);
	const bg = pal.bg;
	poly(g, fc.left);
	g.fillStyle = vgrad(g, fc.left, rgb(mix(base, bg, 0.93)), rgb(mix(base, bg, 0.55)));
	g.fill();
	poly(g, fc.front);
	g.fillStyle = vgrad(g, fc.front, rgb(mix(base, bg, 0.88)), rgb(mix(base, bg, 0.3)));
	g.fill();
	poly(g, fc.top);
	g.fillStyle = rgb(hot);
	g.fill();
	g.strokeStyle = rgb(mix(hot, [255, 255, 255], 0.4), 0.9);
	g.lineWidth = 1;
	g.stroke();
	// The near vertical edge catches the light.
	const [ex, eyb] = fc.front[0], [, eyt] = fc.front[3];
	const eg = g.createLinearGradient(0, eyb, 0, eyt);
	eg.addColorStop(0, rgb(base, 0));
	eg.addColorStop(1, rgb(mix(base, [255, 255, 255], 0.3), 0.9));
	g.strokeStyle = eg;
	g.beginPath(); g.moveTo(ex, eyb); g.lineTo(ex, eyt); g.stroke();
	// Glow source: the cap and the upper part of the front face.
	poly(gctx, fc.top);
	gctx.fillStyle = rgb(hot);
	gctx.fill();
	poly(gctx, fc.front);
	gctx.fillStyle = vgrad(gctx, fc.front, rgb(base, 0), rgb(base, 0.55));
	gctx.fill();
}

function litLight(g, col, f, heat) {
	const base = ramp(pal.ramp, col.s);
	const ink = pal.ink;
	const h = col.h * f;
	const fc = faces(col, h);
	poly(g, fc.left); g.fillStyle = '#fff'; g.fill();
	hatch(g, fc.left, rgb(ink, 0.55), 2.6, 0.55);
	poly(g, fc.front); g.fillStyle = '#fff'; g.fill();
	hatch(g, fc.front, rgb(ink, 0.32), 4.2, -0.35);
	poly(g, fc.top);
	g.fillStyle = rgb(mix(base, ink, 0.55 * heat));
	g.fill();
	g.strokeStyle = rgb(ink, 0.95);
	g.lineWidth = 1.1;
	for (const k of ['left', 'front', 'top']) { poly(g, fc[k]); g.stroke(); }
}

// A faint mirror image under the glass floor, fading out within REFL px.
const REFL = 150;
function reflections(g, t) {
	const c = P.c, n = D.weeks;
	g.save();
	poly(g, [proj(0, 0, 0), proj(n * c, 0, 0), proj(n * c, 0, 7 * c), proj(0, 0, 7 * c)]);
	g.clip();
	for (const col of cols) {
		if (col.count === 0) continue;
		const { f, heat } = state(col, t);
		if (f <= 0.002) continue;
		const base = ramp(pal.ramp, col.s);
		const hot = mix(base, [255, 255, 255], 0.85 * heat);
		const h = -Math.min(col.h * f, REFL / Math.cos(PH));
		const fc = faces(col, h);
		const [, y0] = fc.front[0];
		for (const [k, a] of [['front', 0.26], ['left', 0.14]]) {
			poly(g, fc[k]);
			const gr = g.createLinearGradient(0, y0, 0, y0 + REFL);
			gr.addColorStop(0, rgb(mix(hot, pal.bg, 0.25), a));
			gr.addColorStop(1, rgb(base, 0));
			g.fillStyle = gr;
			g.fill();
		}
	}
	g.restore();
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const WD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const fmtDate = (iso, withYear = true) => {
	const [y, m, d] = iso.split('-').map(Number);
	return `${d} ${MONTHS[m - 1]}${withYear ? ' ' + y : ''}`;
};

function floor(g, axisAlpha, t) {
	const c = P.c, n = D.weeks;
	poly(g, [proj(0, 0, 0), proj(n * c, 0, 0), proj(n * c, 0, 7 * c), proj(0, 0, 7 * c)]);
	g.strokeStyle = pal.floorLine;
	g.lineWidth = 1.2;
	g.stroke();
	g.fillStyle = pal.dot;
	for (const d of D.days) {
		if (d.count > 0) continue;
		const [x, y] = proj((d.week + 0.5) * c, 0, (d.weekday + 0.5) * c);
		g.beginPath();
		g.arc(x, y, 2.3, 0, Math.PI * 2);
		g.fill();
	}
	// A year with no contributions at all: the sweep still reads it out, and each empty day glints as it passes.
	if (D.total === 0 && t >= SWEEP0) {
		for (const col of byDay) {
			const dt = t - sweepStart(col);
			if (dt < 0) continue;
			const heat = Math.exp(-dt / 0.45);
			if (heat < 0.2) continue;
			const [x, y] = proj((col.week + 0.5) * c, 0, (col.weekday + 0.5) * c);
			g.fillStyle = rgb(pal.accent, heat);
			g.beginPath();
			g.arc(x, y, 2.3 + 2.2 * heat, 0, Math.PI * 2);
			g.fill();
		}
	}
	// Month ticks on the front edge; a label every third month, away from the ends.
	g.font = '400 36px GeistMono';
	g.textAlign = 'left';
	g.textBaseline = 'top';
	let last = '';
	for (const d of D.days) {
		const mk = d.date.slice(0, 7);
		if (mk === last) continue;
		last = mk;
		if (d.date.slice(8) > '07') continue;
		const [x, y] = proj(d.week * c, 0, 7 * c);
		const m = Number(d.date.slice(5, 7));
		g.strokeStyle = rgb(pal.faint, 0.8);
		g.lineWidth = 1.2;
		g.beginPath(); g.moveTo(x, y + 8); g.lineTo(x, y + 22); g.stroke();
		const lbl = MONTHS[m - 1].toUpperCase();
		if (m % 3 === 0 && d.week >= 2 && d.week <= D.weeks - 5 && clear([x + 6, y + 22, x + 6 + g.measureText(lbl).width, y + 58])) {
			g.fillStyle = rgb(pal.faint, axisAlpha);
			g.fillText(lbl, x + 6, y + 22);
		}
	}
}

// Where the busiest-day label goes: as in the original, on a leader from the tallest tower up to the top
// row, to its left (or its right, when there's no room); never across the name and role. When the tower
// stands behind the text, the label sits alone at the top right.
function placeBusiest() {
	const b = busiest;
	if (!b) return null;
	const [x, y] = proj((b.x0 + b.x1) / 2, b.h, (b.z0 + b.z1) / 2);
	const ly = 92;
	const num = `${b.count}`, rest = `busiest day, ${fmtDate(b.date, false)} ·`;
	ctx.font = '400 38px GeistMono';
	const rw = ctx.measureText(rest).width, sw = ctx.measureText(' ').width;
	ctx.font = '500 38px GeistMono';
	const lw = rw + sw + ctx.measureText(num).width;
	const ring = clear([x - 10, y - 10, x + 10, y + 10], 4);
	const lead = ring && clear([x - 2, ly - 2, x + 2, y - 10], 10);
	const box = x0 => [x0, ly - 30, x0 + lw, ly + 22];
	const inside = bx => bx[0] >= 24 && bx[2] <= W - 24;
	if (lead) {
		if (inside(box(x - 32 - lw)) && clear(box(x - 32 - lw)) && clear([x - 24, ly - 2, x, ly + 2])) return { x, y, ly, side: 'left', ring, lead, lx: x - 32 - lw, rest, num, rw, sw };
		if (inside(box(x + 32)) && clear(box(x + 32)) && clear([x, ly - 2, x + 24, ly + 2])) return { x, y, ly, side: 'right', ring, lead, lx: x + 32, rest, num, rw, sw };
	}
	const lx = 1640 - lw;
	if (clear(box(lx))) return { x, y, ly, side: 'corner', ring, lead: false, lx, rest, num, rw, sw };
	return null;
}

const sweepAlpha = t => (t < SWEEP0 ? 0 : clamp((t - SWEEP0) / 0.15) * (1 - clamp((t - 6.75) / 0.35)));

// Sweep cursor: a tick under the front edge at the column being lit, with its date and count. It changes almost
// every frame, so it is not drawn here: build.py sets it as vector text over the frames (as a picture it was a
// fifth of the flipbook). In canvas px (y moved down by TOP); null when it doesn't show.
export function cursor(t) {
	t = ((t % LOOP) + LOOP) % LOOP;
	const alpha = sweepAlpha(t);
	let cur = null;
	if (t >= SWEEP0) for (const col of byDay) if ((col.count > 0 || D.total === 0) && t >= sweepStart(col)) cur = col;
	if (!cur || alpha <= 0.01) return null;
	const [x, y] = proj((cur.week + 0.5) * P.c, 0, 7 * P.c);
	const right = x > 420;
	return {
		alpha, tick: [x, y + 6, y + 30],
		text: `${WD[cur.weekday]} ${fmtDate(cur.date, false)} · ${cur.count}`,
		x: x + (right ? 10 : -10), y: y + 66, align: right ? 'right' : 'left',
	};
}

// The busiest day's label (a ring on the tallest tower, a leader up to the top row, the date and count) and the
// legend's last line, which makes way for the sweep cursor. They only fade in and out, so they are not drawn here
// either: build.py sets them as vector text with CSS fades. In canvas px (y moved down by TOP); fades are
// [[time (s), opacity], ...].
export function labels() {
	const hold = [[0, 1], [DRAIN0 - 0.25, 1], [DRAIN0, 0], [7.0, 0], [7.4, 1], [LOOP, 1]];
	const away = [[0, 1], [SWEEP0, 1], [SWEEP0 + 0.15, 0], [6.75, 0], [7.1, 1], [LOOP, 1]];
	const out = { legend: { text: '1 column = 1 day', x: 80, y: 1086, fade: away } };
	if (tag) {
		const { x, y, ly, lx } = tag;
		out.busiest = {
			ring: tag.ring ? [x, y, 9] : null,
			lead: tag.lead ? [[x, y - 10], [x, ly], [x + (tag.side === 'left' ? -22 : 22), ly]] : null,
			rest: { text: tag.rest, x: lx, y: ly + 13 },
			num: { text: tag.num, x: lx + tag.rw + tag.sw, y: ly + 13 },
			fade: hold,
		};
	}
	return out;
}

export function frame(t) {
	t = ((t % LOOP) + LOOP) % LOOP;
	const g = ctx;
	g.globalCompositeOperation = 'source-over';
	g.setTransform(1, 0, 0, 1, 0, 0);
	g.fillStyle = rgb(pal.bg);
	g.fillRect(0, 0, g.canvas.width, g.canvas.height);
	gctx.setTransform(1, 0, 0, 1, 0, 0);
	gctx.clearRect(0, 0, glow.width, glow.height);
	at(gctx);
	at(g, TOP);
	const sweepA = sweepAlpha(t);
	if (pal.glow) reflections(g, t);
	floor(g, clamp(1 - sweepA), t);

	for (const col of cols) {
		if (col.count === 0) continue;
		const { f, heat } = state(col, t);
		ghost(g, col);
		if (f <= 0.002) continue;
		if (pal.glow) litDark(g, col, f, heat);
		else litLight(g, col, f, heat);
	}

	if (pal.glow) {
		g.setTransform(1, 0, 0, 1, 0, S * TOP);
		g.globalCompositeOperation = 'lighter';
		g.filter = `blur(${22 * S}px)`; g.globalAlpha = 0.5; g.drawImage(glow, 0, 0);
		g.filter = `blur(${6 * S}px)`; g.globalAlpha = 0.55; g.drawImage(glow, 0, 0);
		g.filter = 'none'; g.globalAlpha = 1;
		g.globalCompositeOperation = 'source-over';
		at(g, TOP);
	}
	if (halo) {
		g.setTransform(1, 0, 0, 1, 0, 0);
		g.drawImage(halo, 0, 0);
	}
	return document.getElementById('c').toDataURL('image/png');
}
