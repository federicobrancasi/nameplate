#!/usr/bin/env python3
"""Skyline: a person's real GitHub contribution calendar for the last year, drawn as a city.

    node bin/nameplate.mjs build --name "Ada Lovelace" --github octocat --designs skyline

Steps (intermediates in $NAMEPLATE_CACHE; a step is skipped when its inputs haven't changed):
  1. contributions.py  the calendar, from the public page https://github.com/users/<github>/contributions
                       (no token), cached for the day
  2. this file         the name, role and totals laid out as vector text (nptext), in the original's places
  3. render.mjs        160 frames per theme of the city, drawn on a 2D canvas in headless Chrome (hero.js); a
                       soft halo in the page colour sits under the text so it reads over a busy year
  4. flipbook.py       the loop as a flipbook: the first frame, then small WebP patches of only what changes,
                       switched by CSS step-end animations (one big animated WebP plays in slow motion in Safari)
  5. this file         one SVG per theme, under the size limit, with the vector text on top, cut to the rows that
                       show something and shown a little smaller than the original (SCALE)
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
MAX_BYTES = 2_950_000  # per theme, under the 3 MB limit
QUALITIES = (80, 70, 60, 50, 40, 32)  # WebP quality, best first (the original was encoded at 80)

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


def render(cal, runs):
    """The frames of both themes, unless the ones in the cache were made from the same inputs."""
    halo = [{k: r[k] for k in ("text", "family", "weight", "size", "x", "y", "align", "tracking")}
            for r in runs if r["view"] in ("both", "dk")]
    keep = [[round(v, 1) for v in r["box"]] for r in runs]
    hero = {"data": cal, "layout": {"halo": halo, "keep": keep}}
    key = digest(hero, *(os.path.join(HERE, f) for f in ("hero.js", "index.html", "render.mjs")))
    out = os.path.join(CACHE, "frames")
    stamp = os.path.join(out, "key")
    if os.path.exists(stamp) and open(stamp).read() == key:
        return out
    os.makedirs(out, exist_ok=True)
    src = os.path.join(CACHE, "hero.json")
    with open(src, "w", encoding="utf8") as fh:
        json.dump(hero, fh)
    t = time.time()
    subprocess.run(["node", os.path.join(HERE, "render.mjs"), src, out, "dark,light"], check=True, cwd=HERE)
    print(f"rendered 2 x {int(FPS * LOOP)} frames in {time.time() - t:.0f}s")
    with open(stamp, "w") as fh:
        fh.write(key)
    return out


def flipbook(theme, folder, size_of):
    """(images, patches, meta): the first frame and the patches, at the best quality whose banner fits MAX_BYTES."""
    key = digest(open(os.path.join(folder, "key")).read(), theme, size_of([], []), QUALITIES,
                 *(os.path.join(HERE, f) for f in ("build.py", "flipbook.py")))
    enc = os.path.join(CACHE, f"enc-{theme}")
    stamp = os.path.join(enc, "key")
    if os.path.exists(stamp) and open(stamp).read() == key:
        meta = json.load(open(os.path.join(enc, "meta.json")))
        images = [open(os.path.join(enc, f"{i:04d}.webp"), "rb").read() for i in range(len(meta["patches"]) + 1)]
        return images, meta["patches"], meta
    t = time.time()
    n = int(FPS * LOOP)
    src = os.path.join(folder, theme)
    for scale in (1.0, 0.85, 0.7):
        patches = [p for p in FB.plan(src, n, scale) if p["off"] > p["k"]]
        for q in QUALITIES:
            images = FB.encode(src, patches, q, n, scale)
            if size_of(images, patches) <= MAX_BYTES:
                break
        else:
            continue
        break
    meta = {"q": q, "scale": scale, "patches": patches}
    print(f"{theme}: first frame + {len(patches)} patches, WebP q{q}" + (f" at {scale:g}x" if scale != 1 else "")
          + f": {sum(map(len, images)) / 1024:.0f} KB in {time.time() - t:.0f}s")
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

def paths(runs, colours):
    out = []
    for r in runs:
        d, w, _, _ = text_path(r["font"], r["text"], r["size"], r["tracking"], {"wght": r["weight"]})
        if d:
            out.append(f'<path fill="{colours[r["fill"]]}" transform="translate({fmt(r["box"][0])} {fmt(r["y"])})" d="{d}"/>')
    return "".join(out)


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
    return f"{min(100.0, frame / (FPS * LOOP) * 100):.3f}".rstrip("0").rstrip(".")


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
    ys = np.nonzero(on)[0]
    rows = [int(ys[0]), int(ys[-1]) + 1] if len(ys) else [TOP, TOP]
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
    rows = [frame_rows(folder, theme) for theme in THEMES]
    ink = {r["view"]: [] for r in runs}
    for r in runs:
        ink[r["view"]].append(ink_rows(r))
    top = min([t for t, _ in rows] + [t for v in ink.values() for t, _ in v])
    bottom = {v: max([b for _, b in rows] + [b for _, b in ink.get("both", []) + ink.get(v, [])]) for v in ("dk", "ph")}
    y1 = max(bottom["dk"] + PAD_DESK, bottom["ph"] + PAD_PHONE)
    return max(0, math.floor(top - PAD_TOP)), min(H, math.ceil(y1))


def banner(theme, runs, cal, images, patches, rows, scale=1.0):
    c = THEMES[theme]
    lab = NP.esc(label(cal))
    both = [r for r in runs if r["view"] == "both"]
    dk = [r for r in runs if r["view"] == "dk"]
    ph = [r for r in runs if r["view"] == "ph"]
    # Each patch shows from its frame until later patches have covered it (a quarter frame more, so no gap
    # can open between the two) or the loop ends. With reduced motion only the first frame shows.
    keys, css, imgs = {}, [], []
    b64 = lambda data: base64.b64encode(data).decode("ascii")
    if images:
        imgs.append(f'<image width="{W}" height="{H}" href="data:image/webp;base64,{b64(images[0])}"/>')
    for p, data in zip(patches, images[1:]):
        span = (pct(p["k"]), pct(p["off"] + 0.25))
        if span not in keys:
            keys[span] = f"a{len(keys)}"
            on, off = span
            css.append(f"@keyframes {keys[span]}{{0%{{opacity:0}}{on}%{{opacity:1}}"
                       + (f"{off}%{{opacity:0}}}}" if float(off) < 100 else "100%{opacity:1}}"))
        x0, y0, x1, y1 = (v / scale for v in p["box"])
        imgs.append(f'<image class="p" style="animation-name:{keys[span]}" x="{fmt(x0)}" y="{fmt(y0)}" '
                    f'width="{fmt(x1 - x0)}" height="{fmt(y1 - y0)}" href="data:image/webp;base64,{b64(data)}"/>')
    style = (
        f".p{{opacity:0;animation-duration:{LOOP:g}s;animation-timing-function:step-end;animation-iteration-count:infinite}}"
        + "".join(css)
        + ".ph{visibility:hidden}"
        f"@media (max-width:{PHONE}px){{.dk{{visibility:hidden}}.ph{{visibility:visible}}}}"
        "@media (prefers-reduced-motion:reduce){.p{animation:none}}"
    )
    # The phone's larger lines have no halo in the frames, so they carry a thin one of their own.
    halo = f'stroke="{c["bg"]}" stroke-width="7" stroke-linejoin="round" paint-order="stroke"'
    y0, y1 = rows
    vw = round(W / SCALE)
    vx = (W - vw) / 2
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W // 2}" height="{round(W / 2 * (y1 - y0) / vw)}" '
        f'viewBox="{fmt(vx)} {y0} {vw} {y1 - y0}" role="img" aria-label="{lab}"><title>{lab}</title><style>{style}</style>'
        f'<rect x="{fmt(vx)}" y="{y0}" width="{vw}" height="{y1 - y0}" fill="{c["bg"]}"/>'
        + "".join(imgs)
        + f'<g transform="translate(0 {TOP})">'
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
    for theme in THEMES:
        def size_of(images, patches):
            return len(banner(theme, runs, cal, images, patches, rows).encode())
        images, patches, meta = flipbook(theme, folder, size_of)
        svg = banner(theme, runs, cal, images, patches, rows, meta["scale"])
        NP.write(theme, svg)
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, chip_svg(theme, link["label"]))
        print(f"{theme}: {len(svg) / 1024:.0f} KB (WebP q{meta['q']}, {meta['scale']:g}x, {len(patches)} patches)")
    print(f"@{cal['user']}: {cal['total']:,} contributions, busiest {cal['busiest'] and cal['busiest']['date']}; "
          f"name at {name_size:.0f} px; done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
