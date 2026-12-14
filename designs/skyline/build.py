#!/usr/bin/env python3
"""Skyline: a person's real GitHub contribution calendar for the last year, drawn as a city.

    node bin/nameplate.mjs build --name "Ada Lovelace" --github octocat --designs skyline

Steps (intermediates in $NAMEPLATE_CACHE; a step is skipped when its inputs haven't changed):
  1. contributions.py  the calendar, from the public page https://github.com/users/<github>/contributions
                       (no token), cached for the day
  2. this file         the name, role and totals laid out as vector text (nptext), in the original's places
  3. render.mjs        160 frames per theme of the city, drawn on a 2D canvas in headless Chrome (hero.js) at the
                       size they are shown at (PX); a soft halo in the page colour sits under the text so it reads
                       over a busy year. The sweep cursor and the labels that fade are left out: they are vector
                       text too (step 5)
  4. flipbook.py       the loop as a flipbook: the first frame, then small WebP patches of only what changes,
                       switched by CSS step-end animations (one big animated WebP plays in slow motion in Safari)
  5. this file         one SVG per theme, at the best qualities that keep it under TARGET, with the vector text on
                       top, cut to the rows that show something and shown a little smaller than the original (SCALE)
  6. this file         one outlined pill button per link and theme (links/<i>-<theme>.svg), as in the original
"""
import base64
import datetime as dt
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import flipbook as FB
import nameplate as NP
from contributions import calendar
from nptext import measure, missing, text_path, wrap

CFG = NP.config()
NAME = " ".join(CFG["name"].split())
ROLE = " ".join(NP.plain(CFG["role"]).split())
BEFORE = " ".join(NP.plain(CFG["before"]).split())
CACHE = NP.cache_dir()
if not CFG["github"]:
    raise SystemExit("skyline: needs a GitHub username (--github); it draws that account's contribution calendar")

W, H, TOP = 1700, 1160, 22  # the hero canvas; text is laid out in a 1700 x 1100 box moved down by TOP
FPS, LOOP = 20, 8.0
# Per theme. A banner much heavier than the profile's others (80-280 KB) shows seconds after its link buttons, so
# the flipbook takes the best qualities that keep it under TARGET; MAX_BYTES is the 3 MB limit's margin.
TARGET, MAX_BYTES = 780_000, 2_950_000
# WebP qualities, best first: the first frame, the patches that stay up, and the patches seen only for a moment
# (flipbook.BRIEF frames), where the motion hides the encoding.
QUALITIES = ((85, 85, 55), (85, 85, 50), (85, 85, 45), (85, 82, 40), (82, 80, 35), (80, 75, 30))
# A busy year moves more than TARGET holds even at the lowest qualities. Then, in turn: a picture every other frame
# (10 fps), and frames drawn at 0.75x and 0.6x the screen's pixels (scaled up by the browser).
LEVELS = ((1, 1.0), (2, 1.0), (2, 0.75), (2, 0.6))  # (frames per picture, resolution)
# The dark city's glow fades in steps smaller than flipbook.THRESHOLD: a patch is also due where the picture is this
# far off on average, or faint blocks of an old glow stay behind.
DRIFT = {"dark": 1.25}

BSD = NP.font("BigShouldersDisplay", "BigShouldersDisplay[wght].ttf")
GEIST = NP.font("Geist", "Geist[wght].ttf")
MONO = NP.font("GeistMono", "GeistMono[wght].ttf")
FAMILY = {BSD: "BSD", GEIST: "Geist", MONO: "GeistMono"}

THEMES = {
    "dark": {"bg": "#0d1117", "ink": "#e6edf3", "muted": "#9198a1", "accent": "#3fb950"},
    "light": {"bg": "#ffffff", "ink": "#1f2328", "muted": "#59636e", "accent": "#1a7f37"},
}

# The original's type, in canvas px: handle in Geist Mono 500 at 40, name in Big Shoulders Display 300 at 212
# (uppercase, two lines 190 apart), role in Geist 400 at 46 (lines 58 apart), "before" in Geist 400 at 40 muted.
TEXT_X, NAME_X = 80, 72
TEXT_W = 960  # the widest the name and the role may run (the original's "before" line was 955)
HANDLE_Y = 96
NAME_SIZE, NAME_TRACK, NAME_STEP = 212, 3.0, 190 / 212
NAME_MIN = 120
ROLE_SIZE, ROLE_STEP, BEFORE_RATIO = 46, 58 / 46, 40 / 46
LAST_Y = 712  # the text block's last baseline stays above this, clear of the floor (the original's was 700)
TOTAL_Y = 980  # the total's baseline, bottom right (its caption runs below it, level with the legend at the left)
# On a phone the banner is shown at ~0.18x: there the role is set larger (in the role and "before" lines'
# space), the "before" line and the fetch date make way, the handle grows, and the totals' caption grows onto
# two lines (one long line would run into the sweep's date label under the front of the floor).
PHONE = 420
PHONE_ROLE_MAX, PHONE_HANDLE, PHONE_CAPTION, PHONE_CAPTION_STEP = 66, 52, 56, 50
# The banner shows the canvas from a little above its first ink to just below its last (the frames' over the whole
# loop, and the vector text's), a little smaller than the original's, so the city and a row of link buttons fit
# above the fold on a laptop (1440 x 900).
SCALE = 0.92
PAD_TOP, PAD_DESK, PAD_PHONE = 24, 16, 18  # canvas px above the first ink, and below the last on a desktop and a phone
# The frames are drawn at the size they are shown at on a 2x screen in GitHub's 846 px README column, one frame pixel
# to one screen pixel (and the banner's viewBox is set so they line up): more pixels would only be scaled away by
# the browser, a fraction of a pixel off would blur the towers' fine hatching.
VW = round(W / SCALE)  # the viewBox's width
PX = 2 * 846 / VW  # frame pixels per canvas unit (0.92)


def size(res=1.0):
    """(w, h): the frames' pixels."""
    return math.ceil(W * PX * res), math.ceil(H * PX * res)


def fmt(v):
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def face(text, font):
    """The font, or the text folded to ASCII when the font lacks a letter."""
    return text if not missing(font, text) else NP.fold(text)


def run(text, font, weight, size, x, y, fill, align="left", tracking=0.0, view="both"):
    text = face(text, font)
    w = measure(font, text, size, tracking, {"wght": weight})
    x0 = x if align == "left" else x - w
    top = 0.98 if font == BSD else 0.92  # accented capitals reach this high
    return {"text": text, "font": font, "family": FAMILY[font], "weight": weight, "size": size, "x": x, "y": y,
            "align": align, "tracking": tracking, "fill": fill, "view": view,
            "box": [x0, y - top * size, x0 + w, y + 0.24 * size]}


def balanced(text, font, size, weight, width):
    """Word wrap with the fewest lines, each as even as possible (no lonely last word)."""
    var = {"wght": weight}
    rows = wrap(font, text, size, width, variations=var)
    if len(rows) > 1:
        lo, hi = width * 0.4, width
        for _ in range(14):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if len(wrap(font, text, size, mid, variations=var)) <= len(rows) else (mid, hi)
        rows = wrap(font, text, size, hi, variations=var)
    return rows


def name_rows():
    rows = [r.upper() for r in NP.split_two(NAME)]
    rows = [face(r, BSD) for r in rows]
    size = min([NAME_SIZE] + [NAME_SIZE * TEXT_W / measure(BSD, r, NAME_SIZE, NAME_TRACK, {"wght": 300}) for r in rows])
    return rows, size


def text_block(handle, rows, size, role_size, max_role_lines=None):
    """The desktop block from the top: handle, name, role, before. Returns (runs, last baseline)."""
    out = [run(handle, MONO, 500, min(40, 40 * TEXT_W / measure(MONO, handle, 40, 0, {"wght": 500})),
               TEXT_X, HANDLE_Y, "accent", view="dk")]
    y = HANDLE_Y + 40 + 0.8 * size  # Big Shoulders' capitals are 0.8 em tall
    for i, r in enumerate(rows):
        out.append(run(r, BSD, 300, size, NAME_X, y + i * NAME_STEP * size, "ink", tracking=NAME_TRACK * size / NAME_SIZE))
    y += (len(rows) - 1) * NAME_STEP * size
    before_size = role_size * BEFORE_RATIO
    if ROLE:
        lines = balanced(ROLE, GEIST, role_size, 400, TEXT_W)
        if max_role_lines and len(lines) > max_role_lines:
            lines = lines[:max_role_lines]
            lines[-1] = lines[-1].rstrip(",;:. ") + "…"
        y += 38 + role_size
        for i, ln in enumerate(lines):
            out.append(run(ln, GEIST, 400, role_size, TEXT_X, y + i * ROLE_STEP * role_size, "ink", view="dk"))
        y += (len(lines) - 1) * ROLE_STEP * role_size
        gap = 62 * role_size / ROLE_SIZE
    else:
        gap = 38 + role_size
    if BEFORE and max_role_lines != 0:
        y += gap
        lines = balanced(BEFORE, GEIST, before_size, 400, TEXT_W)
        for i, ln in enumerate(lines):
            out.append(run(ln, GEIST, 400, before_size, TEXT_X, y + i * 1.3 * before_size, "muted", view="dk"))
        y += (len(lines) - 1) * 1.3 * before_size
    return out, y


def layout(cal):
    """Every line of vector text, desktop and phone, in content coordinates (baseline y)."""
    handle = "@" + cal["user"]
    rows, s0 = name_rows()
    tries = [(s, ROLE_SIZE, None) for s in np.arange(s0, max(NAME_MIN, 0.7 * s0) - 0.01, -4)] or [(s0, ROLE_SIZE, None)]
    s1 = tries[-1][0]
    tries += [(s1, r, None) for r in (44, 42, 40, 38)]
    tries += [(s1, 38, n) for n in (4, 3, 2, 1)]
    for s, rs, cap in tries:
        runs, last = text_block(handle, rows, float(s), rs, cap)
        if last <= LAST_Y:
            break
    name_size = float(s)

    # Phone: the role (or the "before" line when there is no role) alone, as large as fits in the same space.
    text = ROLE or BEFORE
    if text:
        first = next(r for r in runs if r["view"] == "dk" and r["font"] == GEIST)
        top = first["y"] - 0.71 * first["size"]
        bottom = max(last, LAST_Y)
        for ps in range(PHONE_ROLE_MAX, int(first["size"]) - 1, -2):
            lines = balanced(text, GEIST, ps, 400, TEXT_W)
            if top + 0.71 * ps + (len(lines) - 1) * ROLE_STEP * ps <= bottom:
                break
        y0 = top + 0.71 * ps
        fill = "ink" if ROLE else "muted"
        runs += [run(ln, GEIST, 400, ps, TEXT_X, y0 + i * ROLE_STEP * ps, fill, view="ph") for i, ln in enumerate(lines)]
    ph = min(PHONE_HANDLE, PHONE_HANDLE * TEXT_W / measure(MONO, handle, PHONE_HANDLE, 0, {"wght": 500}))
    runs.append(run(handle, MONO, 500, ph, TEXT_X, HANDLE_Y, "accent", view="ph"))

    # The real total, bottom right.
    unit = "contribution" if cal["total"] == 1 else "contributions"
    runs.append(run(f"{cal['total']:,}", BSD, 300, 128, 1640, TOTAL_Y, "ink", align="right"))
    runs.append(run(f"{unit} in the last year", MONO, 400, 40, 1640, TOTAL_Y + 50, "ink", align="right", view="dk"))
    runs.append(run(f"fetched {date_label(cal['fetched'])}", MONO, 400, 38, 1640, TOTAL_Y + 96, "muted", align="right",
                    view="dk"))
    for i, ln in enumerate((unit, "in the last year")):
        runs.append(run(ln, MONO, 400, PHONE_CAPTION, 1640, TOTAL_Y + 54 + i * PHONE_CAPTION_STEP, "ink", align="right",
                        view="ph"))
    return runs, name_size


MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def date_label(iso, year=True):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]}" + (f" {d.year}" if year else "")


# ---------------------------------------------------------------- steps

def digest(*parts):
    h = hashlib.sha256()
    for p in parts:
        if isinstance(p, str) and os.path.isfile(p):
            with open(p, "rb") as fh:
                h.update(fh.read())
        else:
            h.update(json.dumps(p, sort_keys=True).encode())
    return h.hexdigest()[:16]


def render(cal, runs, res=1.0):
    """The frames of both themes, unless the ones in the cache were made from the same inputs."""
    halo = [{k: r[k] for k in ("text", "family", "weight", "size", "x", "y", "align", "tracking")}
            for r in runs if r["view"] in ("both", "dk")]
    keep = [[round(v, 1) for v in r["box"]] for r in runs]
    hero = {"data": cal, "layout": {"halo": halo, "keep": keep}, "scale": PX * res, "size": size(res)}
    key = digest(hero, *(os.path.join(HERE, f) for f in ("hero.js", "index.html", "render.mjs")))
    out = os.path.join(CACHE, "frames" if res == 1 else f"frames-{res:g}")
    stamp = os.path.join(out, "key")
    if os.path.exists(stamp) and open(stamp).read() == key:
        return out
    os.makedirs(out, exist_ok=True)
    src = os.path.join(out, "hero.json")
    with open(src, "w", encoding="utf8") as fh:
        json.dump(hero, fh)
    t = time.time()
    subprocess.run(["node", os.path.join(HERE, "render.mjs"), src, out, "dark,light"], check=True, cwd=HERE)
    print(f"rendered 2 x {int(FPS * LOOP)} frames in {time.time() - t:.0f}s")
    with open(stamp, "w") as fh:
        fh.write(key)
    return out


def flipbook(theme, cal, runs, folder, size_of):
    """(images, patches, meta): the first frame and the patches, at the best qualities whose banner fits TARGET
    (at the first of LEVELS where one does)."""
    key = digest(open(os.path.join(folder, "key")).read(), theme, size_of([], [], *LEVELS[0]), QUALITIES, LEVELS,
                 TARGET, DRIFT, *(os.path.join(HERE, f) for f in ("build.py", "flipbook.py")))
    enc = os.path.join(CACHE, f"enc-{theme}")
    stamp = os.path.join(enc, "key")
    if os.path.exists(stamp) and open(stamp).read() == key:
        meta = json.load(open(os.path.join(enc, "meta.json")))
        images = [open(os.path.join(enc, f"{i:04d}.webp"), "rb").read() for i in range(len(meta["patches"]) + 1)]
        return images, meta["patches"], meta
    t = time.time()
    for step, res in LEVELS:
        src = os.path.join(folder if res == 1 else render(cal, runs, res), theme)
        patches = FB.plan(src, int(FPS * LOOP), step, DRIFT.get(theme))
        tried = {}

        def fits(q):
            if q not in tried:
                images = FB.encode(src, patches, dict(zip(("first", "lasting", "brief"), q)))
                tried[q] = images, size_of(images, patches, step, res)
            return tried[q][1] <= TARGET

        # The best qualities that fit; when even the lowest don't, the next level.
        q = next(q for q in QUALITIES if fits(q)) if fits(QUALITIES[0]) or fits(QUALITIES[-1]) else None
        if q:
            break
    else:
        q = QUALITIES[-1]
    images, nbytes = tried[q]
    if nbytes > MAX_BYTES:
        raise SystemExit(f"skyline: {theme}.svg is {nbytes / 1e6:.1f} MB even at WebP q{q}, over the 3 MB limit")
    patches = [{k: p[k] for k in ("k", "box", "off", "kind", "rects") if k in p} for p in patches]
    meta = {"q": q, "step": step, "res": res, "patches": patches}
    print(f"{theme}: first frame + {len(patches)} patches, WebP q{'/'.join(map(str, q))} at {FPS // step} fps, "
          f"{' x '.join(map(str, size(res)))}: {sum(map(len, images)) / 1024:.0f} KB in {time.time() - t:.0f}s"
          + ("" if nbytes <= TARGET else f" (over the {TARGET // 1000} KB target)"))
    shutil.rmtree(enc, ignore_errors=True)
    os.makedirs(enc)
    for i, data in enumerate(images):
        with open(os.path.join(enc, f"{i:04d}.webp"), "wb") as fh:
            fh.write(data)
    json.dump(meta, open(os.path.join(enc, "meta.json"), "w"))
    with open(stamp, "w") as fh:
        fh.write(key)
    return images, patches, meta


# ---------------------------------------------------------------- the banner

PATH = re.compile(r"[MLHVQCZ]|-?[\d.]+")
ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "C": 6, "Z": 0}


def relative(d):
    """An outline (absolute M L H V Q C Z, as nptext writes it) in relative commands, to 0.1 canvas px (0.05 px on
    screen): 40% fewer bytes. The points are rounded first and the steps taken between rounded points, so no error
    adds up along the outline."""
    toks = PATH.findall(d)
    out, prev, i = [], "", 0
    cx = cy = sx = sy = 0
    while i < len(toks):
        cmd = toks[i]
        i += 1
        if cmd == "Z":
            out.append("z")
            cx, cy, prev = sx, sy, "z"
            continue
        n = ARGS[cmd]
        while i < len(toks) and not toks[i].isalpha():
            v = [round(float(t) * 10) for t in toks[i:i + n]]
            i += n
            if cmd == "H":
                rel, cx = [v[0] - cx], v[0]
            elif cmd == "V":
                rel, cy = [v[0] - cy], v[0]
            else:
                rel = [a - (cx if j % 2 == 0 else cy) for j, a in enumerate(v)]
                cx, cy = v[-2], v[-1]
            if cmd == "M":
                sx, sy = cx, cy
            s = last = ""
            for a in rel:
                t = str(a // 10) if a % 10 == 0 else f"{a / 10:.1f}"
                t = t.replace("0.", ".", 1) if -10 < a < 10 else t  # .5, -.5
                s += t if not s or t[0] == "-" or (t[0] == "." and "." in last) else " " + t
                last = t
            c = cmd.lower()
            out.append((c if c != prev or c == "m" else "" if s[0] == "-" else " ") + s)
            prev = "l" if c == "m" else c
            cmd, n = ("L", 2) if cmd == "M" else (cmd, n)
    return "".join(out)


def paths(runs, colours):
    out = []
    for r in runs:
        d, w, _, _ = text_path(r["font"], r["text"], r["size"], r["tracking"], {"wght": r["weight"]})
        if d:
            out.append(f'<path fill="{colours[r["fill"]]}" transform="translate({fmt(r["box"][0])} {fmt(r["y"])})" '
                       f'd="{relative(d)}"/>')
    return "".join(out)


CURSOR = {"wght": 500}, 38  # the sweep cursor's date and count: Geist Mono 500 at 38, as hero.js set them


def cursor_runs(marks):
    """[(from frame, to frame, mark)]: the sweep cursor (hero.js's cursor(), one per frame), where it holds still."""
    out = []
    for k, m in enumerate(marks):
        if m:
            m = {**m, "alpha": round(m["alpha"], 2)}
        if out and out[-1][2] == m:
            out[-1][1] = k + 1
        else:
            out.append([k, k + 1, m])
    return [r for r in out if r[2]]


def cursor_rows(marks):
    """[(top, bottom)]: the canvas rows the sweep cursor draws on, over the loop."""
    var, size = CURSOR
    ink, rows = {}, []
    for m in filter(None, marks):
        if m["text"] not in ink:
            ink[m["text"]] = ink_rows({"font": MONO, "text": m["text"], "size": size, "tracking": 0,
                                       "weight": var["wght"], "y": 0})
        t, b = ink[m["text"]]
        rows += [(t + m["y"], b + m["y"]), (TOP + m["tick"][1], TOP + m["tick"][2])]
    return rows


def cursor_marks(theme, marks, anim):
    """(defs, marks): the sweep cursor as vector glyphs over the flipbook, each glyph outlined once in <defs> and
    placed with <use>; a picture of it changed almost every frame and was a fifth of the flipbook's bytes."""
    var, size = CURSOR
    runs = cursor_runs(marks)
    chars = sorted({ch for _, _, m in runs for ch in m["text"] if not ch.isspace()})
    names = [c for c in "abcdeghijklmnopqrsuvwxyzABCDEGHIJKLMNOPQRSUVWXYZ"] + [f"g{i}" for i in range(len(chars))]
    ids = dict(zip(chars, names))  # one letter each (f, F and t are the first frame, its pattern and the tick)
    defs = "".join(f'<path id="{ids[ch]}" d="{relative(text_path(MONO, ch, size, 0, var)[0])}"/>' for ch in chars)
    if runs:
        defs += f'<path id="t" d="M0 0v24" fill="none" stroke="{THEMES[theme]["accent"]}" stroke-width="2"/>'
    out = []
    for k0, k1, m in runs:
        text = m["text"]
        x0 = m["x"] - measure(MONO, text, size, 0, var) if m["align"] == "right" else m["x"]
        at = lambda i: measure(MONO, text[:i], size, 0, var) if i else 0
        inner = (f'<use href="#t" x="{fmt(m["tick"][0] - x0)}" y="{fmt(m["tick"][1] - m["y"])}"/>'
                 + "".join(f'<use href="#{ids[ch]}"' + (f' x="{fmt(at(i))}"' if i else "") + "/>"
                           for i, ch in enumerate(text) if ch in ids))
        if m["alpha"] < 1:
            inner = f'<g opacity="{m["alpha"]:g}">{inner}</g>'
        out.append(f'<g class="p" style="animation-name:{anim(k0, k1)}" '
                   f'transform="translate({fmt(x0)} {fmt(m["y"])})">{inner}</g>')
    return defs, f'<g fill="{THEMES[theme]["ink"]}">{"".join(out)}</g>' if out else ""


def label(cal):
    parts = [f"{NAME} (@{cal['user']})."]
    if ROLE:
        parts.append(ROLE.rstrip(".") + ".")
    if BEFORE:
        parts.append(BEFORE.rstrip(".") + ".")
    days = f"{cal['total']:,} contribution{'s' if cal['total'] != 1 else ''}"
    parts.append(f"Their GitHub contributions in the last year drawn as a city, one column per day: {days}")
    b = cal["busiest"]
    if b:
        parts[-1] += f", busiest day {date_label(b['date'])} with {b['count']}"
    parts[-1] += "."
    return " ".join(parts)


def pct(frame):
    return f"{min(100.0, frame / (FPS * LOOP) * 100):.2f}".rstrip("0").rstrip(".")


def frame_rows(folder, theme):
    """(top, bottom): the first and last canvas rows that the frames draw on, over the whole loop."""
    cache = os.path.join(folder, f"rows-{theme}.json")
    key = open(os.path.join(folder, "key")).read()
    if os.path.exists(cache):
        got = json.load(open(cache))
        if got["key"] == key:
            return got["rows"]
    bg = np.array([int(THEMES[theme]["bg"][i:i + 2], 16) for i in (1, 3, 5)], np.int16)

    def one(k):
        return (np.abs(FB.frame(os.path.join(folder, theme), k).astype(np.int16) - bg).max(axis=2) > 8).any(axis=1)

    with ThreadPoolExecutor(os.cpu_count() or 4) as pool:
        on = np.logical_or.reduce(list(pool.map(one, range(int(FPS * LOOP)))))
    ys = np.nonzero(on)[0] / PX  # frame pixels to canvas rows
    rows = [math.floor(ys[0]), math.ceil(ys[-1] + 1 / PX)] if len(ys) else [TOP, TOP]
    json.dump({"key": key, "rows": rows}, open(cache, "w"))
    return rows


def ink_rows(r):
    """(top, bottom) of a vector run's ink, in canvas rows (from its outline's points)."""
    d = text_path(r["font"], r["text"], r["size"], r["tracking"], {"wght": r["weight"]})[0]
    ys, cmd, i = [], "", 0
    for tok in re.findall(r"[A-Za-z]|-?[\d.]+", d):
        if tok.isalpha():
            cmd, i = tok, 0
            continue
        if cmd == "V" or (cmd in "MLQC" and i % 2):
            ys.append(float(tok))
        i += 1
    return (TOP + r["y"] + min(ys), TOP + r["y"] + max(ys)) if ys else (TOP + r["y"], TOP + r["y"])


def crop(runs, folder):
    """(y0, y1): the canvas rows the banner shows, the same in both themes: from a little above the first ink to
    just below the last, on a desktop and on a phone (each shows its own lines)."""
    mark = marks(folder)
    rows = ([frame_rows(folder, theme) for theme in THEMES] + cursor_rows(mark["cursor"])
            + [ink_rows(r) for r, _ in label_runs(mark["labels"])])
    ink = {r["view"]: [] for r in runs}
    for r in runs:
        ink[r["view"]].append(ink_rows(r))
    top = min([t for t, _ in rows] + [t for v in ink.values() for t, _ in v])
    bottom = {v: max([b for _, b in rows] + [b for _, b in ink.get("both", []) + ink.get(v, [])]) for v in ("dk", "ph")}
    y1 = max(bottom["dk"] + PAD_DESK, bottom["ph"] + PAD_PHONE)
    return max(0, math.floor(top - PAD_TOP)), min(H, math.ceil(y1))


def marks(folder):
    """{"cursor": the sweep cursor of each frame, "labels": the busiest day's label and the legend's last line}, from
    hero.js (the same in both themes)."""
    return json.load(open(os.path.join(folder, "dark", "marks.json")))


def label_runs(labels):
    """The labels' text as vector runs, each with its fade."""
    out = [(run(labels["legend"]["text"], MONO, 400, 38, labels["legend"]["x"], labels["legend"]["y"], "muted"),
            labels["legend"]["fade"])]
    b = labels.get("busiest")
    if b:
        out += [(run(b["rest"]["text"], MONO, 400, 38, b["rest"]["x"], b["rest"]["y"], "muted"), b["fade"]),
                (run(b["num"]["text"], MONO, 500, 38, b["num"]["x"], b["num"]["y"], "ink"), b["fade"])]
    return out


def label_marks(theme, labels, css):
    """The labels as vector text and lines, faded in and out by CSS as hero.js faded them."""
    c = THEMES[theme]
    fades = {}
    for r, stops in label_runs(labels):
        fades.setdefault(json.dumps(stops), []).append(paths([r], c))
    b = labels.get("busiest")
    if b and (b["ring"] or b["lead"]):
        line = f'fill="none" stroke="{c["ink"]}" stroke-opacity=".75" stroke-width="1.5"'
        if b["ring"]:
            x, y, radius = b["ring"]
            fades[json.dumps(b["fade"])].insert(0, f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="{radius}" {line}/>')
        if b["lead"]:
            (x0, y0), (_, y1), (x1, _) = b["lead"]
            fades[json.dumps(b["fade"])].insert(0, f'<path d="M{fmt(x0)} {fmt(y0)}V{fmt(y1)}H{fmt(x1)}" {line}/>')
    out = []
    for i, (stops, parts) in enumerate(fades.items()):
        css.append(f"@keyframes l{i}{{" + "".join(f"{pct(t * FPS)}%{{opacity:{a:g}}}" for t, a in json.loads(stops)) + "}")
        out.append(f'<g class="q" style="animation-name:l{i}">{"".join(parts)}</g>')
    return "".join(out)


def banner(theme, runs, cal, images, patches, rows, mark, step=1, res=1.0):
    c = THEMES[theme]
    lab = NP.esc(label(cal))
    both = [r for r in runs if r["view"] == "both"]
    dk = [r for r in runs if r["view"] == "dk"]
    ph = [r for r in runs if r["view"] == "ph"]
    # Each patch shows from its frame until later patches have covered it (a quarter frame more, so no gap
    # can open between the two) or the loop ends. With reduced motion only the first frame shows. (No keyframe at
    # 0%: the opacity:0 in the style holds until the first one.)
    keys, css = {}, []

    def anim(on, off):
        span = (pct(on), pct(off))
        if span not in keys:
            keys[span] = f"a{len(keys)}"
            css.append(f"@keyframes {keys[span]}{{{span[0]}%{{opacity:1}}"
                       + (f"{span[1]}%{{opacity:0}}}}" if float(span[1]) < 100 else "100%{opacity:1}}"))
        return keys[span]

    defs, cur = cursor_marks(theme, [mark["cursor"][k - k % step] for k in range(len(mark["cursor"]))], anim)
    cur += label_marks(theme, mark["labels"], css)
    # The flipbook is drawn in the frames' pixels, scaled up to the canvas.
    w, h = size(res)
    b64 = lambda data: base64.b64encode(data).decode("ascii")
    imgs = [f'<g class="b" transform="scale({1 / (PX * res):.8g})">']
    if images:
        imgs.append(f'<image id="f" width="{w}" height="{h}" href="data:image/webp;base64,{b64(images[0])}"/>')
    for p, data in zip(patches, images[1:]):
        a = anim(p["k"], p["off"] + 0.25)
        if p["kind"] == "first":  # where the picture is the first frame's again: the first frame, as a pattern
            d, at = "", (0, 0)
            for x0, y0, x1, y1 in p["rects"]:
                d += (f"m{x0 - at[0]} {y0 - at[1]}" if d else f"M{x0} {y0}") + f"h{x1 - x0}v{y1 - y0}h{x0 - x1}z"
                at = (x0, y0)
            imgs.append(f'<path style="animation-name:{a}" fill="url(#F)" d="{d}"/>')
            continue
        x0, y0, x1, y1 = p["box"]
        imgs.append(f'<image style="animation-name:{a}" x="{x0}" y="{y0}" width="{x1 - x0}" '
                    f'height="{y1 - y0}" href="data:image/webp;base64,{b64(data)}"/>')
    imgs.append("</g>")
    if any(p["kind"] == "first" for p in patches):
        defs += f'<pattern id="F" patternUnits="userSpaceOnUse" width="{w}" height="{h}"><use href="#f"/></pattern>'
    # .p: the cursor's marks; .b>*+*: the flipbook's patches (all but its first frame); .q: the labels' fades.
    style = (
        f".p,.b>*+*{{opacity:0;animation-duration:{LOOP:g}s;animation-timing-function:step-end;"
        "animation-iteration-count:infinite}"
        f".q{{animation:{LOOP:g}s linear infinite}}"
        + "".join(css)
        + ".ph{visibility:hidden}"
        f"@media (max-width:{PHONE}px){{.dk{{visibility:hidden}}.ph{{visibility:visible}}}}"
        "@media (prefers-reduced-motion:reduce){.p,.b>*+*,.q{animation:none}}"
    )
    # The phone's larger lines have no halo in the frames, so they carry a thin one of their own.
    halo = f'stroke="{c["bg"]}" stroke-width="7" stroke-linejoin="round" paint-order="stroke"'
    # The view starts on a whole frame pixel, so at 846 px on a 2x screen each one is a screen pixel.
    y0, y1 = rows
    vx, vy = -round((VW - W) / 2 * PX) / PX, round(y0 * PX) / PX
    vb = f"{vx:.6g} {vy:.6g} {VW} {y1 - y0}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W // 2}" height="{round(W / 2 * (y1 - y0) / VW)}" '
        f'viewBox="{vb}" role="img" aria-label="{lab}"><title>{lab}</title><style>{style}</style>'
        + (f"<defs>{defs}</defs>" if defs else "")
        + f'<rect x="{vx:.6g}" y="{vy:.6g}" width="{VW}" height="{y1 - y0}" fill="{c["bg"]}"/>'
        + "".join(imgs)
        + f'<g transform="translate(0 {TOP})">'
        + cur
        + paths(both, c)
        + f'<g class="dk">{paths(dk, c)}</g>'
        + f'<g class="ph" {halo}>{paths(ph, c)}</g>'
        + "</g></svg>\n"
    )


# ---------------------------------------------------------------- link buttons

# Outlined pills under the city: a small square in GitHub's green, the label in Geist Mono 500 and a muted
# north-east arrow. Drawn 72 units tall and shown at half size (36 px), as in the original's README; no side
# margin, so the README's one space is the whole gap, as in the original.
CHIP = {
    "dark": {"frame": "#30363d", "dot": "#39d353", "ink": "#e6edf3", "muted": "#9198a1"},
    "light": {"frame": "#d1d9e0", "dot": "#2da44e", "ink": "#1f2328", "muted": "#59636e"},
}
CHIP_H, CHIP_SIZE, CHIP_MIN = 72, 30, 26
CHIP_TEXT_MAX = 2 * 300 - 124  # 300 px shown, less the pill's padding, square and arrow


def chip_label(label):
    """(text, size): the label at 30, down to 26 if it is long, then cut with an ellipsis."""
    var = {"wght": 500}
    text, dropped = "", False
    for ch in " ".join(label.split()):
        sub = ch if not missing(MONO, ch) else "".join(c for c in NP.fold(ch) if not missing(MONO, c))
        dropped |= not sub
        text += sub
    if dropped:
        text = text.rstrip(" -–—:;,|·/")
    text = " ".join(text.split()) or "?"
    w = measure(MONO, text, CHIP_SIZE, 0, var)
    if w <= CHIP_TEXT_MAX:
        return text, CHIP_SIZE
    size = max(CHIP_MIN, CHIP_SIZE * CHIP_TEXT_MAX / w)
    if measure(MONO, text, size, 0, var) <= CHIP_TEXT_MAX + 0.01:
        return text, size
    base = text
    while measure(MONO, base + "…", size, 0, var) > CHIP_TEXT_MAX and len(base) > 1:
        base = base[:-1].rstrip()
    head = base.rsplit(" ", 1)[0].rstrip(",;:-–— ")
    return (head if " " in base and len(head) >= 0.6 * len(base) else base) + "…", size


def chip_svg(theme, label):
    c = CHIP[theme]
    text, size = chip_label(label)
    d, tw, _, _ = text_path(MONO, text, size, 0, {"wght": 500})
    w = int(28 + 16 + 16 + tw + 18 + 18 + 28)
    h = CHIP_H
    ax, ay, s = 28 + 16 + 16 + tw + 18, h / 2 - 8, 16
    lab = NP.esc(label)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(w / 2)}" height="{h // 2}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="{lab}"><title>{lab}</title>'
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="{(h - 2) / 2:g}" fill="none" stroke="{c["frame"]}" stroke-width="2"/>'
        f'<rect x="28" y="{h / 2 - 8:g}" width="16" height="16" rx="3" fill="{c["dot"]}"/>'
        f'<path fill="{c["ink"]}" transform="translate(60 {h / 2 + 10.5 * size / CHIP_SIZE:.2f})" d="{d}"/>'
        f'<path d="M{ax:.1f} {ay + s:.1f} L{ax + s:.1f} {ay:.1f} M{ax + 5:.1f} {ay:.1f} H{ax + s:.1f} V{ay + s - 5:.1f}" '
        f'fill="none" stroke="{c["muted"]}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>\n'
    )


def main():
    t0 = time.time()
    cal = calendar(CFG["github"], CACHE)
    runs, name_size = layout(cal)
    folder = render(cal, runs)
    rows = crop(runs, folder)
    mark = marks(folder)
    for theme in THEMES:
        def size_of(images, patches, step, res):
            return len(banner(theme, runs, cal, images, patches, rows, mark, step, res).encode())
        images, patches, meta = flipbook(theme, cal, runs, folder, size_of)
        svg = banner(theme, runs, cal, images, patches, rows, mark, meta["step"], meta["res"])
        NP.write(theme, svg)
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, chip_svg(theme, link["label"]))
        print(f"{theme}: {len(svg) / 1024:.0f} KB (WebP q{'/'.join(map(str, meta['q']))}, "
              f"{len(patches)} patches)")
    print(f"@{cal['user']}: {cal['total']:,} contributions, busiest {cal['busiest'] and cal['busiest']['date']}; "
          f"name at {name_size:.0f} px; done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
