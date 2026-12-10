"""Link buttons as the original README set them: just the label, in Manrope at GitHub's 16 px body size and its
muted grey, in a 26 px row with the baseline at 19. The original's 28 px between labels is built into each
button's sides: 12 px + the README's ~4 px space + 12 px. The dark theme's lighter weight is tracked out to the
light theme's length, so a button is the same size in both themes.

Shared by murmuration, event-horizon, bait-ball and ink-bloom: keep the copies identical.
"""
import math

import nameplate as NP
from nptext import missing
from typeset import line, shape

FONT = NP.font("Manrope", "Manrope[wght].ttf")
SIZE, MIN_SIZE = 16, 14  # a long label shrinks this far before it is cut short
H, BASE = 26, 19
PAD = 12
MAX_W = 300
THEMES = {"light": {"muted": "#59636e", "text": 450}, "dark": {"muted": "#9198a1", "text": 400}}
REF = "light"
FALLBACK = {"github": "GitHub", "linkedin": "LinkedIn", "x": "X", "email": "Email", "website": "Website"}
ELLIPSIS = "…" if not missing(FONT, "…") else "..."


def drawable(label, kind):
    """The label as Manrope can draw it: letters it lacks fall back to plain Latin, anything else is dropped."""
    text = " ".join(label.split())
    if missing(FONT, text):
        text = NP.fold(text)
        gone = set(missing(FONT, text))
        text = " ".join("".join(c for c in text if c not in gone).split())
    return text or FALLBACK.get(kind, "Link")


def fit(f, text):
    """Size and text so the button stays within MAX_W: shrink a little, then cut short with an ellipsis."""
    room = MAX_W - 2 * PAD - 1
    adv = shape(f, text, SIZE)[1]
    if adv <= room:
        return SIZE, text
    size = max(MIN_SIZE, SIZE * room / adv)
    if shape(f, text, size)[1] <= room:
        return size, text

    def cut(n):
        return text[:n].rstrip(" ,.;:-–—|/·") + ELLIPSIS

    n = next((n for n in range(len(text) - 1, 0, -1) if shape(f, cut(n), size)[1] <= room), 0)
    if not n:
        return size, ELLIPSIS
    space = text.rfind(" ", 0, n + 1)  # end on a whole word when that keeps most of the room
    if space > 0 and shape(f, cut(space), size)[1] >= 0.75 * room:
        n = space
    return size, cut(n)


def button(theme, link, face_at):
    """One button. `face_at(wght)` returns the design's Manrope face (typeset.face) at that weight."""
    ref = face_at(THEMES[REF]["text"])
    size, text = fit(ref, drawable(link["label"], link["kind"]))
    adv = shape(ref, text, size)[1]
    f = face_at(THEMES[theme]["text"])
    glyphs, probe = shape(f, text, size)
    track = (adv - probe) / (len(glyphs) - 1) / size if theme != REF and len(glyphs) > 1 else 0.0
    w = math.ceil(adv + 2 * PAD)
    cap = ref["tt"]["OS/2"].sCapHeight * size / ref["upem"]
    y = BASE - (SIZE - size) * cap / SIZE / 2  # a smaller label keeps its caps in the middle of the row
    d = line(f, text, size, x=(w - adv) / 2, y=y, track=track)["d"]
    label = NP.esc(" ".join(link["label"].split()))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{H}" viewBox="0 0 {w} {H}" '
            f'role="img" aria-label="{label}"><path fill="{THEMES[theme]["muted"]}" d="{d}"/></svg>\n')


def write_all(links, face_at):
    """links/<i>-<theme>.svg for every link, in config order (none when the list is empty)."""
    for i, link in enumerate(links):
        for theme in ("dark", "light"):
            NP.write_link(i, theme, button(theme, link, face_at))
