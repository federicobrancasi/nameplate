#!/usr/bin/env python3
"""Customer Copy · Full Receipt: a thermal printer prints a receipt that ends with your name under the tear bar.

    node bin/nameplate.mjs build --name "Ada Lovelace" --role "…" --designs receipt

One SVG per theme (846 px wide) holds the printer and the whole receipt, so the paper itself feeds out of the
slot, line by line, from the torn end to the name. It prints in "upside-down mode" (ESC/POS ESC { 1, last
line first), the way a printer facing the customer does, so the receipt reads top to bottom and the name
ends up right under the tear bar. Every line comes from the config: the name in triple size, the role's
first clause as the header, the cashier's first name, the *emphasised* parts of the role as items for NOW
and the 'before' line as items for BEFORE, and a Code 128 barcode of the website (left out without one).
Text is Martian Mono glyph outlines (one <path> per glyph, placed with <use>). The scene is drawn at ZOOM of its
size, so the printer and its receipt fit above the fold; below 520 px (a phone) the SVG zooms in on the printer
and the top of the receipt. Each link is a tear-off coupon of its own under it.
"""
import math
import os
import random
import re
import sys
import unicodedata
from urllib.parse import unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
from receipt import Ink, barcode_path, code128, face, fmt, printable, stops, torn

CFG = NP.config()
NAME = CFG['name']

# ---------------------------------------------------------------- geometry (scene px; the banner is 846 px wide)
W = 846
CX = W / 2
ZOOM = 0.66                  # the scene's size in the banner (1 = scene px are CSS px at 846 px)
PHONE_ZOOM = 1.32            # on a phone: the scene's middle 641 px fill the banner
BL, BR = 150, 696            # printer body
BT, BB = 10, 172             # printer top and bottom (incl. the visible front face)
FRONT = 157                  # edge between the top surface and the front face
SLOT = 145                   # paper leaves the printer here
PW = 456
PX0, PX1 = CX - PW / 2, CX + PW / 2
COLS = 32
MARGIN = 21
CW = (PW - 2 * MARGIN) / COLS
FS = CW / 0.6                # Martian Mono wdth 75: 0.6 em advance, caps 0.8 em
TX = PX0 + MARGIN

FACES = {'r': face(75, 470), 'b': face(75, 760)}

# ---------------------------------------------------------------- themes
THEMES = {
    'dark': dict(
        ink='#1a1916', ink2='#47433c', dots='#938d82',
        paper='#f5f1e8', paper_edge='rgba(0,0,0,0.35)',
        curl=[(0, 'rgba(70,55,35,0.16)'), (0.06, 'rgba(70,55,35,0.035)'), (0.16, 'rgba(70,55,35,0)'),
              (0.84, 'rgba(70,55,35,0)'), (0.94, 'rgba(70,55,35,0.04)'), (1, 'rgba(70,55,35,0.2)')],
        end_curl=[(0, 'rgba(60,45,30,0)'), (0.5, 'rgba(60,45,30,0.10)'), (0.82, 'rgba(255,250,240,0.10)'),
                  (1, 'rgba(60,45,30,0.12)')],
        paper_shadow='rgba(0,0,0,0.55)', end_shadow='rgba(0,0,0,0.6)',
        fall='#0d1117', fall_a=[(0, 0), (0.25, 0.0), (0.7, 0.12), (1, 0.26)],
        pool=[(0, 'rgba(255,226,186,0.16)'), (0.45, 'rgba(255,226,186,0.075)'), (0.75, 'rgba(255,226,186,0.025)'),
              (1, 'rgba(255,226,186,0)')],
        body=[(0, '#565a63'), (0.35, '#3d4047'), (1, '#2a2c31')], face_=['#202226', '#141518'],
        rim='rgba(255,255,255,0.22)', edge='rgba(0,0,0,0.75)', sheen='rgba(255,236,214,0.16)',
        lid=[(0, '#40434a'), (1, '#2f3137')], lid_glint='rgba(255,240,225,0.06)', seam='rgba(0,0,0,0.62)', seam_hi='rgba(255,255,255,0.075)',
        deboss='rgba(0,0,0,0.55)', deboss_hi='rgba(255,255,255,0.09)',
        slot='#040506', bar=[(0, '#c9ccd2'), (0.4, '#8b8f96'), (1, '#55585e')], teeth='#3d4045', bar_hi='rgba(255,255,255,0.75)',
        lip='rgba(0,0,0,0.42)', psh='rgba(0,0,0,0.85)', csh='rgba(0,0,0,0.7)',
        led_off='#22342a', led='#46e472', led_glow='rgba(70,228,114,0.55)',
        amb_off='#3b3227', amb='#ffb340', amb_glow='rgba(255,179,64,0.6)',
        btn=[(0, '#4b4e56'), (1, '#2c2e33')], btn_rim='rgba(255,255,255,0.16)',
    ),
    'light': dict(
        ink='#1c1c1e', ink2='#4a4a4e', dots='#a3a3a8',
        paper='#ffffff', paper_edge='rgba(0,0,0,0.10)',
        curl=[(0, 'rgba(40,45,60,0.06)'), (0.06, 'rgba(40,45,60,0.012)'), (0.16, 'rgba(40,45,60,0)'),
              (0.84, 'rgba(40,45,60,0)'), (0.94, 'rgba(40,45,60,0.015)'), (1, 'rgba(40,45,60,0.07)')],
        end_curl=[(0, 'rgba(40,45,60,0)'), (0.5, 'rgba(40,45,60,0.05)'), (0.82, 'rgba(255,255,255,0)'),
                  (1, 'rgba(40,45,60,0.05)')],
        paper_shadow='rgba(25,30,45,0.13)', end_shadow='rgba(25,30,45,0.2)',
        fall=None, fall_a=None, pool=None,
        body=[(0, '#ffffff'), (0.45, '#f6f5f2'), (1, '#e9e8e4')], face_=['#dcdad5', '#cfcdc7'],
        rim='rgba(255,255,255,1)', edge='rgba(0,0,0,0.12)', sheen='rgba(255,255,255,0.9)',
        lid=[(0, '#fbfbf9'), (1, '#f0efeb')], lid_glint='rgba(255,255,255,0.9)', seam='rgba(0,0,0,0.15)', seam_hi='rgba(255,255,255,1)',
        deboss='rgba(0,0,0,0.16)', deboss_hi='rgba(255,255,255,0.95)',
        slot='#2a2a2d', bar=[(0, '#fafafb'), (0.45, '#c9cacd'), (1, '#a1a2a6')], teeth='#8e8f93', bar_hi='rgba(255,255,255,0.9)',
        lip='rgba(30,35,50,0.16)', psh='rgba(25,30,45,0.2)', csh='rgba(25,30,45,0.16)',
        led_off='#d6ddd8', led='#2fd158', led_glow='rgba(47,209,88,0.5)',
        amb_off='#ebe0d0', amb='#ffa91f', amb_glow='rgba(255,169,31,0.55)',
        btn=[(0, '#ffffff'), (1, '#e6e5e1')], btn_rim='rgba(255,255,255,1)',
    ),
}

# ---------------------------------------------------------------- the receipt, top to bottom
R = 22


def T(segs, h=R, sx=1, sy=1, tone='ink'):
    return dict(kind='text', segs=segs, h=h, sx=sx, sy=sy, tone=tone)


def gap(h):
    return dict(kind='gap', h=h)


def center(s, style='r', sx=1):
    return [((COLS / sx - len(s)) / 2, s, style)]


def split(a, b, style='r'):
    return [(0, a, style), (COLS - len(b), b, style)]


def lead(a, b):
    n = COLS - len(a) - len(b) - 2
    return [(0, a, 'r'), (len(a) + 1, '.' * n, 'dots'), (COLS - len(b), b, 'b')]


def rule(ch):
    return T([(0, ch * COLS, 'dots')], h=16)


def wrap(text, width):
    """Word wrap to `width` cells; a word longer than a line is cut."""
    lines, cur = [], ''
    for w in text.split():
        while len(w) > width:
            if cur:
                lines.append(cur)
                cur = ''
            lines.append(w[:width])
            w = w[width:]
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += ' ' + w
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def shorten(text, fits):
    """`text` cut at a word and ended with '...' so that fits(text) holds (unchanged when it already does)."""
    if fits(text):
        return text
    words = text.split()
    while len(words) > 1 and not fits(' '.join(words) + '...'):
        words.pop()
    return ' '.join(words).rstrip(',;:.') + '...'


def lead_rows(a, b, max_rows=2):
    """An item: 'AI IN VS CODE ........ NOW'. Long items wrap, with the dots and the tag on the last line, over
    at most max_rows rows (longer ones are cut with '...')."""
    room = COLS - len(b) - 4          # cells left for the item on the tag's line (two spaces, at least two dots)
    if len(a) <= room:
        return [T(lead(a, b))]

    def fits(text):
        lines = wrap(text, COLS)
        return len(lines) + (len(lines[-1]) > room) <= max_rows

    a = shorten(a, fits)
    if len(a) <= room:
        return [T(lead(a, b))]
    lines = wrap(a, COLS)
    if len(lines[-1]) > room:
        lines.append('')
    rows = [T([(0, ln, 'r')]) for ln in lines[:-1]]
    last = lines[-1]
    if last:
        rows.append(T(lead(last, b)))
    else:
        rows.append(T([(0, '.' * (COLS - len(b) - 1), 'dots'), (COLS - len(b), b, 'b')]))
    return rows


LEAD_IN = re.compile(r'^(before( that| this)?|previously|earlier|formerly|prior to that|until recently)\s*,\s*', re.I)
GENERIC = {'research', 'work', 'engineering', 'development', 'studies', 'internship', 'internships'}


def role_header(role):
    """'Research engineer at Microsoft, working on *AI in VS Code*.' -> 'RESEARCH ENGINEER AT MICROSOFT'."""
    t = NP.plain(role).strip()
    return t.split(', ', 1)[0].rstrip(' ,;:.').upper()


def now_items(role):
    """What the role says you do now: its *emphasised* parts ('AI IN VS CODE'), else its second clause."""
    em = [t.strip(' ,;:.') for t, e in NP.spans(role) if e and t.strip(' ,;:.')]
    if em:
        return [t.upper() for t in em]
    t = NP.plain(role).strip()
    if ', ' in t:
        rest = t.split(', ', 1)[1].strip(' ,;:.')
        return [rest.upper()] if rest else []
    return []


def before_items(before):
    """'Before that, ML research at CERN and ETH Zürich.' -> ['ML AT CERN', 'ML AT ETH ZÜRICH'].

    One item per place after the last ' at '. When an item would not fit on its line, a generic last word of
    the activity ('research', 'work', ...) is dropped, as receipts abbreviate; if that is not enough and there
    are several places, the items are just the places. Anything still too long wraps.
    """
    t = LEAD_IN.sub('', NP.plain(before).strip()).strip(' ,;:.')
    if not t:
        return []
    i = t.lower().rfind(' at ')
    if i < 0:
        return [t.upper()]
    act, rest = t[:i].strip(), t[i + 4:].strip()
    places = [m.strip() for m in re.split(r',\s*(?:and\s+|&\s+)?|\s+and\s+|\s+&\s+', rest) if m.strip()]
    if not act or not places:
        return [t.upper()]
    items = ['%s AT %s' % (act, pl) for pl in places]
    room = COLS - len('BEFORE') - 4
    words = act.split()
    if any(len(printable(x.upper())) > room for x in items) and len(words) > 1 and words[-1].lower() in GENERIC:
        short = ['%s AT %s' % (' '.join(words[:-1]), pl) for pl in places]
        if all(len(printable(x.upper())) <= room for x in short):
            items = short
    if len(places) > 1 and any(len(printable(x.upper())) > room for x in items):
        items = places                 # a long activity is not repeated on every line: just the places
    return [x.upper() for x in items]


def site(url):
    """'https://www.branca.si/' -> 'www.branca.si'; what the barcode encodes and the receipt prints under it."""
    u = re.sub(r'^[a-z][a-z0-9+.-]*://', '', url.strip(), flags=re.I).rstrip('/')
    return ''.join(c for c in NP.fold(u) if 32 <= ord(c) < 127)


def name_rows(name):
    """The name in big print: on one line when it fits in triple size, else on two (NP.split_two), in triple size
    when they fit, else double, else smaller. A line with accented capitals gets the room its accents need."""
    f = FACES['b']
    one = printable(name.upper(), f)
    lines = [one] if len(one) <= COLS / 3 else [printable(ln.upper(), f) for ln in NP.split_two(name)]
    longest = max(len(ln) for ln in lines)
    s = 3 if longest <= COLS / 3 else 2 if longest <= COLS / 2 else COLS / longest
    h = round(58 * s / 3 * 2) / 2
    rows = []
    for i, ln in enumerate(lines):
        over = max([f.top(ch) for ch in ln if ch != ' '] + [0]) - 0.8 * f.upm
        lift = over / f.upm * FS * s - (h - 0.8 * FS * s) / 2 + 1
        if i and lift > 0:
            rows.append(gap(math.ceil(lift)))
        rows.append(T(center(ln, 'b', s), h=h, sx=s, sy=s))
    return rows


def accent_room(rows):
    """A line with accented capitals ('ML AT ETH ZÜRICH') gets the room its accents need under the line above."""
    out = []
    for r in rows:
        if r['kind'] == 'text' and r['sy'] == 1 and out and out[-1]['kind'] == 'text':
            top = max([FACES['b' if st == 'b' else 'r'].top(ch) for _, s, st in r['segs'] for ch in s if ch != ' '] + [0])
            over = (top - 0.8 * FACES['r'].upm) / FACES['r'].upm * FS - (R - 0.8 * FS - 1.3)
            if over > 0:
                out.append(gap(math.ceil(over)))
        out.append(r)
    return out


def build_rows(header=4, now=3, before=4):
    """The receipt's rows, top to bottom, with at most `header` lines of role header, `now` NOW items and
    `before` BEFORE items (each item at most two rows)."""
    p = lambda t: printable(t, FACES['r'])
    rows = [gap(14)] + name_rows(NAME) + [gap(8)]
    if CFG['role']:
        head = shorten(p(role_header(CFG['role'])), lambda t: len(wrap(t, COLS)) <= header)
        rows += [T(center(ln)) for ln in wrap(head, COLS)]
    rows += [gap(2), rule('='), T(split('DATE: TODAY', 'TIME: NOW'))]
    cashier = p('CASHIER: ' + NP.first_name(NAME).upper())[:COLS]
    if len(cashier) + 1 + len('GUEST: YOU') <= COLS:
        rows.append(T(split(cashier, 'GUEST: YOU')))
    else:
        rows += [T([(0, cashier, 'r')]), T([(COLS - len('GUEST: YOU'), 'GUEST: YOU', 'r')])]
    rows.append(rule('-'))
    items = [(p(x), 'NOW') for x in (now_items(CFG['role']) if CFG['role'] else [])][:now]
    items += [(p(x), 'BEFORE') for x in (before_items(CFG['before']) if CFG['before'] else [])][:before]
    if items:
        for a, b in items:
            rows += lead_rows(a, b)
        rows.append(rule('-'))
    rows += [T([(0, 'TOTAL', 'b'), (COLS - 4, '0.00', 'b')], h=46, sy=2),
             T(center('(VISITS ARE ALWAYS FREE)'), tone='ink2')]
    url = site(CFG['website']) if CFG['website'] else ''
    if url:
        shown = p(url)
        sx = min(1.0, COLS / len(shown))
        rows += [gap(9), dict(kind='barcode', h=BAR_H, modules=code128(url)), gap(1),
                 T(center(shown, 'r', sx), h=22, sx=sx, tone='ink2')]
    rows += [gap(6), T(center('THANK YOU FOR VISITING', 'b')), T(center('** CUSTOMER COPY **'), h=21, tone='ink2'),
             gap(14)]
    return accent_room(rows)


UNDER = 16                           # scene px under the torn end's mean line


def height(rows):
    return int(math.ceil(SLOT + sum(r['h'] for r in rows) + UNDER))


BAR_H = 42
MAX_H = 760                          # scene px: a long role and 'before' give fewer header lines and items
ROWS = build_rows()
for _limits in ((4, 3, 3), (4, 2, 3), (3, 2, 2), (2, 1, 2), (2, 1, 1)):
    if height(ROWS) <= MAX_H:
        break
    ROWS = build_rows(*_limits)
PLACED = []
_y = SLOT
for r in ROWS:
    PLACED.append((_y, r))
    _y += r['h']
PAPER_END = _y                       # mean y of the torn end, once everything is printed
H = int(math.ceil(PAPER_END + UNDER))
OUT_H = int(math.ceil(H * ZOOM))     # the banner's height

# the torn end: the previous customer's tear, curling up a little
EDGE = torn(PX0 + 1.5, PX1 - 1.5, PAPER_END, seed=5, depth=(5.0, 7.2), rise=(-1.2, 0.4), step=(4.6, 5.5))
EDGE[0] = (PX0 + 1.5, PAPER_END + 0.6)


def paper_outline(top):
    c = PAPER_END - 40
    return ('M%s %s L%s %s L%s %s Q%s %s %.1f %.1f %s Q%s %s %s %s Z' % (
        fmt(PX0), fmt(top), fmt(PX1), fmt(top), fmt(PX1), fmt(c), fmt(PX1), fmt(PAPER_END - 10),
        EDGE[-1][0], EDGE[-1][1], ' '.join('L%.1f %.1f' % p for p in reversed(EDGE)),
        fmt(PX0), fmt(PAPER_END - 10), fmt(PX0), fmt(c)))


PAPER = paper_outline(SLOT - 40)

# ---------------------------------------------------------------- motion
T0 = 0.5           # printing starts


def feed_css():
    """Line feeds from the torn end up to the name, each a short eased move and a pause while the head prints
    the next line. Returns the CSS and the time printing ends."""
    steps = []
    pend = 0
    for _, r in reversed(PLACED):
        if r['kind'] == 'gap':
            pend += r['h']
            continue
        steps.append(r['h'] + pend)
        pend = 0
    steps[-1] += pend                  # the top margin feeds with the name
    peek = 5                           # the old torn edge already shows under the tear bar
    steps[0] -= peek
    total_feed = sum(steps)
    off = -total_feed
    t = T0
    keys = [(0, off, None)]
    for i, h in enumerate(steps):
        move = 0.045 + 0.0017 * h
        keys.append((t, off, 'cubic-bezier(.42,0,.22,1)'))
        off += h
        t += move
        keys.append((t, off, None))
        t += 0.042 if i < len(steps) - 1 else 0
    end = t
    total = end + 0.4
    kf = []
    for tt, o, tf in keys:
        p = tt / total * 100
        kf.append('%.3f%%{transform:translateY(%.2fpx)%s}' % (p, o, ';animation-timing-function:' + tf if tf else ''))
    kf.append('100%{transform:translateY(0)}')
    buzz_n = int((end - T0) / 0.05)
    blink_n = int((end - T0) / 0.18)
    css = (
        '@keyframes feed{%s}'
        '.feed{animation:feed %.3fs linear both}'
        '@keyframes buzz{0%%,100%%{transform:translate(0,0)}25%%{transform:translate(.25px,.35px)}'
        '75%%{transform:translate(-.2px,-.3px)}}'
        '.buzz{animation:buzz .05s linear %.2fs %d}'
        '@keyframes on{from{opacity:0}to{opacity:1}}'
        '.led{animation:on .25s ease-out .3s both}'
        '@keyframes blink{0%%{opacity:1}50%%{opacity:0}}'
        '.blink{opacity:0;animation:blink .36s step-end %.2fs %d}'
        '@keyframes breathe{0%%,100%%{opacity:.55}50%%{opacity:1}}'
        '.glow{animation:on .25s ease-out .3s both,breathe 2.6s ease-in-out %.2fs infinite}'
        '@keyframes sway{0%%,100%%{transform:skewX(0)}28%%{transform:skewX(.32deg)}72%%{transform:skewX(-.26deg)}}'
        '.sway{transform-origin:%spx %dpx;animation:sway 5.2s ease-in-out %.2fs infinite}'
        '.pf{visibility:hidden}'
        '@media (max-width:520px){.fit{transform:translate(%.1fpx,-4px) scale(%.4f)}.pool{transform:none}.pf{visibility:visible}}'
        '@media (prefers-reduced-motion:reduce){.feed,.buzz,.led,.blink,.glow,.sway{animation:none}}'
    ) % (''.join(kf), total, T0, buzz_n, T0, blink_n, end + 0.3, fmt(CX), SLOT, end + 0.15, CX * (1 - PHONE_ZOOM), PHONE_ZOOM)
    return css, end


# ---------------------------------------------------------------- drawing
class Scene:
    def __init__(self, theme):
        self.t = THEMES[theme]
        self.theme = theme
        self.ink = Ink(FACES)
        self.defs = []

    def text_row(self, ry, r):
        t = self.t
        out = []
        tone = 0.9 + 0.1 * random.Random(int(ry * 7)).random()
        cap = 0.8 * FS * r['sy']
        base = ry + (r['h'] - cap) / 2 + cap
        for col, s, style in r['segs']:
            fill = {'dots': t['dots'], 'r': t[r['tone']], 'b': t['ink']}[style]
            out.append(self.ink.run(s, TX + col * CW * r['sx'], base, FS, fill, 'r' if style == 'dots' else style,
                                    r['sx'], r['sy'], extra=' fill-opacity="%.2f"' % tone if style != 'dots' else ''))
        return ''.join(out)

    # -- the paper (moves as one piece)
    def paper(self):
        t = self.t
        d = self.defs
        d.append('<linearGradient id="curl" gradientUnits="userSpaceOnUse" x1="%s" x2="%s" y1="0" y2="0">%s'
                 '</linearGradient>' % (fmt(PX0), fmt(PX1), stops(t['curl'])))
        d.append('<linearGradient id="endc" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="%d" y2="%d">%s'
                 '</linearGradient>' % (PAPER_END - 46, PAPER_END + 8, stops(t['end_curl'])))
        d.append('<linearGradient id="side" x1="0" x2="1">%s</linearGradient>' % stops(
            [(0, 'rgba(0,0,0,0)'), (1, t['paper_shadow'])]))
        d.append('<radialGradient id="ends" gradientUnits="userSpaceOnUse" cx="%s" cy="%d" r="%d" '
                 'gradientTransform="translate(%s %d) scale(1 0.055) translate(-%s -%d)">%s</radialGradient>' % (
                     fmt(CX), PAPER_END, PW * 0.62, fmt(CX), PAPER_END, fmt(CX), PAPER_END,
                     stops([(0, t['end_shadow']), (1, 'rgba(0,0,0,0)')])))
        out = []
        # soft shadows the strip casts on the counter: along both edges (fading out before the curled end),
        # and a wider one under the lifted end
        top = SLOT - 40
        d.append('<linearGradient id="sidefade" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="%d" y2="%d">'
                 '<stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>'
                 '<mask id="sidem" maskUnits="userSpaceOnUse" x="%d" y="%d" width="%d" height="%d">'
                 '<rect x="%d" y="%d" width="%d" height="%d" fill="url(#sidefade)"/></mask>' % (
                     PAPER_END - 60, PAPER_END - 12, PX0 - 20, top, PW + 40, PAPER_END - top,
                     PX0 - 20, top, PW + 40, PAPER_END - top))
        out.append('<g mask="url(#sidem)"><rect x="%s" y="%d" width="7" height="%d" fill="url(#side)"/>' % (
            fmt(PX0 - 7), top, PAPER_END - top))
        out.append('<rect x="%s" y="%d" width="7" height="%d" fill="url(#side)" transform="translate(%s 0) scale(-1 1) translate(-%s 0)"/></g>' % (
            fmt(PX1), top, PAPER_END - top, fmt(PX1 + 3.5), fmt(PX1 + 3.5)))
        out.append('<rect x="%s" y="%d" width="%d" height="%d" fill="url(#ends)" transform="translate(0 3)"/>' % (
            fmt(CX - PW * 0.62), PAPER_END - 40, PW * 1.24, 80))
        out.append('<path d="%s" fill="%s"/>' % (PAPER, t['paper']))
        out.append('<path d="%s" fill="url(#curl)"/>' % PAPER)
        rows = []
        for ry, r in PLACED:
            if r['kind'] == 'text':
                rows.append(self.text_row(ry, r))
            elif r['kind'] == 'barcode':
                mods = r['modules']
                m = min(2.2, (PW - 2 * MARGIN) / len(mods))
                rows.append('<path d="%s" fill="%s"/>' % (barcode_path(mods, CX - len(mods) * m / 2, ry, BAR_H, m), t['ink']))
        out.append(''.join(rows))
        out.append('<path d="%s" fill="url(#endc)"/>' % paper_outline(PAPER_END - 46))
        out.append('<path d="%s" fill="none" stroke="%s" stroke-width="0.7"/>' % (PAPER, t['paper_edge']))
        return ''.join(out)

    # -- the printer
    def printer(self):
        t = self.t
        d = self.defs
        d += [
            '<filter id="blur14" x="-20%" y="-40%" width="140%" height="200%"><feGaussianBlur stdDeviation="14"/></filter>',
            '<filter id="blur3" x="-10%" y="-20%" width="120%" height="140%"><feGaussianBlur stdDeviation="2.6"/></filter>',
            '<linearGradient id="body" x1="0" y1="0" x2="0" y2="1">%s</linearGradient>' % stops(t['body']),
            '<linearGradient id="face" x1="0" y1="0" x2="0" y2="1">%s</linearGradient>' % stops(
                [(0, t['face_'][0]), (1, t['face_'][1])]),
            '<radialGradient id="sheen" gradientUnits="userSpaceOnUse" cx="%d" cy="%d" r="300" '
            'gradientTransform="translate(%d %d) scale(1.25 0.42) translate(-%d -%d)">%s</radialGradient>' % (
                BL + 170, BT, BL + 170, BT, BL + 170, BT, stops([(0, t['sheen']), (1, 'rgba(255,255,255,0)')])),
            '<linearGradient id="lid" x1="0" y1="0" x2="0" y2="1">%s</linearGradient>' % stops(t['lid']),
            '<linearGradient id="bar" x1="0" y1="0" x2="0" y2="1">%s</linearGradient>' % stops(t['bar']),
            '<linearGradient id="btn" x1="0" y1="0" x2="0" y2="1">%s</linearGradient>' % stops(t['btn']),
            '<radialGradient id="gglow">%s</radialGradient>' % stops([(0, t['led_glow']), (1, 'rgba(0,0,0,0)')]),
            '<radialGradient id="aglow">%s</radialGradient>' % stops([(0, t['amb_glow']), (1, 'rgba(0,0,0,0)')]),
            '<linearGradient id="lip" x1="0" y1="0" x2="0" y2="1">%s</linearGradient>' % stops(
                [(0, t['lip']), (0.4, t['lip'].rsplit(',', 1)[0] + ',0.12)'), (1, 'rgba(0,0,0,0)')]),
            '<clipPath id="bodyclip"><rect x="%d" y="%d" width="%d" height="%d" rx="30"/></clipPath>' % (
                BL, BT, BR - BL, BB - BT),
        ]
        w = BR - BL
        under = [
            '<rect x="%d" y="%d" width="%d" height="%d" rx="34" fill="%s" filter="url(#blur14)"/>' % (
                BL + 16, BT + 26, w - 32, BB - BT - 12, t['psh']),
            '<rect x="%d" y="%d" width="%d" height="%d" rx="30" fill="%s" filter="url(#blur3)"/>' % (
                BL + 3, BT + 5, w - 6, BB - BT - 2, t['csh']),
        ]
        b = ['<g class="buzz">']
        b.append('<rect x="%d" y="%d" width="%d" height="%d" rx="30" fill="url(#face)"/>' % (BL, BT, w, BB - BT))
        b.append('<g clip-path="url(#bodyclip)"><rect x="%d" y="%d" width="%d" height="%d" fill="url(#body)"/>'
                 '<rect x="%d" y="%d" width="%d" height="%d" fill="url(#sheen)"/></g>' % (
                     BL, BT, w, FRONT - BT, BL, BT, w, FRONT - BT))
        # the rounded front edge between the top and the front face
        b.append('<path d="M%d %d H%d" stroke="%s" stroke-width="1" opacity="0.8"/>' % (BL + 24, FRONT, BR - 24, t['rim']))
        b.append('<rect x="%.1f" y="%.1f" width="%d" height="%d" rx="29.5" fill="none" stroke="%s"/>' % (
            BL + 0.5, BT + 0.5, w - 1, BB - BT - 1, t['edge']))
        b.append('<path d="M%d %.1f H%d" stroke="%s" stroke-width="1.3" stroke-linecap="round"/>' % (
            BL + 26, BT + 1.6, BR - 26, t['rim']))
        # lid over the paper roll
        lx0, lx1, ly0, ly1 = BL + 22, BR - 92, BT + 17, 122
        b.append('<rect x="%d" y="%d" width="%d" height="%d" rx="17" fill="url(#lid)"/>' % (lx0, ly0, lx1 - lx0, ly1 - ly0))
        b.append('<rect x="%.1f" y="%.1f" width="%d" height="%d" rx="16.5" fill="none" stroke="%s" stroke-width="1.3"/>' % (
            lx0 + 0.5, ly0 + 0.5, lx1 - lx0 - 1, ly1 - ly0 - 1, t['seam']))
        b.append('<rect x="%.1f" y="%.1f" width="%d" height="%d" rx="15.5" fill="none" stroke="%s" stroke-width="1"/>' % (
            lx0 + 1.6, ly0 + 1.8, lx1 - lx0 - 3.2, ly1 - ly0 - 3.4, t['seam_hi']))
        lc = (lx0 + lx1) / 2
        d.append('<linearGradient id="glint" x1="0" y1="0" x2="1" y2="0.35">%s</linearGradient>' % stops(
            [(0, 'rgba(255,255,255,0)'), (0.18, 'rgba(255,255,255,0)'), (0.26, t['lid_glint']),
             (0.34, 'rgba(255,255,255,0)'), (0.38, 'rgba(255,255,255,0)'), (0.41, t['lid_glint']),
             (0.45, 'rgba(255,255,255,0)'), (1, 'rgba(255,255,255,0)')]))
        b.append('<rect x="%d" y="%d" width="%d" height="%d" rx="17" fill="url(#glint)"/>' % (lx0, ly0, lx1 - lx0, ly1 - ly0))
        b.append('<path d="M%.1f %d a22 7.5 0 0 0 44 0 Z" fill="%s"/>' % (lc - 22, ly1, t['seam']))
        # debossed model name
        word = 'THERMAL 80'
        k = 7.4 / 1000
        x0 = lc - len(word) * 600 * k * 1.55 / 2
        for col, dy in ((t['deboss_hi'], 0.9), (t['deboss'], 0)):
            uses = []
            for i, ch in enumerate(word):
                if ch != ' ':
                    self.ink.used.add(('b', ch))
                    uses.append('<use href="#gb%x" x="%d"/>' % (ord(ch), i * 600 * 1.55))
            b.append('<g fill="%s" transform="translate(%.2f %.2f) scale(%.5f %.5f)">%s</g>' % (
                col, x0, ly1 - 14 + dy, k, -k, ''.join(uses)))
        # control panel: power LED, status LED, FEED button
        px = BR - 46
        b.append('<rect x="%.1f" y="%.1f" width="40" height="%d" rx="14" fill="none" stroke="%s" stroke-width="1.2"/>' % (
            px - 20, ly0 + 0.5, ly1 - ly0 - 1, t['seam']))
        b.append('<rect x="%.1f" y="%.1f" width="38" height="%d" rx="13" fill="none" stroke="%s" stroke-width="1"/>' % (
            px - 19, ly0 + 1.8, ly1 - ly0 - 3.4, t['seam_hi']))
        b.append('<circle cx="%d" cy="44" r="14" fill="url(#gglow)" class="glow"/>' % px)
        b.append('<circle cx="%d" cy="44" r="3.4" fill="%s"/>' % (px, t['led_off']))
        b.append('<circle cx="%d" cy="44" r="3.4" fill="%s" class="led"/>' % (px, t['led']))
        b.append('<circle cx="%.1f" cy="42.8" r="1.1" fill="rgba(255,255,255,0.75)" class="led"/>' % (px - 1))
        b.append('<g class="blink"><circle cx="%d" cy="62" r="14" fill="url(#aglow)"/>' % px)
        b.append('<circle cx="%d" cy="62" r="3.4" fill="%s"/></g>' % (px, t['amb']))
        b.append('<circle cx="%d" cy="62" r="3.4" fill="%s" opacity="0.5"/>' % (px, t['amb_off']))
        b.append('<circle cx="%d" cy="96" r="11.5" fill="%s" transform="translate(0 1.3)"/>' % (px, t['seam']))
        b.append('<circle cx="%d" cy="96" r="11.5" fill="url(#btn)"/>' % px)
        b.append('<path d="M%.1f 91.5 a9.5 9.5 0 0 1 15 0" fill="none" stroke="%s" stroke-width="1" stroke-linecap="round"/>' % (
            px - 7.5, t['btn_rim']))
        # paper exit
        b.append('<rect x="%d" y="%d" width="%d" height="12" rx="4" fill="%s"/>' % (BL + 20, SLOT - 9, w - 40, t['slot']))
        b.append('</g>')
        front = [
            '<rect x="%s" y="%d" width="%d" height="22" fill="url(#lip)"/>' % (fmt(PX0), SLOT, PW),
            '<g class="buzz">',
            '<rect x="%d" y="%d" width="%d" height="8" rx="2.4" fill="url(#bar)"/>' % (BL + 16, SLOT - 12, w - 32),
        ]
        teeth = ''.join('L%.1f %.1f L%.1f %.1f ' % (x + 1.5, SLOT - 0.6, x + 3, SLOT - 4) for x in range(BL + 22, BR - 22, 3))
        front.append('<path d="M%d %d %s Z" fill="%s"/>' % (BL + 22, SLOT - 4, teeth, t['teeth']))
        front.append('<path d="M%d %.1f H%d" stroke="%s" stroke-width="0.8"/>' % (BL + 18, SLOT - 11.2, BR - 18, t['bar_hi']))
        front.append('</g>')
        return ''.join(under), ''.join(b), ''.join(front)

    def build(self):
        t = self.t
        css, _ = feed_css()
        under, body, front = self.printer()
        paper = self.paper()
        self.defs.append('<clipPath id="out"><rect x="%d" y="%d" width="%d" height="%d"/></clipPath>' % (
            PX0 - 40, SLOT, PW + 80, H - SLOT))
        pool = fall = ''
        if t['pool']:
            self.defs.append('<radialGradient id="pool">%s</radialGradient>' % stops(t['pool']))
            # the light pool fills the banner on a phone and narrows to the scene on a desktop
            pool = ('<ellipse class="pool" cx="%s" cy="%s" rx="%d" ry="%s" fill="url(#pool)" '
                    'transform="translate(%s 0) scale(%s 1)"/>' % (
                        fmt(CX), fmt(OUT_H / 2), W / 2 - 12, fmt(OUT_H / 2 - 6 * ZOOM), fmt(CX * (1 - ZOOM)), fmt(ZOOM)))
        if t['fall']:
            self.defs.append('<linearGradient id="fall" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="%d" y2="%d">%s'
                             '</linearGradient>' % (BB, PAPER_END + 10, stops(
                                 [(o, 'rgba(13,17,23,%s)' % a) for o, a in t['fall_a']])))
            fall = '<rect y="%d" width="%d" height="%d" fill="url(#fall)"/>' % (BB, W, H - BB)
        stage = ''.join([under, body,
                         '<g clip-path="url(#out)"><g class="feed"><g class="sway">%s</g></g></g>' % paper,
                         front, fall])
        # the scene at ZOOM, centred (on a phone the CSS above zooms in on it instead)
        fit = 'translate(%s 0) scale(%s)' % (fmt(CX * (1 - ZOOM)), fmt(ZOOM))
        # on a phone the stage is cropped: let the receipt run out into the page instead of a hard cut
        bg = '#0d1117' if self.theme == 'dark' else '#ffffff'
        self.defs.append('<linearGradient id="pfade" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="%s" '
                         'stop-opacity="0"/><stop offset="1" stop-color="%s"/></linearGradient>' % (bg, bg))
        pf = '<rect class="pf" y="%d" width="%d" height="60" fill="url(#pfade)"/>' % (OUT_H - 60, W)
        label = NP.esc(alt())
        return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" role="img" '
                'aria-label="%s"><title>%s</title>'
                '<style>%s</style><defs>%s%s</defs>%s<g class="fit" transform="%s"><g class="stage">%s</g></g>%s</svg>') % (
            W, OUT_H, W, OUT_H, label, label, css, ''.join(self.defs), self.ink.defs(), pool, fit, stage, pf)


# ---------------------------------------------------------------- coupons (the links)
# Tear-off coupons, one per link: the label in bold capitals with an arrow, and under it in small print where the
# link goes (a handle, a host or 'say hello'). Torn top and bottom, a little crooked, with a soft shadow.
KW_MIN, KW_MAX, KH = 150, 300, 64
TILT = [-1.6, 1.2, -0.8, 1.5, -1.2, 0.9, -1.4, 1.1]
TITLE, TITLE_MIN, NOTE = 15.5, 12.5, 11.5
NOTE_AGAIN = {'github': 'on github', 'linkedin': 'on linkedin', 'x': 'on x', 'email': 'say hello', 'website': 'website'}


def coupon_note(link):
    """The small print: 'https://x.com/brancasi' -> '@brancasi', a LinkedIn or GitHub profile -> its handle,
    an email -> 'say hello', any other URL -> its host and path. Never the label again."""
    kind = link['kind']
    if kind == 'email':
        return 'say hello'
    u = re.sub(r'^[a-z][a-z0-9+.-]*://', '', unquote(link['url'].strip()), flags=re.I)
    host, _, path = u.partition('/')
    host = host.split('@')[-1].lower()
    host = host[4:] if host.startswith('www.') else host
    parts = [p for p in re.split(r'[?#]', path, 1)[0].split('/') if p]
    if kind == 'x' and parts:
        note = '@' + parts[0].lstrip('@')
    elif kind == 'linkedin' and len(parts) >= 2:
        note = parts[1]
    elif kind == 'github' and parts:
        note = '/'.join(parts[:2])
    else:
        note = '/'.join([host] + parts)
    if note.lower() == link['label'].strip().lower():
        note = NOTE_AGAIN.get(kind, 'website')
    return note


def inkable(text, f):
    """`text` as the coupon can print it: letters the font lacks folded to ASCII, the rest (emoji, CJK) left out."""
    out = []
    for ch in unicodedata.normalize('NFC', text):
        if ch.isspace() or ord(ch) in f.cmap:
            out.append(ch)
        else:
            out.extend(c for c in NP.fold(ch) if ord(c) in f.cmap)
    return ' '.join(''.join(out).split())


def clip(ink, text, size, style, max_w):
    """`text` cut with '…' so that it fits in max_w at `size` (monospace: every cell is as wide)."""
    n = int(max_w // ink.cw(size, style))
    return text if len(text) <= n else text[:max(1, n - 1)].rstrip() + '…'


def coupon(i, link, theme):
    t = THEMES[theme]
    ink = Ink(FACES, prefix='c')
    title = inkable(link['label'].upper(), FACES['b']) or 'LINK'
    note = coupon_note(link)
    if inkable(note, FACES['r']) != note:  # e.g. a host in another script: say what it is instead
        note = NOTE_AGAIN.get(link['kind'], 'website')
    # x0 / x1: the paper's edges (9 px of room each side for the tilt and the shadow); the title starts 11 px in and
    # keeps 10 px from the arrow, which sits 22 px from the right edge; the note may run under the arrow.
    size = TITLE
    room = KW_MAX - 18 - 11 - 10 - 22
    if len(title) * ink.cw(size, 'b') > room:
        size = max(TITLE_MIN, room / len(title) / (ink.cw(TITLE, 'b') / TITLE))
        title = clip(ink, title, size, 'b', room)
    note = clip(ink, note, NOTE, 'r', KW_MAX - 18 - 22)
    need = max(18 + 11 + len(title) * ink.cw(size, 'b') + 10 + 22, 18 + 22 + len(note) * ink.cw(NOTE, 'r'))
    kw = min(KW_MAX, max(KW_MIN, math.ceil(need)))
    x0, x1, ya, yb = 9, kw - 9, 6, KH - 14
    top = torn(x0, x1, ya, seed=31 + i, depth=(-3.6, -2.6), rise=(-0.5, 0.3), step=(4.2, 5.0))
    bot = torn(x0, x1, yb, seed=41 + i, depth=(3.0, 4.2), rise=(-0.4, 0.4), step=(4.2, 5.0))
    path = ('M' + ' L'.join('%.1f %.1f' % p for p in top) + ' L' +
            ' L'.join('%.1f %.1f' % p for p in reversed(bot)) + ' Z')
    ang = TILT[i % len(TILT)] * KW_MIN / kw  # wider coupons tilt less, so their corners stay inside the image
    shadow = t['paper_shadow'] if theme == 'dark' else 'rgba(25,30,45,0.22)'
    body = (
        '<path d="%s" fill="%s" filter="url(#cs)" transform="translate(0 3)"/>' % (path, shadow) +
        '<path d="%s" fill="%s"/>' % (path, t['paper']) +
        '<path d="%s" fill="url(#cc)"/>' % path +
        '<path d="%s" fill="none" stroke="%s" stroke-width="0.7"/>' % (path, t['paper_edge']) +
        ink.run(title, x0 + 11, ya + 20, size, t['ink'], 'b') +
        ink.run(note, x0 + 11, ya + 35.5, NOTE, t['ink2'], 'r') +
        ink.run('→', x1 - 22, ya + 20, TITLE, t['ink'], 'b')
    )
    defs = ('<filter id="cs" x="-10%%" y="-20%%" width="120%%" height="160%%"><feGaussianBlur stdDeviation="2.6"/></filter>'
            '<linearGradient id="cc" x1="0" x2="1">%s</linearGradient>' % stops(t['curl']))
    label = NP.esc(link['label'])
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" role="img" '
            'aria-label="%s"><title>%s</title><defs>%s%s</defs><g transform="rotate(%.2f %s %d)">%s</g></svg>') % (
        kw, KH, kw, KH, label, label, defs, ink.defs(), ang, fmt(kw / 2), KH / 2, body)


def alt():
    """The receipt, read out."""
    out = ['A receipt printer prints a receipt for %s.' % NAME]
    if CFG['role']:
        out.append(NP.plain(CFG['role']))
    if CFG['before']:
        out.append(NP.plain(CFG['before']))
    if CFG['website']:
        out.append('Barcode: %s.' % site(CFG['website']))
    out.append('Total 0.00 (visits are always free). Thank you for visiting.')
    return ' '.join(out)


def main():
    for theme in THEMES:
        NP.write(theme, Scene(theme).build())
        for i, link in enumerate(CFG['links']):
            NP.write_link(i, theme, coupon(i, link, theme))
    _, end = feed_css()
    print('%s: %dx%d, %d rows, printing ends at %.2fs' % (NAME, W, OUT_H, sum(r['kind'] != 'gap' for r in ROWS), end))


if __name__ == '__main__':
    main()
