#!/usr/bin/env python3
"""Wind Tunnel: the name in round dots on a 5x7 grid is the model in a wind tunnel; smoke lines part around every dot,
curl into vortices behind the letters, and one red dye line streams off the full stop.

    node bin/nameplate.mjs build --name "Ada Lovelace" --role "…" --designs wind-tunnel

One SVG per theme. The flow is real: a lattice-Boltzmann simulation (lbm.c, compiled with the system C compiler)
in which every dot of the name is a solid disc in the exact place the SVG draws it (geometry.py). Smoke, dye and
seeding particles are traced through the recorded flow into a seamless loop of one or more vortex-shedding periods
(smoke.py; 8 s for the original), and every frame is its own small WebP <image>, switched by one CSS step-end
animation, so the loop keeps time in Safari too (encode.py).
The dots are vector circles on top. The role (and the "before" line) sit under the tunnel in Inter, from the
name's left edge, as in the original README. Needs numpy, scipy, Pillow, fontTools, uharfbuzz and a C compiler.
"""
import base64
import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import encode  # noqa: E402
import geometry  # noqa: E402
import links  # noqa: E402
import nameplate as NP  # noqa: E402
import sim  # noqa: E402
import smoke  # noqa: E402
from nptext import rich_lines, rich_path  # noqa: E402

CFG = NP.config()
SCENE = geometry.SCENE
HERO = SCENE['hero']
W = HERO['w']
OY, H = HERO['view']        # the hero shows y in [OY, OY + H] of the tunnel; the SVG starts at y = OY
SCALE = 1.3                 # smoke frames, px per hero px
BUDGET = 2_150_000          # bytes of WebP per theme (base64 in the SVG: about 2.9 MB)
LEFT = HERO['left']         # the name's left edge; the text starts there too
PHONE = 520                 # at or below this image width: the phone layout
PHONE_K = 846 / 308         # viewBox units per px in the ~308 px phone column
ZOOM = 1.5                  # phone: the scene zooms in about the name's left edge (less when a long name needs it)
PHONE_GIVE = 0.1            # phone: the zoom may give way this much so the phone text ends with the desktop text
P_SEP = 56                  # phone: from the scene's faded bottom edge to the text's first baseline

THEMES = {
	'dark': dict(bg='#0d1117', dot='#ffffff', fg='#f0f6fc', muted='#9198a1', red='#ff3b30'),
	'light': dict(bg='#ffffff', dot='#0d1117', fg='#1f2328', muted='#59636e', red='#e0141e'),
}
INTER = NP.font('Inter', 'Inter[opsz,wght].ttf')
FONTS = {False: INTER, True: INTER}
VARS = {False: {'opsz': 20, 'wght': 400}, True: {'opsz': 20, 'wght': 600}}


def fmt(v):
	s = f'{v:.2f}'.rstrip('0').rstrip('.')
	return '0' if s in ('-0', '') else s


def digest(*parts):
	h = hashlib.sha256()
	for p in parts:
		if isinstance(p, str) and os.path.isfile(os.path.join(HERE, p)):
			with open(os.path.join(HERE, p), 'rb') as fh:
				h.update(fh.read())
		else:
			h.update(json.dumps(p, sort_keys=True, default=str).encode())
	return h.hexdigest()[:12]


def fresh(cache, prefix, key):
	"""work dir cache/<prefix>-<key>, and whether it is already complete. Older keys are removed."""
	d = os.path.join(cache, f'{prefix}-{key}')
	for old in os.listdir(cache):
		if old.startswith(prefix + '-') and old != os.path.basename(d):
			shutil.rmtree(os.path.join(cache, old), ignore_errors=True)
	done = os.path.exists(os.path.join(d, 'ok'))
	if not done:
		shutil.rmtree(d, ignore_errors=True)
		os.makedirs(d)
	return d, done


# ---------------------------------------------------------------- the smoke
def frames(L):
	"""Simulate the flow past this name, trace the smoke and encode it: {theme: (frames, still)}."""
	cache = NP.cache_dir()
	dots = [L['dots'], L['stop'], L['pitch']]
	k_flow = digest('lbm.c', 'sim.py', 'geometry.py', SCENE['sim'], SCENE['obstacle'], dots)
	k_enc = digest(k_flow, 'smoke.py', 'encode.py', SCENE['smoke'], SCENE['hero'], SCALE, BUDGET)
	enc, ok = fresh(cache, 'enc', k_enc)
	if not ok:
		flow, ok = fresh(cache, 'flow', k_flow)
		if not ok:
			sim.run(flow, L)
			open(os.path.join(flow, 'ok'), 'w').close()
		with open(os.path.join(flow, 'field.json')) as fh:
			meta = json.load(fh)
		loop = smoke.find_loop(flow, meta)
		smoke.render(flow, meta, loop, L, geometry.mask(L, meta['cell']), SCALE)
		for theme in THEMES:
			fr, still, _ = encode.theme(flow, theme, BUDGET)
			os.makedirs(os.path.join(enc, theme))
			for i, b in enumerate(fr):
				with open(os.path.join(enc, theme, f'f{i:04d}.webp'), 'wb') as fh:
					fh.write(b)
			with open(os.path.join(enc, theme, 'still.webp'), 'wb') as fh:
				fh.write(still)
		open(os.path.join(enc, 'ok'), 'w').close()
	# the recorded flow (over 1 GB) is not kept: other smoke settings simulate it again
	for d in os.listdir(cache):
		if d.startswith('flow-'):
			shutil.rmtree(os.path.join(cache, d), ignore_errors=True)
	out = {}
	for theme in THEMES:
		d = os.path.join(enc, theme)
		fr = []
		for f in sorted(f for f in os.listdir(d) if f.startswith('f')):
			with open(os.path.join(d, f), 'rb') as fh:
				fr.append(fh.read())
		with open(os.path.join(d, 'still.webp'), 'rb') as fh:
			out[theme] = (fr, fh.read())
	return out


# ---------------------------------------------------------------- the text
def text_lines(size, width):
	"""Role and before as wrapped lines: [(runs, muted)]."""
	out = []
	for field, muted in (('role', False), ('before', True)):
		if CFG[field]:
			out += [(runs, muted) for runs, _ in rich_lines(NP.spans(CFG[field]), FONTS, size, width, VARS)]
	return out


def balanced(text, size, width):
	"""Wrapped lines at the narrowest measure that needs no more of them (no lonely last word)."""
	wrap = lambda w: rich_lines(NP.spans(text), FONTS, size, w, VARS)
	rows = wrap(width)
	if len(rows) > 1:
		lo, hi = width * 0.4, width
		for _ in range(12):
			mid = (lo + hi) / 2
			lo, hi = (lo, mid) if len(wrap(mid)) <= len(rows) else (mid, hi)
		rows = wrap(hi)
	return [runs for runs, _ in rows]


def text_svg(lines, size, lead, x, y, t):
	"""Lines at baselines y, y + lead, ...; the role in the foreground colour, the 'before' line muted."""
	out = []
	for i, (runs, muted) in enumerate(lines):
		svg, _ = rich_path(runs, FONTS, size, VARS)
		out.append(f'<g transform="translate({fmt(x)} {fmt(y + i * lead)})" fill="{t["muted"] if muted else t["fg"]}">{svg}</g>')
	return ''.join(out)


def layout(L):
	"""Desktop and phone text, the zoom and crop of the phone scene, and the banner's height (viewBox units).
	The banner ends just under the desktop text; the phone layout fits in that same height."""
	width = W - 2 * LEFT
	desk = text_lines(20, width)
	d_base = H + 16 + 30                         # the original README: GitHub's paragraph gap, then a 90 px line block
	d_end = d_base + 30 * (len(desk) - 1) + 10 if desk else H
	# phone: the scene zooms in about the name's left edge (less when a long name would not fit)
	zoom = min(ZOOM, (W - 26 - LEFT) / (L['right'] - LEFT))
	top, bottom = L['top'] - OY, L['bottom'] - OY
	centred = H / 2 - zoom * (top + bottom) / 2  # the name in the middle of the scene, as in the original
	field = 'role' if CFG['role'] else 'before' if CFG['before'] else None
	if not field:
		return dict(desk=desk, d_base=d_base, phone=[], zoom=zoom, tx=LEFT - zoom * LEFT, ty=centred,
					cut=H, total=int(round(d_end)))
	# with text under it, the name moves up to the top of the scene, which ends (and fades out) a little below it;
	# the role (or else the 'before' line) follows at 15.5 px in the phone column. When that runs past the desktop
	# text, the phone text gets smaller and the zoom gives way a little (at most PHONE_GIVE) so both end together.
	for p_size in (15.5, 14.5, 13.5):
		s = p_size * PHONE_K
		p_lines = [(runs, field == 'before') for runs in balanced(CFG[field], s, width)]
		text_h = P_SEP + 1.39 * s * (len(p_lines) - 1) + 14
		fit = (d_end - 28 - 26 - text_h) / (bottom - top)  # the zoom at which the phone ends with the desktop
		if fit >= zoom * (1 - PHONE_GIVE / 2):
			break
	zoom = max(zoom * (1 - PHONE_GIVE), min(zoom, fit))
	centred = H / 2 - zoom * (top + bottom) / 2
	ty = 28 - zoom * top
	cut = ty + zoom * bottom + 26
	p_end = cut + text_h
	total = int(round(max(d_end, p_end)))
	# any room left over goes above the name, so the phone banner ends with its text (the name at most centred)
	shift = max(0.0, min(total - p_end, centred - ty))
	return dict(desk=desk, d_base=d_base, phone=p_lines, p_size=p_size, p_base=cut + P_SEP + shift, zoom=zoom,
				tx=LEFT - zoom * LEFT, ty=ty + shift, cut=cut + shift, total=total)


# ---------------------------------------------------------------- the banner
def b64(data):
	return base64.b64encode(data).decode('ascii')


def banner(theme, L, lay, flip):
	t = THEMES[theme]
	fr, still = flip
	n = len(fr)
	loop = n / SCENE['smoke']['fps']
	dt = loop / n
	geo = f'width="{W}" height="{H}" preserveAspectRatio="none"'
	imgs = ''.join(f'<image class="f" style="animation-delay:{(k * dt - loop if k else 0):.4f}s" {geo} '
				   f'href="data:image/webp;base64,{b64(b)}"/>' for k, b in enumerate(fr))
	imgs += f'<image class="st" {geo} href="data:image/webp;base64,{b64(still)}"/>'

	# the dots light up once in a left-to-right wave; the red stop lands last
	p, r = L['pitch'], L['r']
	cols = max(1, round((L['right'] - L['x0']) / p))
	dc = min(0.026, 1.12 / cols)
	dots, last = [], 0.0
	for x, y, line in L['dots']:
		c = round((x - L['x0']) / p)
		rr = round((y - L['y0']) / p) - 9 * line
		delay = 0.15 + c * dc + rr * 0.012 + line * 0.12
		last = max(last, delay)
		dots.append(f'<circle style="animation-delay:{delay:.3f}s" cx="{fmt(x)}" cy="{fmt(y - OY)}" r="{fmt(r)}"/>')
	sx, sy = L['stop']
	dots.append(f'<circle class="stop" style="animation-delay:{max(1.55, last + 0.12):.2f}s" cx="{fmt(sx)}" '
				f'cy="{fmt(sy - OY)}" r="{fmt(r)}"/>')

	total, cut, edge = lay['total'], lay['cut'], 46
	css = (
		f'.f{{opacity:0;animation:v {loop:g}s step-end infinite}}'
		f'@keyframes v{{0%{{opacity:1}}{dt * 1.25 / loop * 100:.4f}%{{opacity:0}}}}'
		'.sc{transform-origin:0 0}'
		f'circle{{fill:{t["dot"]};transform-box:fill-box;transform-origin:center;'
		'animation:on .7s cubic-bezier(.2,.75,.25,1) both}'
		'@keyframes on{from{opacity:0;transform:scale(.25)}to{opacity:1;transform:scale(1)}}'
		f'.stop{{fill:{t["red"]};animation-duration:.9s}}'
		'.st,.ed,.ph{visibility:hidden}'
		f'@media (max-width:{PHONE}px){{.sc{{transform:translate({fmt(lay["tx"])}px,{fmt(lay["ty"])}px) scale({fmt(lay["zoom"])})}}'
		'.ed,.ph{visibility:visible}.dt{visibility:hidden}}'
		'@media (prefers-reduced-motion:reduce){circle{animation:none}.f{animation:none;visibility:hidden}.st{visibility:visible}}'
	)
	defs = ('<defs>'
			f'<linearGradient id="gt" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["bg"]}"/><stop offset="1" stop-color="{t["bg"]}" stop-opacity="0"/></linearGradient>'
			f'<linearGradient id="gb" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="{t["bg"]}"/><stop offset="1" stop-color="{t["bg"]}" stop-opacity="0"/></linearGradient>'
			f'<linearGradient id="gr" x1="1" y1="0" x2="0" y2="0"><stop offset="0" stop-color="{t["bg"]}"/><stop offset="1" stop-color="{t["bg"]}" stop-opacity="0"/></linearGradient>'
			'</defs>')
	# phone only: soft edges where the zoom crops the smoke, and the page colour under the scene's new bottom
	# (the dots are drawn after these, so they are never faded)
	ed = (f'<g class="ed"><rect width="{W}" height="{edge}" fill="url(#gt)"/>'
		  f'<rect y="{fmt(cut - edge)}" width="{W}" height="{edge}" fill="url(#gb)"/>'
		  f'<rect x="{W - 70}" width="70" height="{fmt(cut)}" fill="url(#gr)"/>'
		  f'<rect y="{fmt(cut)}" width="{W}" height="{fmt(total - cut + 1)}" fill="{t["bg"]}"/></g>')
	text = ''
	if lay['desk']:
		text += f'<g class="dt">{text_svg(lay["desk"], 20, 30, LEFT, lay["d_base"], t)}</g>'
	if lay['phone']:
		s = lay['p_size'] * PHONE_K
		text += f'<g class="ph">{text_svg(lay["phone"], s, 1.39 * s, LEFT, lay["p_base"], t)}</g>'
	label = NP.esc('. '.join(x for x in (CFG['name'], NP.plain(CFG['role']), NP.plain(CFG['before'])) if x))
	return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{total}" viewBox="0 0 {W} {total}" '
			f'role="img" aria-label="{label}"><title>{label}</title><style>{css}</style>{defs}'
			f'<g class="sc">{imgs}</g>{ed}<g class="sc">{"".join(dots)}</g>{text}</svg>\n')


def main():
	L = geometry.layout(CFG['name'])
	lay = layout(L)
	flips = frames(L)
	for theme in THEMES:
		svg = banner(theme, L, lay, flips[theme])
		NP.write(theme, svg)
		print(f'wind-tunnel: {theme}: {len(L["dots"])} dots at {L["pitch"]:.2f} px pitch, {lay["total"]} px tall, '
			  f'{len(svg) / 1024:.0f} KB', flush=True)
	links.main()  # the link buttons: links.py


if __name__ == '__main__':
	main()
