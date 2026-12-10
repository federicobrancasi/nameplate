// Liquid Light: a small WebGL2 engine that renders an aurora of light and liquid-glass drops that refract it
// (Snell refraction through a height field, dispersion, Fresnel, rim light, a shadow and a caustic).
// Driven by render.mjs in headless Chrome. All motion is periodic in theta = 2*pi*t/period, so loops are seamless.
//
// Everything works in design units (the original's 1440 x 720 picture); `scale` sets the pixels per design unit,
// so the same scene renders at any density. The banner is stacked from layers, so no large raster ever moves:
//   mode 0  full     the finished picture (for checking)
//   mode 1  glass    only the glass bodies, as straight-alpha sRGB
//   mode 2  light    only the aurora, opaque
//   mode 3  halo     the shade the light takes around the text, as straight-alpha sRGB
//   mode 4  shadow   the drops' shadow and caustic, as straight-alpha sRGB
// Drawn over each other in the order light, halo, text (vector, in the SVG), shadow, glass, they give the
// finished picture.
// The text itself is vector in the SVG, between the halo and the glass.
// With `pill` in the options it renders a link button instead (the original's frosted glass pill, mode 0).
import { hero, pill } from './scene.js';

const canvas = document.getElementById('gl');
let gl, P = {}, T = {}, scene, opts, Wp, Hp;

const VS = `#version 300 es
in vec2 a; void main(){ gl_Position = vec4(a, 0., 1.); }`;

const COMMON = `#version 300 es
precision highp float;
uniform vec2 uRes;       // pixels
uniform vec2 uDim;       // design units
uniform float uScale;    // pixels per design unit
uniform float uTheta, uThetaL;
uniform float uTheme;
uniform int uMode;
out vec4 o;
vec2 px(){ return vec2(gl_FragCoord.x, uRes.y - gl_FragCoord.y) / uScale; }
vec2 rtUv(vec2 p){ return vec2(p.x * uScale / uRes.x, 1. - p.y * uScale / uRes.y); }
vec2 cvUv(vec2 p){ return p * uScale / uRes; }
uint pcg(uint v){ uint s = v * 747796405u + 2891336453u; uint w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u; return (w >> 22u) ^ w; }
float h3(vec3 c){ ivec3 i = ivec3(c); return float(pcg(uint(i.x) + pcg(uint(i.y) + pcg(uint(i.z))))) / 4294967295.; }
float vnoise(vec3 p){
	vec3 i = floor(p) + 512., f = fract(p);
	vec3 u = f * f * f * (f * (f * 6. - 15.) + 10.);
	return mix(mix(mix(h3(i), h3(i + vec3(1, 0, 0)), u.x), mix(h3(i + vec3(0, 1, 0)), h3(i + vec3(1, 1, 0)), u.x), u.y),
	           mix(mix(h3(i + vec3(0, 0, 1)), h3(i + vec3(1, 0, 1)), u.x), mix(h3(i + vec3(0, 1, 1)), h3(i + vec3(1, 1, 1)), u.x), u.y), u.z);
}
vec3 toLin(vec3 c){ return mix(c / 12.92, pow((c + .055) / 1.055, vec3(2.4)), step(.04045, c)); }
vec3 toSrgb(vec3 c){ c = max(c, 0.); return mix(c * 12.92, 1.055 * pow(c, vec3(1. / 2.4)) - .055, step(.0031308, c)); }
mat2 rot(float a){ float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
float sdBox(vec2 p, vec2 b, float r){ vec2 q = abs(p) - b + r; return length(max(q, 0.)) + min(max(q.x, q.y), 0.) - r; }
float dither(){ return (h3(vec3(gl_FragCoord.xy, 1.)) + h3(vec3(gl_FragCoord.yx + 7., 3.)) - 1.) / 255.; }
`;

// Pass 1: the aurora, the halo around the text, then the text. The layers are stacked in sRGB, the way the
// browser stacks the SVG's layers; the result is stored in linear light for the glass.
const FS_SCENE = COMMON + `
uniform sampler2D uInk;
uniform vec3 uBg;              // page background, linear
uniform vec3 uPal[6];          // dark: emission colours; light: absorption
uniform vec4 uRib[3];          // per ribbon: offset y, angle, height, intensity
uniform vec4 uBlob[4];         // per blob: x, y, radius, intensity (scene units)
uniform float uFade;           // edge fade width, design units
uniform float uGain;
uniform float uHalo;
uniform float uSeed;
uniform float uMaskIn;

vec2 flow(vec2 q, float th){
	vec2 w = q;
	w += .060 * vec2(sin(2.3 * w.y + th + uSeed), cos(1.9 * w.x - th + 1.7 + uSeed));
	w += .035 * vec2(sin(4.1 * w.y - 2. * th + 2.1), cos(3.7 * w.x + th + .4));
	w += .018 * vec2(sin(7.3 * w.y + th + 4.0), cos(6.9 * w.x + 2. * th + 2.2));
	return w;
}

vec3 aurora(vec2 q, float th){
	vec2 w = flow(q, th);
	vec3 L = vec3(0);
	for (int k = 0; k < 3; k++){
		vec4 r = uRib[k];
		if (r.w <= 0.) continue;
		float fk = float(k);
		vec2 v2 = rot(r.y) * w;
		float c = r.x + .075 * sin(2.2 * v2.x + th + fk * 2.1 + uSeed) + .035 * sin(4.7 * v2.x - 2. * th + fk * 1.3)
		              + .018 * sin(9.1 * v2.x + 3. * th + fk);
		float v = v2.y - c;                 // > 0 below the curtain edge (y grows downward)
		float below = exp(-pow(max(v, 0.) / .014, 2.)) + exp(-pow(max(v, 0.) / .05, 2.)) * .18;
		float above = exp(-max(-v, 0.) / r.z) * smoothstep(-r.z * 3.2, -r.z * .2, v) * .9 + exp(-pow(min(v, 0.) / .03, 2.)) * .6;
		float prof = v > 0. ? below : above;
		float rays = .62 + .38 * vnoise(vec3(v2.x * 34. + fk * 11., 0., fk * 5.)) * (.6 + .4 * vnoise(vec3(v2.x * 9., 3., fk)));
		float fold = .75 + .25 * sin(v2.x * 13. + 3. * sin(v2.x * 3. + th) + fk);
		float hgt = clamp(-v / (r.z * 2.4), 0., 1.);
		vec3 col = mix(uPal[k * 2], uPal[k * 2 + 1], smoothstep(0., 1., hgt));
		float along = .55 + .45 * sin(v2.x * 2.3 - th + fk * 1.7);
		float thread = exp(-pow(v / .0032, 2.)) * .55 * along;
		L += col * (prof * rays * fold * along + thread) * r.w;
	}
	for (int i = 0; i < 4; i++){
		vec4 b = uBlob[i];
		if (b.w <= 0.) continue;
		vec2 c = b.xy + .05 * vec2(sin(th + float(i) * 1.9), cos(th + float(i) * 2.7));
		vec3 col = uPal[(i * 2 + 1) % 6];
		L += col * b.w * exp(-dot(w - c, w - c) / (b.z * b.z));
	}
	return L;
}

void main(){
	vec2 p = px();
	vec2 q = (p - .5 * uDim) / uDim.y;
	vec3 L = aurora(q, uThetaL) * uGain;
	vec2 r = abs(p - .5 * uDim) / (.5 * uDim - uFade * .25);
	float rr = pow(pow(r.x, 3.) + pow(r.y, 3.), 1. / 3.);
	float m = 1. - smoothstep(uMaskIn, 1., rr);
	L *= m * m * (3. - 2. * m);
	vec3 col = uTheme < .5 ? uBg + (1. - uBg) * (1. - exp(-L)) : uBg * exp(-L);
	vec3 as = toSrgb(col);
	if (uMode == 2){ o = vec4(as, 1.); return; }
	// the light shades away around the text, so it reads (dark: darker, light: paler)
	float halo = 0.;
	float lod = 4. + log2(uScale);
	for (int i = 0; i < 8; i++){
		float a = float(i) * .785398;
		halo += textureLod(uInk, cvUv(p + 14. * vec2(cos(a), sin(a))), lod).a;
	}
	halo = clamp(halo / 8. * 1.6, 0., 1.) * uHalo;
	// dark: the light times (1 - halo) is black over it with this alpha in sRGB; light: white over it
	float ah = uTheme < .5 ? 1. - pow(1. - halo, 1. / 2.2) : halo;
	vec3 hc = uTheme < .5 ? vec3(0) : vec3(1);
	if (uMode == 3){ o = vec4(hc, ah); return; }
	vec3 s = mix(as, hc, ah);
	vec4 t = texture(uInk, cvUv(p));
	s = mix(s, t.rgb, t.a);
	o = vec4(toLin(s), 1.);
}`;

// Separable Gaussian blur (sigma in design units).
const FS_BLUR = COMMON + `
uniform sampler2D uSrc;
uniform vec2 uDir;
uniform float uSigma;
void main(){
	vec2 uv = gl_FragCoord.xy / uRes;
	float sg = uSigma * uScale;
	vec3 acc = vec3(0); float wsum = 0.;
	float st = 1.5 * uScale;
	int n = int(ceil(3. * sg / st));
	for (int i = -n; i <= n; i++){
		float x = float(i) * st;
		float w = exp(-.5 * x * x / (sg * sg));
		acc += w * texture(uSrc, uv + uDir * x / uRes).rgb; wsum += w;
	}
	o = vec4(acc / wsum, 1.);
}`;

// Pass 3: liquid glass over the scene. Glass bodies are height fields (a dome per shape) joined with a smooth
// max, so two bodies that come close grow a liquid bridge and merge, like drops of liquid.
const FS_GLASS = COMMON + `
uniform sampler2D uS, uB;
uniform vec4 uSh[6];          // cx, cy, half w, half h
uniform vec4 uShM[6];         // corner radius, profile (0 squircle, 1 dome), frost, bezel
uniform float uShT[6];        // thickness (glass height)
uniform int uN;
uniform float uK;
uniform float uThick, uRefr, uIor, uDisp;
uniform vec3 uTint;
uniform vec2 uLight;
uniform float uSpec, uRim, uRefl, uGlow, uShadow, uShadowBlur, uCaustic, uEdgeLine;
uniform vec2 uShadowOff;
uniform vec4 uVeil;           // rgb (linear), amount: tones the frosted light inside a pill, for its label
uniform float uOutFade;       // the finished picture fades to the page over this many design units at its edges
uniform vec3 uBg;

float prof(float x, float pf){ x = clamp(x, 0., 1.); return mix(pow(1. - pow(1. - x, 4.), .25), sqrt(1. - (1. - x) * (1. - x)), pf); }
float profInv(float y, float pf){ y = clamp(y, 0., 1.); return mix(1. - pow(1. - y * y * y * y, .25), 1. - sqrt(1. - y * y), pf); }
float smax(float a, float b, float k){ float h = max(k - abs(a - b), 0.) / k; return max(a, b) + h * h * k * .25; }
// x: joined height (negative outside), yzw: blended material (profile, frost, bezel); th: blended thickness
vec4 fieldT(vec2 p, out float th){
	float G = -1e5; vec4 m = vec4(0); float ws = 0.;
	for (int i = 0; i < 6; i++){
		if (i >= uN) break;
		vec4 M = uShM[i];
		float T = uShT[i];
		float s = -sdBox(p - uSh[i].xy, uSh[i].zw, M.x);
		float hi = s > 0. ? T * prof(s / M.w, M.y) : s * T / M.w;
		float w = exp(clamp(hi / (uThick * .2), -40., 40.));
		m += vec4(M.yzw, T) * w; ws += w;
		G = i == 0 ? hi : smax(G, hi, uK);
	}
	m /= ws;
	th = m.w;
	return vec4(G, m.xyz);
}
vec4 field(vec2 p){ float t; return fieldT(p, t); }
// signed distance to the glass outline (negative inside)
float edgeD(vec4 f, float th){ return f.x > 0. ? -f.w * profInv(f.x / th, f.y) : -f.x * f.w / th; }
float hgt(vec2 p){ return max(field(p).x, 0.); }
vec3 bgAt(vec2 p, float frost){
	vec2 uv = rtUv(p);
	return mix(texture(uS, uv).rgb, texture(uB, uv).rgb, frost);
}
void main(){
	vec2 p = px();
	vec3 base = bgAt(p, 0.);
	vec3 col = base;
	float cov = 0., sh = 0.;
	vec3 X = vec3(0), glass = vec3(0);
	float inside = 1e5;          // distance to the glass outline (negative inside)
	if (uN > 0){
		if (uShadow > 0.){
			float tS; vec4 fS = fieldT(p - uShadowOff, tS);
			float ds = edgeD(fS, tS);
			sh = uShadow * (1. - smoothstep(-uShadowBlur, uShadowBlur * .7, ds));
			col *= 1. - sh;
			if (uCaustic > 0.){
				// a glass body focuses light into a soft bright spot inside its shadow
				float hc = clamp(fieldT(p - uShadowOff * 1.25, tS).x / tS, 0., 1.);
				float ca = pow(hc, 5.);
				vec3 lit = texture(uB, rtUv(p)).rgb;
				X = uCaustic * ca * (uTheme < .5 ? lit * 2.2 + vec3(.05, .05, .08) : -(.35 - lit * .35));
				col += X;
			}
		}
		float th; vec4 f = fieldT(p, th);
		float d = edgeD(f, th);
		inside = d;
		if (d < 2.){
			float e = 1.;
			float h = max(f.x, 0.);
			vec2 g = vec2(hgt(p + vec2(e, 0)) - hgt(p - vec2(e, 0)), hgt(p + vec2(0, e)) - hgt(p - vec2(0, e))) / (2. * e);
			vec3 n = normalize(vec3(-g, 1.));
			vec3 I = vec3(0, 0, -1);
			vec3 refr;
			float frost = f.z;
			for (int c = 0; c < 3; c++){
				float eta = 1. / (uIor + (float(c) - 1.) * uDisp);
				vec3 R = refract(I, n, eta);
				vec2 off = R.xy / max(-R.z, .15) * (h + th * .2) * uRefr;
				refr[c] = bgAt(p + off, frost)[c];
			}
			glass = refr * uTint;
			glass = mix(glass, uVeil.rgb, uVeil.a * smoothstep(0., -30., d));
			float F = .04 + .96 * pow(1. - n.z, 5.);
			vec3 env = bgAt(p - n.xy * 160., 1.) * 1.3 + (uTheme < .5 ? vec3(.01, .012, .02) : vec3(.85));
			glass = mix(glass, env, clamp(F * uRefl, 0., 1.));
			glass = mix(glass, uTheme < .5 ? vec3(.35, .4, .6) : vec3(.55, .6, .75), uGlow * .025);
			vec3 L = normalize(vec3(uLight, .22));
			vec3 Hh = normalize(L + vec3(0, 0, 1));
			float spec = pow(max(dot(n, Hh), 0.), 80.) * 1.3;
			vec2 tdir = length(n.xy) > 1e-5 ? normalize(n.xy) : vec2(0);
			float facing = dot(tdir, normalize(uLight));
			float ad = max(-d, 0.);
			float line = exp(-ad / 1.6);
			float soft = exp(-ad / 10.);
			float rim = line * (.25 + pow(max(facing, 0.), 1.2) + .6 * pow(max(-facing, 0.), 1.5)) + soft * .22 * (pow(max(facing, 0.), 2.) + .5 * pow(max(-facing, 0.), 2.));
			glass += spec * uSpec + rim * uRim;
			if (uTheme > .5) glass *= (1. - uEdgeLine * exp(-ad / 1.4) * (.35 + .65 * max(-facing, 0.))) * (1. - uEdgeLine * .35 * soft);
			cov = smoothstep(.8, -.8, d);
			col = mix(col, glass, cov);
		}
	}
	// The layers below these are the light, the halo and the text, so the glass layers only hold what the drops
	// change, in a way that does not depend on what lies below: the shadow is black 'over' it (light times 1 - sh
	// in linear light is about this alpha in sRGB) with the caustic light 'over' that (mode 4, soft, so it is
	// drawn at a low density), and the glass on top (mode 1).
	if (uMode == 1){
		if (cov < .5 / 255.){ o = vec4(0); return; }
		o = vec4(clamp(toSrgb(glass), 0., 1.), cov);
		return;
	}
	if (uMode == 4){
		float aSh = 1. - pow(1. - sh, 1. / 2.2);
		vec3 xs = min(toSrgb(max(X, 0.)), vec3(1));
		float ac = max(xs.r, max(xs.g, xs.b));
		float a = 1. - (1. - aSh) * (1. - ac);
		// well inside the glass it is never seen (the glass layer is opaque there)
		if (a < 1.5 / 255. || inside < -3. / uScale){ o = vec4(0); return; }
		o = vec4(xs / a, a);
		return;
	}
	if (uOutFade > 0.){
		float e = min(min(p.x, uDim.x - p.x), min(p.y, uDim.y - p.y));
		col = mix(uBg, col, smoothstep(0., uOutFade, e));
	}
	o = vec4(toSrgb(col) + dither(), 1.);
}`;

function compile(fs) {
	const mk = (type, src) => {
		const s = gl.createShader(type);
		gl.shaderSource(s, src);
		gl.compileShader(s);
		if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) + '\n' + src.split('\n').map((l, i) => `${i + 1}: ${l}`).join('\n'));
		return s;
	};
	const p = gl.createProgram();
	gl.attachShader(p, mk(gl.VERTEX_SHADER, VS));
	gl.attachShader(p, mk(gl.FRAGMENT_SHADER, fs));
	gl.bindAttribLocation(p, 0, 'a');
	gl.linkProgram(p);
	if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
	const u = {};
	const n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
	for (let i = 0; i < n; i++) {
		const info = gl.getActiveUniform(p, i);
		u[info.name.replace(/\[0\]$/, '')] = gl.getUniformLocation(p, info.name);
	}
	return { p, u };
}

function target(w, h) {
	const tex = gl.createTexture();
	gl.bindTexture(gl.TEXTURE_2D, tex);
	gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, null);
	gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
	gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
	gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
	gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
	const fb = gl.createFramebuffer();
	gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
	gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
	return { tex, fb };
}

function canvasTexture(draw) {
	const c = document.createElement('canvas');
	c.width = Wp; c.height = Hp;
	const ctx = c.getContext('2d');
	ctx.scale(opts.scale, opts.scale);
	if (draw) draw(ctx);
	const tex = gl.createTexture();
	gl.bindTexture(gl.TEXTURE_2D, tex);
	gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
	gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
	gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, c);
	gl.generateMipmap(gl.TEXTURE_2D);
	gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
	gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
	gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
	gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
	return tex;
}

const lin = c => c.map(v => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255);
// Dark theme: colours are emitted light. Light theme: colours are what the light leaves behind (absorption).
const pal = (cols, theme, k = 1) => cols.flatMap(h => {
	const c = lin(hex(h));
	return theme === 'dark' ? c.map(v => v * k) : c.map(v => -Math.log(Math.max(v, 1e-3)) * k);
});

function init(o) {
	opts = { scale: 1, ...o };
	scene = (opts.pill ? pill : hero)(opts);
	Wp = Math.round(scene.W * opts.scale); Hp = Math.round(scene.H * opts.scale);
	canvas.width = Wp; canvas.height = Hp;
	gl = canvas.getContext('webgl2', { preserveDrawingBuffer: true, antialias: false, premultipliedAlpha: false, alpha: true });
	if (!gl.getExtension('EXT_color_buffer_float')) throw new Error('no float targets');
	gl.getExtension('OES_texture_float_linear');
	P.scene = compile(FS_SCENE);
	P.blur = compile(FS_BLUR);
	P.glass = compile(FS_GLASS);
	T.s = target(Wp, Hp); T.b1 = target(Wp, Hp); T.b2 = target(Wp, Hp);
	T.ink = canvasTexture(scene.ink);
	const buf = gl.createBuffer();
	gl.bindBuffer(gl.ARRAY_BUFFER, buf);
	gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
	gl.enableVertexAttribArray(0);
	gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
	const dbg = gl.getExtension('WEBGL_debug_renderer_info');
	return { W: scene.W, H: scene.H, Wp, Hp, period: scene.period, renderer: gl.getParameter(dbg ? dbg.UNMASKED_RENDERER_WEBGL : gl.RENDERER) };
}

function common(prog, t, tl, mode) {
	gl.useProgram(prog.p);
	gl.uniform2f(prog.u.uRes, Wp, Hp);
	gl.uniform2f(prog.u.uDim, scene.W, scene.H);
	gl.uniform1f(prog.u.uScale, opts.scale);
	gl.uniform1f(prog.u.uTheta, (2 * Math.PI * t) / scene.period);
	gl.uniform1f(prog.u.uThetaL, (2 * Math.PI * tl) / scene.period);
	gl.uniform1f(prog.u.uTheme, opts.theme === 'dark' ? 0 : 1);
	gl.uniform1i(prog.u.uMode, mode);
}

function bindTex(prog, name, tex, unit) {
	gl.activeTexture(gl.TEXTURE0 + unit);
	gl.bindTexture(gl.TEXTURE_2D, tex);
	gl.uniform1i(prog.u[name], unit);
}

// mode: see the top of this file (modes 2 and 3 need only the first pass). tl: time of the aurora (defaults to t), so the glass can be drawn for the
// light frame that is on screen at that moment.
function render(t, mode = 0, tl = t) {
	const a = scene.aurora;
	const bg = lin(hex(scene.bg));
	gl.viewport(0, 0, Wp, Hp);
	gl.clearColor(0, 0, 0, 0);

	// 1. the scene (to the screen for the light and halo layers)
	let pr = P.scene;
	common(pr, t, tl, mode);
	gl.bindFramebuffer(gl.FRAMEBUFFER, mode === 2 || mode === 3 ? null : T.s.fb);
	gl.uniform3fv(pr.u.uBg, bg);
	gl.uniform3fv(pr.u.uPal, pal(a.palette, opts.theme, a.palK ?? 1));
	gl.uniform4fv(pr.u.uRib, a.ribbons.flat());
	gl.uniform4fv(pr.u.uBlob, a.blobs.flat());
	gl.uniform1f(pr.u.uFade, a.fade);
	gl.uniform1f(pr.u.uGain, a.gain);
	gl.uniform1f(pr.u.uHalo, a.halo ?? 0);
	gl.uniform1f(pr.u.uSeed, a.seed ?? 0);
	gl.uniform1f(pr.u.uMaskIn, a.maskIn ?? 0.42);
	bindTex(pr, 'uInk', T.ink, 0);
	gl.clear(gl.COLOR_BUFFER_BIT);
	gl.drawArrays(gl.TRIANGLES, 0, 3);
	if (mode === 2 || mode === 3) return;

	// 2. frost blur
	pr = P.blur;
	common(pr, t, tl, mode);
	gl.uniform1f(pr.u.uSigma, scene.frostSigma ?? 18);
	gl.bindFramebuffer(gl.FRAMEBUFFER, T.b1.fb);
	gl.uniform2f(pr.u.uDir, 1, 0);
	bindTex(pr, 'uSrc', T.s.tex, 0);
	gl.drawArrays(gl.TRIANGLES, 0, 3);
	gl.bindFramebuffer(gl.FRAMEBUFFER, T.b2.fb);
	gl.uniform2f(pr.u.uDir, 0, 1);
	bindTex(pr, 'uSrc', T.b1.tex, 0);
	gl.drawArrays(gl.TRIANGLES, 0, 3);

	// 3. glass -> screen
	pr = P.glass;
	common(pr, t, tl, mode);
	gl.bindFramebuffer(gl.FRAMEBUFFER, null);
	gl.clear(gl.COLOR_BUFFER_BIT);
	const g = scene.glass((2 * Math.PI * t) / scene.period);
	const shapes = g.shapes;
	const sh = new Float32Array(24), shm = new Float32Array(24), sht = new Float32Array(6);
	shapes.forEach((s, i) => {
		sh.set([s.x, s.y, s.hw, s.hh], i * 4);
		shm.set([s.r, s.profile ?? 0, s.frost ?? 0, s.bezel ?? 60], i * 4);
		sht[i] = s.thick ?? g.material.thick;
	});
	gl.uniform4fv(pr.u.uSh, sh);
	gl.uniform4fv(pr.u.uShM, shm);
	gl.uniform1fv(pr.u.uShT, sht);
	gl.uniform1i(pr.u.uN, shapes.length);
	const m = g.material;
	gl.uniform1f(pr.u.uK, m.k ?? 40);
	gl.uniform1f(pr.u.uThick, m.thick);
	gl.uniform1f(pr.u.uRefr, m.refr);
	gl.uniform1f(pr.u.uIor, m.ior ?? 1.5);
	gl.uniform1f(pr.u.uDisp, m.disp ?? 0.02);
	gl.uniform3fv(pr.u.uTint, m.tint ?? [1, 1, 1]);
	gl.uniform2fv(pr.u.uLight, m.light);
	gl.uniform1f(pr.u.uSpec, m.spec);
	gl.uniform1f(pr.u.uRim, m.rim);
	gl.uniform1f(pr.u.uRefl, m.refl);
	gl.uniform1f(pr.u.uGlow, m.glow ?? 0);
	gl.uniform1f(pr.u.uShadow, m.shadow ?? 0);
	gl.uniform1f(pr.u.uShadowBlur, m.shadowBlur ?? 30);
	gl.uniform2fv(pr.u.uShadowOff, m.shadowOff ?? [0, 20]);
	gl.uniform1f(pr.u.uCaustic, m.caustic ?? 0);
	gl.uniform1f(pr.u.uEdgeLine, m.edgeLine ?? 0);
	gl.uniform4fv(pr.u.uVeil, m.veil ? [...lin(hex(m.veil[0])), m.veil[1]] : [0, 0, 0, 0]);
	gl.uniform1f(pr.u.uOutFade, scene.outFade ?? 0);
	gl.uniform3fv(pr.u.uBg, bg);
	bindTex(pr, 'uS', T.s.tex, 0);
	bindTex(pr, 'uB', T.b2.tex, 1);
	gl.drawArrays(gl.TRIANGLES, 0, 3);
}

function b64(bytes) {
	let s = '';
	for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
	return btoa(s);
}

// The rendered layer as straight-alpha RGBA rows, top row first, cropped to where it is not transparent
// (with `crop`) or whole. Returns base64 and the box in pixels of this render.
function pixels(t, mode = 0, tl = t, crop = false, pad = 2) {
	render(t, mode, tl);
	const px = new Uint8Array(Wp * Hp * 4);
	gl.readPixels(0, 0, Wp, Hp, gl.RGBA, gl.UNSIGNED_BYTE, px);
	let x0 = 0, y0 = 0, x1 = Wp - 1, y1 = Hp - 1;
	if (crop) {
		x0 = Wp; y0 = Hp; x1 = -1; y1 = -1;
		for (let y = 0; y < Hp; y++) {
			const row = y * Wp * 4;
			for (let x = 0; x < Wp; x++) {
				if (px[row + x * 4 + 3] > 0) {
					if (x < x0) x0 = x;
					if (x > x1) x1 = x;
					if (y < y0) y0 = y;
					if (y > y1) y1 = y;
				}
			}
		}
		if (x1 < 0) return null;
		x0 = Math.max(0, x0 - pad); x1 = Math.min(Wp - 1, x1 + pad);
		y0 = Math.max(0, y0 - pad); y1 = Math.min(Hp - 1, y1 + pad);
	}
	// readPixels rows start at the bottom
	const w = x1 - x0 + 1, h = y1 - y0 + 1;
	const out = new Uint8Array(w * h * 4);
	for (let y = 0; y < h; y++) {
		const sy = y1 - y;
		out.set(px.subarray((sy * Wp + x0) * 4, (sy * Wp + x0 + w) * 4), y * w * 4);
	}
	return { data: b64(out), x: x0, y: Hp - 1 - y1, w, h };
}

window.LL = { init, pixels, ready: true };
