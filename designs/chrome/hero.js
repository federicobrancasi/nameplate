// The hero: a name in liquid chrome, Y2K style, inside a chrome ring, with sparkles and bubbles on a sky.
// Ported from the original's src/hero.js. render.mjs drives it frame by frame:
//   setup(scene)    lays out the name, the role pill and the caption, and builds the chrome height fields
//   theme(t)        the sky, the page colour and the two text layers (desktop and phone) for one theme
//   frame(ph, fx)   one frame of the 6 s loop; fx = 0 leaves out the light that moves (sparkles, glints)
// The pill and the caption are not in the frames: they are drawn on their own canvases (fg.desk, fg.phone),
// so the banner can lay them over the frames and switch to larger type on a phone.
import { makeField } from './field.js';
import { createGL, program, floatTexture, canvasTexture, setUniforms } from './gl.js';
import { CHROME_GLSL } from './common.js';

export const W = 1700;
const REF_H = 960; // the original's height; things in its lower part move with the bottom edge
const LIFT = 50; // the ring, the name and the pill sit this much higher than in the original: less sky above them
const NAME = { size: 196, kmax: 1.0, maxW: 1400, cy: 414 - LIFT, half: 114 }; // the original: lines at 300 and 528
const PILL_TOP = 696 - LIFT;

const THEMES = {
	dark: {
		page: '#0d1117',
		sky: [[0, '#030820'], [0.55, '#081f68'], [0.9, '#0d3994'], [1, '#1b5bbd']],
		outline: [0.02, 0.04, 0.16],
		shadow: [0.0, 0.02, 0.12],
	},
	light: {
		page: '#ffffff',
		sky: [[0, '#0b5be8'], [0.42, '#3d9bff'], [0.78, '#a9dcff'], [1, '#effaff']],
		outline: [0.02, 0.10, 0.36],
		shadow: [0.0, 0.10, 0.40],
	},
};

const FS = `#version 300 es
precision highp float;
uniform sampler2D uField, uBg, uRingB, uRingF;
uniform vec2 uRes;
uniform float uPh, uDark, uTilt, uRaySpin, uTurn, uRipple, uSym, uBob, uFx;
uniform vec4 uLine, uOrbit, uName, uBurst;
uniform vec3 uOutline, uShadow, uPage;
uniform vec4 uSpark[16];
uniform vec4 uBub[10];
uniform float uNSpark, uNBub, uGlint;
out vec4 outColor;

${CHROME_GLSL}
vec3 bubble(vec3 col, vec2 p, vec4 b){
	vec2 c = b.xy + vec2(sin(TAU*(uPh + b.w))*0.7, -cos(TAU*(uPh + b.w)))*uBob;
	vec2 d = (p - c)/b.z;
	float l = length(d);
	if (l > 1.1) return col;
	float inside = 1.0 - smoothstep(0.985, 1.015, l);
	float rim = smoothstep(0.62, 1.0, l)*inside;
	vec3 iri = hue(l*1.4 + atan(d.y, d.x)/TAU + b.w);
	col = mix(col, col*0.9 + vec3(0.10, 0.14, 0.18), inside*0.35);
	col += rim*rim*mix(vec3(1.0), iri, 0.7)*0.75;
	col += exp(-dot((d - vec2(-0.36, -0.40))*vec2(1.0, 1.7), (d - vec2(-0.36, -0.40))*vec2(1.0, 1.7))*30.0)*0.95*inside;
	col += exp(-dot((d - vec2(0.42, 0.45)), (d - vec2(0.42, 0.45)))*60.0)*0.25*inside;
	return col;
}

// Ring frame: q in ellipse space, angle of the light running along the ring.
vec2 ringQ(vec2 p){
	mat2 R = mat2(cos(uTilt), -sin(uTilt), sin(uTilt), cos(uTilt));
	return R*(p - uOrbit.xy);
}
vec3 glints(vec2 p, float front){
	vec2 q = ringQ(p);
	vec2 rr = uOrbit.zw;
	float th = TAU*uPh + 0.9;
	vec3 c = vec3(0.0);
	for (int j = 0; j < 7; j++) {
		float t = th - float(j)*0.07;
		if (abs(step(0.0, sin(t)) - front) > 0.5) continue;
		vec2 dd = q - vec2(cos(t), sin(t))*rr;
		float a = 1.0 - float(j)/7.0;
		c += star(dd, (j == 0 ? uGlint : 30.0*a))*(j == 0 ? 1.15 : 0.5*a)*vec3(1.0, 0.97, 0.94);
	}
	return c*uFx;
}
float runLight(vec2 p){
	vec2 q = ringQ(p);
	float ang = atan(q.y/uOrbit.w, q.x/uOrbit.z);
	float th = TAU*uPh + 0.9;
	float d = mod(th - ang + PI, TAU) - PI;
	return exp(-d*d*80.0)*uFx;
}

void main(){
	vec2 p = vec2(gl_FragCoord.x, uRes.y - gl_FragCoord.y);
	vec2 uv = p/uRes;
	vec4 bg = texture(uBg, uv);
	float panel = bg.a;
	// canvas pixels with alpha 0 lose their colour, so the page colour comes in as a uniform
	vec3 col = mix(uPage, bg.rgb, bg.a);
	vec3 anim = col;
	// slow sunburst behind the name: rotates by exactly one ray per loop
	vec2 bd = p - uBurst.xy;
	float ba = atan(bd.y, bd.x);
	float rays = smoothstep(0.2, 0.9, 0.5 + 0.5*cos(uBurst.z*ba - TAU*uPh*uRaySpin));
	anim += rays*uBurst.w*exp(-length(bd)/700.0)*smoothstep(40.0, 260.0, length(bd))*vec3(0.75, 0.9, 1.0);
	for (int i = 0; i < 10; i++) { if (float(i) >= uNBub) break; anim = bubble(anim, p, uBub[i]); }
	col = mix(col, anim, panel);

	vec2 rtilt = vec2(0.30*(p.x - uOrbit.x)/uOrbit.z, 0.0);
	vec4 rb = texture(uRingB, uv);
	col = mix(col, uOutline, rb.b);
	if (rb.g > 0.0) col = mix(col, chrome(uRingB, p, rtilt + vec2(0.0, 0.25)) + runLight(p)*0.6, rb.g);
	col += glints(p, 0.0)*panel*(1.0 - texture(uField, uv).b);

	vec4 f = texture(uField, uv);
	col = mix(col, uShadow, f.a*0.55*panel);
	col = mix(col, uOutline, f.b);
	if (f.g > 0.0) {
		float lc = p.y < (uLine.x + uLine.y)*0.5 ? uLine.x : uLine.y;
		vec2 tilt = vec2(uName.z*(p.x - uName.x)/uName.y, uLine.w*(lc - p.y)/uLine.z);
		col = mix(col, chrome(uField, p, tilt), f.g);
	}

	vec4 rf = texture(uRingF, uv);
	col = mix(col, uShadow, rf.a*0.35*panel);
	col = mix(col, uOutline, rf.b);
	if (rf.g > 0.0) col = mix(col, chrome(uRingF, p, rtilt + vec2(0.0, -0.25)) + runLight(p)*0.6, rf.g);

	vec3 fx = glints(p, 1.0);
	for (int i = 0; i < 16; i++) {
		if (float(i) >= uNSpark) break;
		vec4 s = uSpark[i];
		float k = (i % 3 == 0) ? 2.0 : 1.0;
		float tw = pow(max(0.0, sin(TAU*(uPh*k + s.w))), 5.0);
		fx += star(p - s.xy, s.z*(0.55 + 0.45*tw))*tw*vec3(0.95, 0.98, 1.0)*uFx;
	}
	col += fx*panel;
	outColor = vec4(clamp(col, 0.0, 1.0), 1.0);
}`;

function roundRect(ctx, x, y, w, h, r) {
	ctx.beginPath();
	ctx.moveTo(x + r, y);
	ctx.arcTo(x + w, y, x + w, y + h, r);
	ctx.arcTo(x + w, y + h, x, y + h, r);
	ctx.arcTo(x, y + h, x, y, r);
	ctx.arcTo(x, y, x + w, y, r);
	ctx.closePath();
}

// The Aqua gel pill, as in the original. It may hold more than one line: `line` is the height of a one-line pill.
function aquaPill(ctx, x, y, w, h, dark, line = h) {
	const r = h / 2;
	const pal = ['#bff3ff', '#29a8ff', '#0058d6', '#38d0ff'];
	ctx.save();
	ctx.shadowColor = dark ? 'rgba(0,10,40,0.6)' : 'rgba(0,40,120,0.35)';
	ctx.shadowBlur = Math.min(h, 96) * 0.35;
	ctx.shadowOffsetY = Math.min(h, 96) * 0.12;
	roundRect(ctx, x, y, w, h, r);
	const g = ctx.createLinearGradient(0, y, 0, y + h);
	g.addColorStop(0, pal[0]);
	g.addColorStop(0.45, pal[1]);
	g.addColorStop(0.55, pal[2]);
	g.addColorStop(1, pal[3]);
	ctx.fillStyle = g;
	ctx.fill();
	ctx.restore();
	// rim
	ctx.save();
	roundRect(ctx, x + 1, y + 1, w - 2, h - 2, r - 1);
	ctx.lineWidth = 2.5;
	ctx.strokeStyle = 'rgba(0,30,110,0.75)';
	ctx.stroke();
	// top gloss: as on a one-line pill, also when the pill holds more lines (then inside its rounder ends)
	const g1 = Math.min(h, line);
	const inset = h > line ? r * 0.62 : h * 0.22;
	if (h > line) {
		roundRect(ctx, x, y, w, h, r);
		ctx.clip();
	}
	roundRect(ctx, x + inset, y + g1 * 0.07, w - 2 * inset, g1 * 0.44, g1 * 0.22);
	const gl = ctx.createLinearGradient(0, y + g1 * 0.07, 0, y + g1 * 0.51);
	gl.addColorStop(0, 'rgba(255,255,255,0.95)');
	gl.addColorStop(1, 'rgba(255,255,255,0.12)');
	ctx.fillStyle = gl;
	ctx.fill();
	// bottom glow
	const bg = ctx.createRadialGradient(x + w / 2, y + h * 1.05, 0, x + w / 2, y + h * 1.05, w * 0.45);
	bg.addColorStop(0, 'rgba(160,250,255,0.55)');
	bg.addColorStop(1, 'rgba(160,250,255,0)');
	roundRect(ctx, x, y, w, h, r);
	ctx.clip();
	ctx.fillStyle = bg;
	ctx.fillRect(x, y + h * 0.5, w, h * 0.5);
	ctx.restore();
}

function textShadowed(ctx, text, x, y, fill, shadow, blur, dy) {
	ctx.save();
	ctx.shadowColor = shadow;
	ctx.shadowBlur = blur;
	ctx.shadowOffsetY = dy;
	ctx.fillStyle = fill;
	ctx.fillText(text, x, y);
	ctx.restore();
}

// ✦ as a shape (the fonts have no glyph for it): four points with curved sides.
function sparkGlyph(ctx, x, y, r, fill, shadow, blur, dy) {
	const k = r * 0.16;
	ctx.save();
	ctx.shadowColor = shadow;
	ctx.shadowBlur = blur;
	ctx.shadowOffsetY = dy;
	ctx.fillStyle = fill;
	ctx.beginPath();
	ctx.moveTo(x, y - r);
	ctx.quadraticCurveTo(x + k, y - k, x + r, y);
	ctx.quadraticCurveTo(x + k, y + k, x, y + r);
	ctx.quadraticCurveTo(x - k, y + k, x - r, y);
	ctx.quadraticCurveTo(x - k, y - k, x, y - r);
	ctx.fill();
	ctx.restore();
}

// ---------------------------------------------------------------- layout

const mctx = new OffscreenCanvas(16, 16).getContext('2d');
const SANS = s => `700 ${s}px "Open Sans"`;
function measure(font, text, spacing = '0px') {
	mctx.font = font;
	mctx.letterSpacing = spacing;
	return mctx.measureText(text).width;
}

// Greedy word wrap, then balanced: the narrowest measure that needs no more lines.
function wrap(text, font, width) {
	const greedy = w => {
		const out = [];
		let cur = '';
		for (const word of text.split(/\s+/).filter(Boolean)) {
			const trial = cur ? `${cur} ${word}` : word;
			if (cur && measure(font, trial) > w) { out.push(cur); cur = word; } else cur = trial;
		}
		return cur ? [...out, cur] : out;
	};
	let rows = greedy(width);
	if (rows.length > 1) {
		let lo = width * 0.4, hi = width;
		for (let i = 0; i < 14; i++) {
			const mid = (lo + hi) / 2;
			if (greedy(mid).length <= rows.length) hi = mid; else lo = mid;
		}
		rows = greedy(hi);
	}
	return rows;
}

// The pill's text at the largest size in [min, max] that needs at most maxLines lines.
function pillText(text, max, min, maxW, maxLines) {
	let best = null;
	for (let s = max; s >= min; s -= 1) {
		const rows = wrap(text, SANS(s), maxW - 2 * PAD_X * s);
		best = { size: s, rows };
		if (rows.length <= maxLines) break;
	}
	return best;
}
const PAD_X = 1.2; // pill padding, in text sizes
const TEXT_W = 1440; // the widest the pill and caption get on desktop, clear of the bubbles at the sides
const SEP = 1.9; // the ✦ between caption items, in text sizes

// The caption: its items on one line between ✦ when they fit (down to min), else one item per line, wrapped.
function captionText(items, max, min, maxW) {
	if (!items.length) return null;
	const lineW = (s, its) => its.reduce((a, t) => a + measure(SANS(s), t), 0) + SEP * s * (its.length - 1);
	for (let s = max; s >= min; s -= 1) if (lineW(s, items) <= maxW) return { size: s, rows: [items] };
	const rows = [];
	for (const it of items) for (const r of wrap(it, SANS(max), maxW)) rows.push([r]);
	return { size: max, rows };
}

function pillBox(p) {
	if (!p) return null;
	const s = p.size, n = p.rows.length;
	const tw = Math.max(...p.rows.map(r => measure(SANS(s), r)));
	const h = n === 1 ? s * 1.92 : n * s * 1.22 + s * 0.8;
	const w = Math.max(tw + 2 * PAD_X * s + (n > 1 ? h * 0.12 : 0), s * 8);
	return { ...p, w, h, x: (W - w) / 2 };
}

// Stack the pill and the caption from PILL_TOP down. Returns the y of everything and the bottom of the text.
function stack(pill, cap, gap, top) {
	let y = top;
	const out = { pill: null, cap: null };
	if (pill) { out.pill = { ...pill, y }; y += pill.h; }
	if (cap) {
		const step = cap.size * 1.2;
		let c = pill ? y + gap * cap.size / 46 + cap.size : y + cap.size * 0.9;
		out.cap = { ...cap, ys: cap.rows.map((_, i) => c + i * step) };
		y = out.cap.ys[out.cap.ys.length - 1] + cap.size / 2;
	}
	out.bottom = y;
	return out;
}

function layout(scene) {
	const { lines, head, tail, before } = scene;
	// the name: the original's size, smaller when a line would run past the ring
	const k0 = Math.min(NAME.kmax, ...lines.map(l => NAME.maxW / measure(`900 ${NAME.size}px Unbounded`, l, '4px')));
	let k = k0;
	for (let i = 0; i < 4; i++) {
		const w = Math.max(...lines.map(l => measure(`900 ${NAME.size * k}px Unbounded`, l, `${4 * k}px`)));
		k = Math.min(k, k * NAME.maxW / w);
	}
	// a name set smaller gets a flatter ring (its top stays put), so the pill and the caption move up with its bottom
	const flat = lines.length > 1 ? 0.4 * (1 - k) * (NAME.half + 0.36 * NAME.size) : 0;
	const ring = { ...RING, cy: RING.cy - flat, ry: RING.ry - flat };
	const cy = NAME.cy - flat, top = PILL_TOP - 2 * flat;
	const ys = lines.length > 1 ? [cy - NAME.half * k, cy + NAME.half * k] : [cy];

	// desktop: the pill holds the role's first clause, the caption the rest of it and the "before" line
	const items = [tail, before].filter(Boolean);
	let desk = null;
	if (head) {
		const one = pillText(head, 50, 42, TEXT_W, 1);
		desk = pillBox(one.rows.length === 1 ? one : pillText(head, 46, 40, TEXT_W, 3));
	}
	const dCap = captionText(items, 46, 42, TEXT_W);
	const d = stack(desk, dCap, 10, top);
	let H = d.cap ? d.bottom + 50 : d.pill ? d.bottom + 58 : 770 - LIFT - 2 * flat;
	H = Math.max(770 - LIFT - 2 * flat, Math.round(H / 2) * 2);

	// phone (the banner at ~0.18x): larger type, the role only; shrunk until it fits above the bottom edge
	let p = null;
	const pItems = tail ? [tail] : head ? [] : before ? [before] : [];
	for (const withCap of [true, false]) {
		for (let f = 1; f >= 0.7; f -= 0.05) {
			const pp = head ? pillBox(pillText(head, Math.round(76 * f), Math.round(60 * f), 1560, 2)) : null;
			const pc = withCap ? captionText(pItems, Math.round(62 * f), Math.round(56 * f), 1560) : null;
			const st = stack(pp, pc, 8, top);
			p = st;
			if (st.bottom <= H - 28) break;
		}
		if (p.bottom <= H - 28) break;
	}
	return { k, ys, ring, H, desk: d, phone: p };
}

// ---------------------------------------------------------------- drawing

// Where a thing placed at y in the original goes: lifted with the hero (things in the sky above it rise less), and
// things in the original's lower part (below y 600) keep their distance to the bottom edge.
const ly = (y, H) => (y <= 600 ? y - LIFT * Math.min(1, y / 300) : 600 - LIFT + (y - 600) * (H - 600 + LIFT) / (REF_H - 600));

function drawBg(theme, H) {
	const T = THEMES[theme];
	const cv = document.createElement('canvas');
	cv.width = W;
	cv.height = H;
	const ctx = cv.getContext('2d');
	ctx.fillStyle = T.page;
	ctx.fillRect(0, 0, W, H);
	// alpha channel = panel mask, so draw colour and mask separately and merge.
	const g = ctx.createLinearGradient(0, 0, 0, H);
	for (const [o, c] of T.sky) g.addColorStop(o, c);
	ctx.save();
	roundRect(ctx, 0, 0, W, H, 46);
	ctx.clip();
	ctx.fillStyle = g;
	ctx.fillRect(0, 0, W, H);
	// sun bloom
	const sb = ctx.createRadialGradient(W * 0.84, H * 0.12, 0, W * 0.84, H * 0.12, W * 0.42);
	sb.addColorStop(0, theme === 'dark' ? 'rgba(120,200,255,0.45)' : 'rgba(255,255,255,0.85)');
	sb.addColorStop(1, 'rgba(255,255,255,0)');
	ctx.fillStyle = sb;
	ctx.fillRect(0, 0, W, H);
	// Frutiger swooshes along the bottom
	const sw = theme === 'dark' ? [0.10, 0.07] : [0.22, 0.14];
	for (const [a, yy, amp, wdt] of [[sw[0], H * 0.86, 70, 120], [sw[1], H * 0.93, 50, 90]]) {
		ctx.beginPath();
		ctx.moveTo(-20, yy);
		ctx.bezierCurveTo(W * 0.3, yy - amp * 2.2, W * 0.62, yy + amp, W + 20, yy - amp * 1.5);
		ctx.lineTo(W + 20, yy - amp * 1.5 + wdt);
		ctx.bezierCurveTo(W * 0.62, yy + amp + wdt, W * 0.3, yy - amp * 2.2 + wdt, -20, yy + wdt);
		ctx.closePath();
		ctx.fillStyle = `rgba(255,255,255,${a})`;
		ctx.fill();
	}
	if (theme === 'dark') {
		let s = 7;
		const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647);
		for (let i = 0; i < 140; i++) {
			const x = rnd() * W, y = rnd() * H * 0.7, r = rnd() * 1.6 + 0.4;
			ctx.fillStyle = `rgba(200,230,255,${0.25 + rnd() * 0.5})`;
			ctx.beginPath();
			ctx.arc(x, y, r, 0, Math.PI * 2);
			ctx.fill();
		}
	}
	ctx.restore();
	// panel mask into alpha: draw it in a second canvas and combine pixel-wise.
	const m = document.createElement('canvas');
	m.width = W;
	m.height = H;
	const mc = m.getContext('2d');
	roundRect(mc, 0, 0, W, H, 46);
	mc.fillStyle = '#fff';
	mc.fill();
	const a = mc.getImageData(0, 0, W, H).data;
	const im = ctx.getImageData(0, 0, W, H);
	for (let i = 0; i < W * H; i++) im.data[i * 4 + 3] = a[i * 4 + 3];
	ctx.putImageData(im, 0, 0);
	return cv;
}

// The pill and the caption on a transparent canvas, as the original drew them over the hero.
function drawFg(theme, H, L) {
	const dark = theme === 'dark';
	const cv = document.createElement('canvas');
	cv.width = W;
	cv.height = H;
	const ctx = cv.getContext('2d');
	ctx.textAlign = 'center';
	ctx.textBaseline = 'middle';
	if (L.pill) {
		const { x, y, w, h, size, rows } = L.pill;
		aquaPill(ctx, x, y, w, h, dark, size * 1.92);
		ctx.font = SANS(size);
		const lh = size * 1.22, top = y + h / 2 - (rows.length - 1) * lh / 2;
		const sh = size / 50;
		rows.forEach((r, i) => textShadowed(ctx, r, W / 2, top + i * lh + 2 * sh, '#ffffff', 'rgba(0,25,90,0.85)', 4 * sh, 2 * sh));
	}
	if (L.cap) {
		const { size, rows, ys } = L.cap;
		const sh = size / 46;
		const [fill, shadow, blur, dy] = dark ? ['#e8f6ff', 'rgba(0,10,40,0.9)', 6 * sh, 2 * sh] : ['#0a3a92', 'rgba(255,255,255,0.95)', 10 * sh, 0];
		ctx.font = SANS(size);
		rows.forEach((items, i) => {
			const ws = items.map(t => measure(SANS(size), t));
			let x = W / 2 - (ws.reduce((a, b) => a + b, 0) + SEP * size * (items.length - 1)) / 2;
			ctx.textAlign = 'left';
			items.forEach((t, j) => {
				if (j) {
					sparkGlyph(ctx, x + SEP * size / 2, ys[i], size * 0.36, fill, shadow, blur, dy);
					x += SEP * size;
				}
				textShadowed(ctx, t, x, ys[i], fill, shadow, blur, dy);
				x += ws[j];
			});
		});
	}
	return cv;
}

// Four-point "Y2K" stars cast in the same chrome as the name.
const STARS = [[150, 150, 84], [1570, 626, 62], [1600, 166, 40]];
function y2kStar(ctx, x, y, r) {
	const k = r * 0.07;
	ctx.beginPath();
	ctx.moveTo(x, y - r);
	ctx.quadraticCurveTo(x + k, y - k, x + r, y);
	ctx.quadraticCurveTo(x + k, y + k, x, y + r);
	ctx.quadraticCurveTo(x - k, y + k, x - r, y);
	ctx.quadraticCurveTo(x - k, y - k, x, y - r);
	ctx.fill();
}

const RING = { cx: W / 2, cy: 420 - LIFT, rx: 792, ry: 252, tilt: -0.045, w0: 12, w1: 26 };

function drawRing(ctx, front, ring) {
	const { cx, cy, rx, ry, tilt, w0, w1 } = ring;
	const N = 2400;
	for (let i = 0; i < N; i++) {
		const t = (i / N) * Math.PI * 2;
		const s = Math.sin(t);
		if (front ? s < -0.04 : s > 0.04) continue;
		const x0 = Math.cos(t) * rx, y0 = s * ry;
		const x = cx + x0 * Math.cos(tilt) - y0 * Math.sin(tilt);
		const y = cy + x0 * Math.sin(tilt) + y0 * Math.cos(tilt);
		const w = w0 + (w1 - w0) * (0.5 + 0.5 * s);
		ctx.beginPath();
		ctx.arc(x, y, w / 2, 0, Math.PI * 2);
		ctx.fill();
	}
}

let S = null; // the scene: layout, fields and the GL program

// scene: { lines: name lines (upper case), head: the pill's text, tail, before: the caption's items }
export async function setup(scene) {
	await document.fonts.ready;
	const L = layout(scene);
	const { k, ys, H } = L;
	const size = NAME.size * k;
	// the inflation, rim and shadow of the letters scale with them, so small letters are as round as big ones
	const z = Math.max(0.55, Math.min(1, k));
	const field = makeField(W, H, ctx => {
		ctx.font = `900 ${size}px Unbounded`;
		ctx.textAlign = 'center';
		ctx.textBaseline = 'middle';
		ctx.letterSpacing = `${4 * k}px`;
		scene.lines.forEach((l, i) => ctx.fillText(l, W / 2, ys[i]));
		ctx.letterSpacing = '0px';
		for (const [x, y, r] of STARS) y2kStar(ctx, x, ly(y, H), r);
	}, { radius: 30 * z, smooth: 0.3, outline: 8 * z, shadowBlur: 22 * z, shadowDy: Math.round(18 * z), round: 5 * z });
	const ringOpts = { radius: 13, smooth: 0.25, outline: 5, shadowBlur: 10, shadowDy: 10, round: 0 };
	// the back half of the ring shares its field with the chrome frame around the panel
	const ringB = makeField(W, H, ctx => {
		drawRing(ctx, false, L.ring);
		ctx.lineWidth = 13;
		roundRect(ctx, 11, 11, W - 22, H - 22, 36);
		ctx.stroke();
	}, ringOpts);
	const ringF = makeField(W, H, ctx => drawRing(ctx, true, L.ring), ringOpts);
	const { gl, canvas } = createGL(W, H);
	const pr = program(gl, FS);
	floatTexture(gl, 0, W, H, field);
	floatTexture(gl, 3, W, H, ringB);
	floatTexture(gl, 4, W, H, ringF);
	const spark = [
		[372, 214, 70, 0.0], [1338, 236, 56, 0.33], [812, 442, 48, 0.62], [1180, 600, 64, 0.15],
		[520, 610, 44, 0.8], [1515, 120, 40, 0.5], [190, 140, 36, 0.27], [1580, 820, 46, 0.7], [118, 760, 34, 0.9],
		[960, 196, 38, 0.45],
	].map(([x, y, r, w]) => [x, ly(y, H), r, w]);
	const bub = [[118, 612, 50, 0.1], [1606, 772, 50, 0.4], [1440, 112, 26, 0.7], [330, 96, 20, 0.2], [1660, 360, 18, 0.6], [62, 340, 26, 0.85], [96, 846, 20, 0.3]]
		.map(([x, y, r, w]) => [x, ly(y, H), r, w]);
	setUniforms(gl, pr, {
		uField: { int: 0 }, uBg: { int: 1 }, uRingB: { int: 3 }, uRingF: { int: 4 },
		uRes: [W, H],
		uLine: [ys[0], ys[ys.length - 1], 80 * k, 0.32],
		uName: [W / 2, 700, 0.35, 0],
		uOrbit: [L.ring.cx, L.ring.cy, L.ring.rx, L.ring.ry],
		uTilt: L.ring.tilt,
		uRaySpin: 0,
		uSym: 2,
		uBob: 0,
		uGlint: 70,
		uSpark: spark.flat(),
		uNSpark: spark.length,
		uBub: bub.flat(),
		uNBub: bub.length,
	});
	S = { gl, pr, canvas, L, H, fg: {} };
	return { W, H, k: L.k, size, ys, pill: L.desk.pill && { size: L.desk.pill.size, rows: L.desk.pill.rows }, cap: L.desk.cap && { size: L.desk.cap.size, rows: L.desk.cap.rows }, phone: { pill: L.phone.pill && { size: L.phone.pill.size, rows: L.phone.pill.rows }, cap: L.phone.cap && { size: L.phone.cap.size, rows: L.phone.cap.rows } } };
}

export function theme(t) {
	const { gl, pr, H, L } = S;
	const T = THEMES[t];
	canvasTexture(gl, 1, drawBg(t, H));
	setUniforms(gl, pr, {
		uDark: t === 'dark' ? 1 : 0,
		uBurst: [W / 2, L.ring.cy - 10, 28, t === 'dark' ? 0.10 : 0.16],
		uOutline: T.outline,
		uPage: t === 'dark' ? [13 / 255, 17 / 255, 23 / 255] : [1, 1, 1],
		uShadow: T.shadow,
	});
	S.fg = { desk: drawFg(t, H, L.desk), phone: drawFg(t, H, L.phone) };
}

const smooth = x => x * x * x * (x * (6 * x - 15) + 10);

// The environment turns by one period in a quick eased sweep, then holds while the sparkles play.
export function turn(ph) {
	const t0 = 0.06, t1 = 0.32;
	return Math.min(1, Math.max(0, (ph - t0) / (t1 - t0)));
}

export function frame(ph, fx = 1) {
	const { gl, pr, H } = S;
	const k = turn(ph);
	setUniforms(gl, pr, { uPh: ph, uTurn: smooth(k), uRipple: 2.0 * Math.sin(Math.PI * k) ** 2, uFx: fx });
	gl.viewport(0, 0, W, H);
	gl.drawArrays(gl.TRIANGLES, 0, 3);
	gl.finish();
}

export const png = () => S.canvas.toDataURL('image/png');
export const fgPng = v => S.fg[v].toDataURL('image/png');
