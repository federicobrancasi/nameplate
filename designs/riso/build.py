#!/usr/bin/env python3
"""Riso Zine: the name pulled off a three-drum risograph.

    node bin/nameplate.mjs build --name "Ada Lovelace" --role "…" --designs riso

Everything is drawn as SVG "plates", one per spot ink (fluorescent pink, blue, yellow), the way a
risograph prints one drum at a time. The plates overprint with a blend mode (multiply on light paper,
screen on dark stock), drift slightly in and out of registration with CSS keyframes, and sit between a
paper texture and an "ink didn't take" speckle texture, both small seamless raster tiles generated here.

The banner is one gig-poster sheet: the name printed twice (two inks) over a turning halftone sun, a
pink halftone corner and a blue scalloped star; the role and the "before" line are printed under it in
blue. On a phone the role is set larger, in balanced lines, and the "before" line is left out.
Each link gets its own little sticker button, printed the same way (links/<i>-<theme>.svg).
Needs numpy, scipy, Pillow, fontTools and uharfbuzz.
"""
import base64
import io
import math

import numpy as np
import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter

import nameplate as NP
import nptext

CFG = NP.config()

# Riso ink colours (Riso's own swatches, via the riso-colors library).
PINK, BLUE, YELLOW = '#FF48B0', '#0078BF', '#FFE800'

THEMES = {
	'light': dict(paper=(244, 239, 229), flap=(252, 250, 246), blend='multiply', shadow_a=0.10, pink=PINK, blue=BLUE, yellow=YELLOW),
	'dark': dict(paper=(35, 32, 42), flap=(58, 54, 66), blend='screen', shadow_a=0.55, pink=PINK, blue='#62A8E5', yellow=YELLOW),
}


def f1(v):
	s = f'{v:.1f}'
	s = s.rstrip('0').rstrip('.') if '.' in s else s
	return '0' if s in ('-0', '') else s


def hexrgb(c):
	return '#%02X%02X%02X' % c


# ---------------------------------------------------------------- type

BRICOLAGE = NP.font('BricolageGrotesque', 'BricolageGrotesque.ttf')
SPACE_MONO = NP.font('SpaceMono', 'SpaceMono-Regular.ttf')


class Font:
	def __init__(self, file, loc=None):
		tt = TTFont(file)
		if loc:
			tt = instancer.instantiateVariableFont(tt, loc)
		buf = io.BytesIO()
		tt.save(buf)
		data = buf.getvalue()
		self.file = file
		self.tt = TTFont(io.BytesIO(data))
		self.gs = self.tt.getGlyphSet()
		self.order = self.tt.getGlyphOrder()
		self.upem = self.tt['head'].unitsPerEm
		self.hb = hb.Font(hb.Face(data))

	def shape(self, text):
		buf = hb.Buffer()
		buf.add_str(text)
		buf.guess_segment_properties()
		hb.shape(self.hb, buf, {'kern': True, 'liga': True})
		return buf.glyph_infos, buf.glyph_positions

	def width(self, text, size, tracking=0):
		infos, pos = self.shape(text)
		return sum(p.x_advance for p in pos) * size / self.upem + tracking * (len(infos) - 1)

	def path(self, text, size, x, y, tracking=0, anchor='start'):
		infos, pos = self.shape(text)
		s = size / self.upem
		w = self.width(text, size, tracking)
		x -= {'start': 0, 'middle': w / 2, 'end': w}[anchor]
		out = []
		for info, p in zip(infos, pos):
			pen = SVGPathPen(self.gs, ntos=f1)
			self.gs[self.order[info.codepoint]].draw(TransformPen(pen, (s, 0, 0, -s, x + p.x_offset * s, y - p.y_offset * s)))
			out.append(pen.getCommands())
			x += p.x_advance * s + tracking
		return ''.join(out)

	def ink_box(self, text, size):
		"""(top, bottom) of the ink of `text` at `size`, relative to the baseline (y down)."""
		from fontTools.pens.boundsPen import BoundsPen
		infos, _ = self.shape(text)
		top, bot = 0.0, 0.0
		for info in infos:
			pen = BoundsPen(self.gs)
			self.gs[self.order[info.codepoint]].draw(pen)
			if pen.bounds:
				top = max(top, pen.bounds[3])
				bot = min(bot, pen.bounds[1])
		return -top * size / self.upem, -bot * size / self.upem


DISPLAY = Font(BRICOLAGE, dict(opsz=96, wght=800, wdth=75))
TEXT = Font(BRICOLAGE, dict(opsz=28, wght=600, wdth=100))
MONO = Font(SPACE_MONO)


def drawable(text, *fonts):
	"""Characters a font can't draw are folded to ASCII rather than shown as boxes."""
	return ''.join(NP.fold(c) if any(nptext.missing(f.file, c) for f in fonts) else c for c in text)


NAME = drawable(CFG['name'], DISPLAY)
ROLE = drawable(NP.plain(CFG['role']), TEXT)
BEFORE = drawable(NP.plain(CFG['before']), MONO)


# ---------------------------------------------------------------- textures

def pnoise(n, sigma, rng):
	"""Seamless gaussian-filtered noise, zero mean, unit std."""
	w = rng.standard_normal((n, n))
	f = np.fft.fftfreq(n)
	k2 = f[:, None] ** 2 + f[None, :] ** 2
	out = np.real(np.fft.ifft2(np.fft.fft2(w) * np.exp(-2 * np.pi ** 2 * sigma ** 2 * k2)))
	return (out - out.mean()) / out.std()


def fibers(n, count, rng):
	img = Image.new('F', (n, n), 0)
	d = ImageDraw.Draw(img)
	for _ in range(count):
		x, y = rng.uniform(0, n, 2)
		a = rng.uniform(0, math.pi)
		L = rng.uniform(6, 26)
		bend = rng.uniform(-0.4, 0.4)
		val = rng.choice([-1.0, 1.0]) * rng.uniform(0.4, 1.0)
		pts = []
		for k in range(6):
			t = k / 5
			aa = a + bend * (t - 0.5)
			pts.append((x + math.cos(aa) * L * (t - 0.5), y + math.sin(aa) * L * (t - 0.5)))
		for ox in (-n, 0, n):
			for oy in (-n, 0, n):
				d.line([(px + ox, py + oy) for px, py in pts], fill=val, width=1)
	arr = gaussian_filter(np.array(img), 0.5, mode='wrap')
	return arr / (np.abs(arr).max() + 1e-9)


def png_uri(img, fmt='PNG', **kw):
	buf = io.BytesIO()
	img.save(buf, fmt, optimize=True, **kw)
	mime = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp'}[fmt]
	return f'data:{mime};base64,' + base64.b64encode(buf.getvalue()).decode()


TILE = 320  # px; shown at 160 viewBox units, so it stays sharp on 2x screens
LINK_TILE = 240  # px; the buttons show the tile at 52/72 of that (~116 px), so this is still sharp on 2x screens


def fit_tile(img, px):
	"""A seamless tile resampled to px x px. It wraps at the edges while resampling, so it stays seamless."""
	n = img.width
	if px == n:
		return img
	unit = n // math.gcd(n, px)
	pad = unit * math.ceil(16 / unit)
	arr = np.asarray(img)
	big = Image.fromarray(np.pad(arr, ((pad, pad), (pad, pad)) + ((0, 0),) * (arr.ndim - 2), mode='wrap'))
	cut = pad * px // n
	return big.resize((px + 2 * cut, px + 2 * cut), Image.LANCZOS).crop((cut, cut, cut + px, cut + px))


def paper_tile(theme, px=TILE):
	rng = np.random.default_rng(7)
	n = TILE
	base = np.array(THEMES[theme]['paper'], float)
	lum = 0.9 * pnoise(n, 28, rng) + 0.7 * pnoise(n, 1.0, rng) + 2.2 * fibers(n, 220, rng)
	amp = 2.6 if theme == 'light' else 2.4
	rgb = np.clip(base[None, None, :] + amp * lum[..., None], 0, 255).astype(np.uint8)
	return png_uri(fit_tile(Image.fromarray(rgb), px), 'JPEG', quality=88)


def speckle_tile(theme, px=TILE):
	"""Paper-coloured pinholes, grain and mottling laid over the inks: where the ink didn't take."""
	rng = np.random.default_rng(11)
	n = TILE
	hf = pnoise(n, 0.55, rng)
	mf = pnoise(n, 1.6, rng)
	lf = pnoise(n, 26, rng)
	g = pnoise(n, 0.5, rng)
	pin = np.clip((hf - 2.3) * 1.4, 0, 1)
	starved = np.clip((mf - 2.6) * 0.8, 0, 0.55)
	mottle = np.clip(0.06 + 0.05 * lf, 0, 0.16)
	grain = np.clip(0.13 * g, 0, 0.3)
	a = np.maximum.reduce([pin, starved, mottle + grain])
	paper = THEMES[theme]['paper']
	rgba = np.zeros((n, n, 4), np.uint8)
	rgba[..., :3] = paper
	rgba[..., 3] = np.clip(a * 255, 0, 255).astype(np.uint8)
	return png_uri(fit_tile(Image.fromarray(rgba), px), 'WEBP', quality=70, alpha_quality=60, method=6)


_tex_cache = {}


def textures(theme, px=TILE):
	if (theme, px) not in _tex_cache:
		_tex_cache[theme, px] = (paper_tile(theme, px), speckle_tile(theme, px))
	return _tex_cache[theme, px]


# ---------------------------------------------------------------- halftone

def halftone(cx, cy, R, pitch, angle, tone, levels=14, cls=None):
	"""AM halftone dots over a disc of radius R centred on (cx, cy).
	tone(u, v) gets the offset from the centre divided by R and returns ink coverage 0..1.
	Dots are tiny round-capped strokes grouped by quantised size, which keeps files small."""
	ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
	n = int(R / pitch) + 2
	rmax = pitch * 0.72
	groups = {}
	for i in range(-n, n + 1):
		for j in range(-n, n + 1):
			u, v = i * pitch, j * pitch
			dx, dy = u * ca - v * sa, u * sa + v * ca
			if math.hypot(dx, dy) > R + pitch * 0.5:
				continue
			t = max(0.0, min(1.0, tone(dx / R, dy / R)))
			r = min(pitch * math.sqrt(t / math.pi) * 1.08, rmax)
			q = round(r / rmax * levels)
			if q >= 1:
				groups.setdefault(q, []).append(f'M{f1(cx + dx)} {f1(cy + dy)}h.1')
	c = (lambda q: f' class="{cls}{q}"') if cls else (lambda q: '')
	return ''.join(f'<path{c(q)} fill="none" stroke-linecap="round" stroke-width="{f1(2 * q / levels * rmax)}" d="{"".join(v)}"/>'
		for q, v in sorted(groups.items()))


def ripple_css(cls, pitch, levels=14, period=6.0, lo=0.86, hi=1.14):
	"""Every dot size of a halftone breathes, the bigger sizes first, so a soft wave of ink runs outwards through the screen."""
	rmax = pitch * 0.72
	out = []
	for q in range(1, levels + 1):
		w = 2 * q / levels * rmax
		out.append(f'.{cls}{q}{{animation:{cls}{q} {period}s ease-in-out {f1(-q / levels * period)}s infinite}}'
				   f'@keyframes {cls}{q}{{0%,100%{{stroke-width:{w * lo:.2f}px}}50%{{stroke-width:{w * hi:.2f}px}}}}')
	return '\n'.join(out)


# ---------------------------------------------------------------- svg pieces

ANIM = """
.reg{transform-box:view-box;transform-origin:50% 50%}
.pl-y{transform:translate(-1px,1px);animation:regY 10s ease-in-out infinite}
.pl-p{transform:translate(2.5px,1.5px);animation:regP 10s ease-in-out infinite}
.pl-b{animation:regB 10s ease-in-out infinite}
@keyframes regY{0%,100%{transform:translate(-1px,1px)}25%{transform:translate(-2.5px,3px)}50%{transform:translate(0,.5px)}75%{transform:translate(2px,-1.5px)}}
@keyframes regP{0%,100%{transform:translate(2.5px,1.5px)}25%{transform:translate(5.5px,-2px) rotate(.14deg)}50%{transform:translate(1px,.5px)}75%{transform:translate(-2px,3px) rotate(-.1deg)}}
@keyframes regB{0%,100%{transform:translate(0,0)}25%{transform:translate(-2px,1.5px)}50%{transform:translate(0,0)}75%{transform:translate(1.5px,2px)}}
.spin{animation:spin 80s linear infinite}
.spin-r{animation:spin 50s linear infinite reverse}
.spin-s{animation:spin 140s linear infinite reverse}
@keyframes spin{to{transform:rotate(360deg)}}
"""


def reg_mark(x, y, s=11, sw=1.4):
	return (f'<circle cx="{f1(x)}" cy="{f1(y)}" r="{f1(s * 0.55)}" stroke-width="{sw}"/>'
			f'<path d="M{f1(x - s)} {f1(y)}H{f1(x + s)}M{f1(x)} {f1(y - s)}V{f1(y + s)}" stroke-width="{sw}"/>')


def flower(cx, cy, R, r, k):
	"""A k-lobed scalloped disc."""
	pts = []
	for i in range(k * 24):
		a = 2 * math.pi * i / (k * 24)
		rad = R - r + r * math.cos(k * a)
		pts.append(f'{f1(cx + rad * math.cos(a))} {f1(cy + rad * math.sin(a))}')
	return 'M' + 'L'.join(pts) + 'Z'


class Print:
	"""One printed piece: a sheet of paper, three ink plates, then the ink-didn't-take speckle."""

	def __init__(self, theme, uid, W, H, paper_d, label, animate=False, extra_css='', shadow=(3, 4)):
		self.T = THEMES[theme]
		self.theme, self.uid, self.W, self.H = theme, uid, W, H
		self.paper_d, self.label, self.animate = paper_d, label, animate
		self.extra_css, self.shadow = extra_css, shadow
		self.plates = {'yellow': [], 'pink': [], 'blue': []}

	def ink(self, k, svg):
		self.plates[k].append(svg)

	def name_inks(self):
		"""The two inks that print display type: pink + blue on light paper, pink + yellow on dark stock."""
		return ('pink', 'blue') if self.theme == 'light' else ('pink', 'yellow')

	def svg(self):
		T, uid = self.T, self.uid
		paper, speck = textures(self.theme)
		dy, blur = self.shadow
		label = NP.esc(self.label)
		out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {self.W} {self.H}" role="img" aria-label="{label}">',
			f'<title>{label}</title>',
			'<style>', f'.plate{{mix-blend-mode:{T["blend"]}}}', ANIM if self.animate else '', self.extra_css,
			'@media (prefers-reduced-motion: reduce){*{animation:none!important}}', '</style>',
			'<defs>',
			f'<pattern id="pp{uid}" patternUnits="userSpaceOnUse" width="160" height="160"><image href="{paper}" width="160" height="160"/></pattern>',
			f'<pattern id="sp{uid}" patternUnits="userSpaceOnUse" width="160" height="160" patternTransform="rotate(9)"><image href="{speck}" width="160" height="160"/></pattern>',
			f'<clipPath id="c{uid}"><path d="{self.paper_d}"/></clipPath>',
			f'<filter id="s{uid}" x="-10%" y="-10%" width="120%" height="130%"><feDropShadow dx="0" dy="{dy}" stdDeviation="{blur}" flood-color="#000" flood-opacity="{T["shadow_a"]}"/></filter>',
			'</defs>',
			'<g>',
			f'<path d="{self.paper_d}" fill="{hexrgb(T["paper"])}" filter="url(#s{uid})"/>',
			f'<g clip-path="url(#c{uid})" style="isolation:isolate">',
			f'<path d="{self.paper_d}" fill="url(#pp{uid})"/>']
		for k, cls in (('yellow', 'pl-y'), ('pink', 'pl-p'), ('blue', 'pl-b')):
			if not self.plates[k]:
				continue
			anim = f' reg {cls}' if self.animate else ''
			out.append(f'<g><g class="plate{anim}" fill="{T[k]}" stroke="{T[k]}" stroke-width="0">' + ''.join(self.plates[k]) + '</g></g>')
		out += [f'<path d="{self.paper_d}" fill="url(#sp{uid})"/>', '</g>', '</g></svg>']
		return '\n'.join(out)


# ---------------------------------------------------------------- layout

W = 860
NAME_X, NAME_MAX_W = 40, 780     # the name runs from x = 40 and may not pass x = 820
NAME_SIZE = 208                  # a two-line name ("Federico / Brancasi") at most this size
NAME_SIZE_ONE = 300              # a one-word name may stand taller
NAME_LEAD = 162 / 208            # baseline to baseline, in sizes
NAME_TRACK = 1.5
CAP_TOP = 196 - 0.66 * 208       # where the capitals of the first line start (y of the cap height)
TEXT_X, TEXT_W = 42, 772
ROLE_SIZE, ROLE_MIN, ROLE_LEAD = 30, 25, 36
BEFORE_SIZE, BEFORE_LEAD = 17, 24
PHONE_SIZES = (40, 36, 32)       # the role on a phone (below 520 px), in balanced lines
DOTS_W = 90                      # room kept at the right of the last line for the three ink dots


def fit(font, text, size, maxw):
	return min(size, size * maxw / font.width(text, size))


def wrap(font, text, size, maxw):
	lines, cur = [], ''
	for word in text.split():
		trial = (cur + ' ' + word).strip()
		if cur and font.width(trial, size) > maxw:
			lines.append(cur)
			cur = word
		else:
			cur = trial
	return lines + ([cur] if cur else [])


def balanced(font, text, size, maxw):
	"""Wrap into as few lines as fit, with the most even widths (a phone caption reads better balanced)."""
	n = len(wrap(font, text, size, maxw))
	lo, hi, best = 0.0, maxw, wrap(font, text, size, maxw)
	for _ in range(18):
		mid = (lo + hi) / 2
		ls = wrap(font, text, size, mid)
		if len(ls) <= n and max(font.width(l, size) for l in ls) <= maxw:
			best, hi = ls, mid
		else:
			lo = mid
	return best


def layout():
	"""Positions of the name, the desktop text and the phone text; the poster's height follows them."""
	lines = NP.split_two(NAME)
	cap = NAME_SIZE if len(lines) > 1 else NAME_SIZE_ONE
	size = min(cap, min(fit(DISPLAY, l, cap, NAME_MAX_W) for l in lines))
	# keep the capitals' top edge where the original has it; accents may reach above it, but stay on the sheet
	b = CAP_TOP + 0.66 * size
	b = max(b, 30 - DISPLAY.ink_box(lines[0], size)[0])
	name = []
	for i, l in enumerate(lines):
		name.append((l, b))
		if i < len(lines) - 1:
			b += NAME_LEAD * size
	desc = DISPLAY.ink_box(lines[-1], size)[1]
	y0 = b + max(48, desc + 36)  # first line under the name

	# desktop: the role on one line if it fits at a readable size, else wrapped; then "before" in mono
	desk = []
	y = y0
	if ROLE:
		s = fit(TEXT, ROLE, ROLE_SIZE, TEXT_W)
		if s >= ROLE_MIN:
			desk.append(('role', ROLE, s, y))
		else:
			for i, l in enumerate(wrap(TEXT, ROLE, ROLE_MIN + 2, TEXT_W)):
				desk.append(('role', l, ROLE_MIN + 2, y + i * ROLE_LEAD))
		y = desk[-1][3] + 34
	if BEFORE:
		for i, l in enumerate(wrap(MONO, BEFORE, BEFORE_SIZE, TEXT_W - DOTS_W)):
			desk.append(('before', l, BEFORE_SIZE, y + i * BEFORE_LEAD))
	desk_bottom = (desk[-1][3] + 28) if desk else (b + max(34, desc + 24))

	# phone: the role alone, in balanced lines, as large as fits without making the poster taller
	phone = []
	text = ROLE or BEFORE
	if text:
		font = TEXT if ROLE else MONO
		for ps in PHONE_SIZES:
			ls = balanced(font, text, ps, TEXT_W)
			lead = ps * 1.15
			phone = [(l, ps, y0 + i * lead) for i, l in enumerate(ls)]
			if phone[-1][2] + 20 <= desk_bottom + 4:
				break
	phone_bottom = (phone[-1][2] + 20) if phone else desk_bottom
	H = int(math.ceil(max(desk_bottom, phone_bottom) + 6))
	return dict(lines=name, size=size, desk=desk, phone=phone, phone_font=TEXT if ROLE else MONO, H=H)


# ---------------------------------------------------------------- hero

def hero(theme, L):
	H = L['H']
	sx, sy, sw, sh = 10, 8, W - 20, H - 14
	extra = ripple_css('sd', 7.2) + """
.phone{visibility:hidden}
@media (max-width:520px){.desk{visibility:hidden}.phone{visibility:visible}}
"""
	label = ' '.join(t if t[-1] in '.!?' else t + '.' for t in (NAME, ROLE, BEFORE) if t)
	P = Print(theme, 'h' + theme[0], W, H, f'M{sx} {sy}h{sw}v{sh}h-{sw}z', label, animate=True, extra_css=extra)
	T = P.T

	name = ''.join(DISPLAY.path(l, L['size'], NAME_X, b, tracking=NAME_TRACK) for l, b in L['lines'])
	desk = ''.join((TEXT.path(t, s, TEXT_X, y) if kind == 'role' else MONO.path(t, s, TEXT_X + 1, y))
		for kind, t, s, y in L['desk'])
	ph = ''.join(L['phone_font'].path(t, s, TEXT_X, y) for t, s, y in L['phone'])

	# The sun sits behind the name and ends above the text (yellow under blue ink would wash the text out on
	# the dark stock); with a smaller name the text starts higher, so the sun shrinks a little and rises.
	tops = [y - 0.72 * s for _, _, s, y in L['desk'][:1]] + [y - 0.72 * s for _, s, y in L['phone'][:1]]
	if tops:
		sun_r = max(130, min(166, (min(tops) - 18) / 2))
		sun_y = min(214, min(tops) - sun_r)
	else:
		sun_r, sun_y = 166, min(214, H / 2)
	sun = halftone(0, 0, sun_r, 7.2, 15, lambda u, v: 1.0 - 0.96 * math.hypot(u, v) ** 1.5, cls='sd')
	moon = halftone(0, 0, 150, 6.4, 75, lambda u, v: 1.55 - 1.25 * ((u + v) / 1.414 + 1) / 2 * 1.35)
	star = flower(0, 0, 66, 6, 9)
	reg = reg_mark(sx + 22, sy + 22)

	P.ink('yellow', f'<g transform="translate(690 {f1(sun_y)})"><g class="spin" stroke="{T["yellow"]}">{sun}</g></g>')
	P.ink('pink', f'<g transform="translate(112 78)"><g class="spin-s" stroke="{T["pink"]}">{moon}</g></g>')
	P.ink('blue', f'<g transform="translate(784 102)"><g class="spin-r"><path d="{star}"/></g></g>')
	for kk in P.name_inks():
		P.ink(kk, f'<path d="{name}"/>')
	if desk:
		P.ink('blue', f'<path class="desk" d="{desk}"/>')
	if ph:
		P.ink('blue', f'<path class="phone" d="{ph}"/>')
	# three overprinted ink dots at the end of the last line, unless that line runs under them
	vx, vr = sx + sw - 64, 10
	last = L['desk'][-1] if L['desk'] else None
	vy = last[3] - 6 if last else H - 50
	room = not last or (TEXT_X + (TEXT if last[0] == 'role' else MONO).width(last[1], last[2]) < vx - vr - 24)
	for i, kk in enumerate(['pink', 'yellow', 'blue']):
		if room:
			P.ink(kk, f'<circle class="desk" cx="{f1(vx + i * vr * 1.25)}" cy="{f1(vy)}" r="{vr}"/>')
		P.ink(kk, f'<g fill="none" stroke="{T[kk]}">{reg}</g>')
	return P.svg()


# ---------------------------------------------------------------- link buttons

# Each link is a small printed sticker, slightly askew: an ink dot, the label in two overprinted inks
# (pink a hair out of register) and a blue arrow. Drawn 72 units tall and shown 52 px tall, as in the original.
LINK_FONT = Font(BRICOLAGE, dict(opsz=72, wght=800, wdth=88))
LINK_H, LINK_SHOW = 72, 52
LINK_SIZE, LINK_MIN, LINK_TRACK = 30, 25, 0.4
LINK_M = 9                                  # side margin; with the README's space the stickers sit ~17 px apart
LINK_MAX_W = 300 * LINK_H / LINK_SHOW       # the widest a button may be, in units (300 px shown)
LINK_TEXT_MAX = LINK_MAX_W - 2 * LINK_M - 106
LINK_DOTS = ('yellow', 'blue', 'pink', 'yellow', 'pink')
LINK_ROTS = (-1.6, 1.4, -1.0, 1.8, -1.4)


def sticker_path(x, y, w, h, r):
	"""A rounded sticker with one square (top-right) corner, as the original's chips."""
	return (f'M{f1(x + r)} {f1(y)}H{f1(x + w)}V{f1(y + h - r)}'
			f'Q{f1(x + w)} {f1(y + h)} {f1(x + w - r)} {f1(y + h)}H{f1(x + r)}Q{f1(x)} {f1(y + h)} {f1(x)} {f1(y + h - r)}'
			f'V{f1(y + r)}Q{f1(x)} {f1(y)} {f1(x + r)} {f1(y)}Z')


def arrow(x, y, s, sw):
	"""A north-east arrow whose tip is at (x, y)."""
	return (f'<path fill="none" stroke-width="{f1(sw)}" stroke-linecap="square" stroke-linejoin="miter" '
			f'd="M{f1(x - s)} {f1(y + s)}L{f1(x)} {f1(y)}M{f1(x - s * 0.72)} {f1(y)}H{f1(x)}V{f1(y + s * 0.72)}"/>')


def link_label(label):
	"""(text, size): the label at 30, smaller down to 25 if it is long, then cut with an ellipsis."""
	text = drawable(' '.join(label.split()), LINK_FONT)
	kept = ''.join(c for c in text if not nptext.missing(LINK_FONT.file, c))
	if kept != text:
		kept = kept.rstrip(' -–—:;,|·/')
	text = ' '.join(kept.split()) or '?'
	w = LINK_FONT.width(text, LINK_SIZE, LINK_TRACK)
	if w <= LINK_TEXT_MAX:
		return text, LINK_SIZE
	t0 = LINK_FONT.width(text, 0, LINK_TRACK)  # the tracking alone
	size = max(LINK_MIN, LINK_SIZE * (LINK_TEXT_MAX - t0) / (w - t0))
	if LINK_FONT.width(text, size, LINK_TRACK) <= LINK_TEXT_MAX + 0.01:
		return text, size
	base = text
	while LINK_FONT.width(base + '…', size, LINK_TRACK) > LINK_TEXT_MAX and len(base) > 1:
		base = base[:-1].rstrip()
	head = base.rsplit(' ', 1)[0].rstrip(',;:-–— ')
	return (head if ' ' in base and len(head) >= 0.6 * len(base) else base) + '…', size


def link_svg(theme, i, label):
	T = THEMES[theme]
	text, size = link_label(label)
	tw = LINK_FONT.width(text, size, LINK_TRACK)
	w = tw + 106
	Wl = math.ceil(w + 2 * LINK_M)
	x0, y0, h = (Wl - w) / 2, 10, LINK_H - 20
	cy = y0 + h / 2
	paper_d = sticker_path(x0, y0, w, h, 12)
	paper, speck = textures(theme, LINK_TILE)
	dot = LINK_DOTS[i % len(LINK_DOTS)]
	rot = LINK_ROTS[i % len(LINK_ROTS)]
	rot = math.copysign(min(abs(rot), math.degrees(math.asin(5 / (w / 2)))), rot)  # long stickers tilt less, so they stay inside
	glyphs = LINK_FONT.path(text, size, x0 + 54, cy + 10.5 * size / LINK_SIZE, tracking=LINK_TRACK)
	plates = {'yellow': [], 'pink': [], 'blue': []}
	plates[dot].append(f'<circle cx="{f1(x0 + 29)}" cy="{f1(cy)}" r="11"/>')
	for k in (('pink', 'blue') if theme == 'light' else ('pink', 'yellow')):
		plates[k].append('<use href="#t"/>')
	plates['blue'].append(arrow(x0 + w - 18, cy - 8, 14, 3.4))
	shown = f'width="{f1(Wl * LINK_SHOW / LINK_H)}" height="{LINK_SHOW}"'
	lab = NP.esc(label)
	out = [f'<svg xmlns="http://www.w3.org/2000/svg" {shown} viewBox="0 0 {Wl} {LINK_H}" role="img" aria-label="{lab}">',
		f'<title>{lab}</title>',
		f'<style>.plate{{mix-blend-mode:{T["blend"]}}}</style>',
		'<defs>',
		f'<pattern id="pp" patternUnits="userSpaceOnUse" width="160" height="160"><image href="{paper}" width="160" height="160"/></pattern>',
		f'<pattern id="sp" patternUnits="userSpaceOnUse" width="160" height="160" patternTransform="rotate(9)"><image href="{speck}" width="160" height="160"/></pattern>',
		f'<clipPath id="c"><path d="{paper_d}"/></clipPath>',
		f'<filter id="s" x="-10%" y="-10%" width="120%" height="130%"><feDropShadow dx="0" dy="2" stdDeviation="2.5" flood-color="#000" flood-opacity="{T["shadow_a"]}"/></filter>',
		f'<path id="t" d="{glyphs}"/>',
		'</defs>',
		f'<g transform="rotate({rot} {f1(Wl / 2)} {f1(LINK_H / 2)})">',
		f'<path d="{paper_d}" fill="{hexrgb(T["paper"])}" filter="url(#s)"/>',
		'<g clip-path="url(#c)" style="isolation:isolate">',
		f'<path d="{paper_d}" fill="url(#pp)"/>']
	for k in ('yellow', 'pink', 'blue'):
		if plates[k]:
			tr = ' transform="translate(1.2 .9)"' if k == 'pink' else ''
			out.append(f'<g{tr}><g class="plate" fill="{T[k]}" stroke="{T[k]}" stroke-width="0">' + ''.join(plates[k]) + '</g></g>')
	out += [f'<path d="{paper_d}" fill="url(#sp)"/>', '</g>', '</g></svg>']
	return '\n'.join(out)


def main():
	L = layout()
	for theme in THEMES:
		NP.write(theme, hero(theme, L))
		for i, link in enumerate(CFG['links']):
			NP.write_link(i, theme, link_svg(theme, i, link['label']))
	print(f'{NAME}: name at {L["size"]:.0f}, {len(L["desk"])} desktop lines, {len(L["phone"])} phone lines, {W} x {L["H"]}')


if __name__ == '__main__':
	main()
