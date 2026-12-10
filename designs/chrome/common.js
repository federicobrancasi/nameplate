// Shared GLSL: the reflected world and the liquid-chrome shading. Needs uRes, uPh, uTurn, uRipple, uSym.
export const CHROME_GLSL = `
#define TAU 6.28318530718
#define PI 3.14159265359
vec3 hue(float x){ return 0.5 + 0.5*cos(TAU*(x + vec3(0.0, 0.33, 0.67))); }

float ripple(vec2 p){
	return sin(dot(p, vec2(0.014, 0.008)) - TAU*uPh)
		+ 0.7*sin(dot(p, vec2(-0.010, 0.016)) + TAU*2.0*uPh + 1.7)
		+ 0.45*sin(dot(p, vec2(0.005, -0.019)) - TAU*3.0*uPh + 0.4);
}
float Hgt(sampler2D t, vec2 p){
	float h = texture(t, p/uRes).r;
	return h + uRipple*ripple(p)*smoothstep(6.0, 34.0, h);
}

// The world the chrome reflects: holographic sky, a hard horizon, a dark band, a warm iridescent floor,
// two softbox strips and a sun. Periodic in azimuth so a half turn per loop is seamless.
vec3 env(vec3 r){
	float el = asin(clamp(r.y, -1.0, 1.0));
	float A = atan(r.x, r.z)*uSym + TAU*uTurn;
	float hz = 0.06*sin(A) + 0.035*sin(2.0*A + 1.3) - 0.04;
	float e = el - hz;
	vec3 c;
	if (e > 0.0) {
		float s = smoothstep(0.0, 1.1, e);
		c = mix(vec3(0.97, 0.99, 1.0), vec3(0.55, 0.78, 0.98), smoothstep(0.0, 0.25, s));
		c = mix(c, vec3(0.08, 0.26, 0.70), smoothstep(0.25, 1.0, s));
		c *= mix(vec3(1.0), 0.6 + 0.7*hue(A/TAU + e*0.7 + 0.55), 0.14);
		c += exp(-e*70.0)*vec3(1.4);
	} else {
		float g = -e;
		c = mix(vec3(0.006, 0.008, 0.02), vec3(0.20, 0.18, 0.26), smoothstep(0.10, 0.50, g));
		// a pearly, iridescent floor: pink, lilac and mint bands under the dark horizon
		vec3 pearl = mix(vec3(0.96, 0.88, 0.96), 0.5 + 0.5*hue(g*1.4 + A/TAU + 0.85), 0.75);
		c = mix(c, pearl, smoothstep(0.50, 1.25, g));
	}
	float strips = 0.0;
	for (int i = 0; i < 2; i++) {
		float a0 = float(i)*PI + 0.7;
		float da = abs(mod(A - a0 + PI, TAU) - PI);
		float w = (i == 0) ? 0.24 : 0.11;
		strips += smoothstep(w, w*0.7, da)*smoothstep(0.02, 0.07, e)*smoothstep(0.95, 0.75, e);
	}
	c += strips*vec3(1.6, 1.65, 1.7);
	vec2 sd = vec2(mod(A - 2.2 + PI, TAU) - PI, e - 0.35);
	c += exp(-dot(sd, sd)*120.0)*vec3(3.0, 2.8, 2.5);
	return c;
}

vec3 aces(vec3 x){ return clamp((x*(2.51*x + 0.03))/(x*(2.43*x + 0.59) + 0.14), 0.0, 1.0); }

float star(vec2 d, float s){
	d /= s;
	float r = length(d);
	float core = exp(-r*r*30.0);
	float ax = abs(d.x), ay = abs(d.y);
	float rays = exp(-ay*55.0)*exp(-ax*2.2) + exp(-ax*55.0)*exp(-ay*2.2);
	vec2 q = vec2(d.x + d.y, d.x - d.y)*0.7071;
	float diag = (exp(-abs(q.y)*70.0)*exp(-abs(q.x)*6.0) + exp(-abs(q.x)*70.0)*exp(-abs(q.y)*6.0))*0.45;
	float halo = exp(-r*r*3.0)*0.18;
	return core*1.6 + rays + diag + halo;
}

vec3 chrome(sampler2D t, vec2 p, vec2 tilt){
	float hx = Hgt(t, p + vec2(1.0, 0.0)) - Hgt(t, p - vec2(1.0, 0.0));
	float hy = Hgt(t, p + vec2(0.0, 1.0)) - Hgt(t, p - vec2(0.0, 1.0));
	vec3 n = normalize(vec3(-hx*0.5, hy*0.5, 1.0));
	n.xy += tilt;
	n = normalize(n);
	vec3 r = vec3(2.0*n.z*n.x, 2.0*n.z*n.y, 2.0*n.z*n.z - 1.0);
	vec3 ch = env(r);
	float graz = 1.0 - n.z;
	ch = mix(ch, ch*(0.45 + 1.1*hue(graz*2.2 + uTurn + p.x*0.0004)), smoothstep(0.25, 0.85, graz)*0.75);
	return aces(ch*1.1);
}

`;
