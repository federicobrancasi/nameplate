"""Helpers shared by the Python design builds.

A design build is started by `bin/nameplate.mjs` with these environment variables:

    NAMEPLATE_CONFIG   path to a JSON file: {"name", "role"?, "before"?, "website"?, "github"?}
    NAMEPLATE_OUT      folder to write the banner into: dark.svg and light.svg (or .webp)
    NAMEPLATE_CACHE    folder for intermediate files (kept between builds of the same config)
    NAMEPLATE_ROOT     the repository root (fonts live in NAMEPLATE_ROOT/fonts)

Run a design by hand with:  node bin/nameplate.mjs build --name "Ada Lovelace" --designs <slug>
"""
import json
import os
import unicodedata

ROOT = os.environ.get("NAMEPLATE_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "fonts")


def config():
    """The person the banner is for. `name` is always set; the other fields may be missing or empty."""
    path = os.environ.get("NAMEPLATE_CONFIG")
    if path:
        with open(path, encoding="utf8") as f:
            data = json.load(f)
    else:
        data = {"name": "Federico Brancasi",
                "role": "Research engineer at Microsoft, working on *AI in VS Code*.",
                "before": "Before that, ML research at CERN and ETH Zürich.",
                "website": "branca.si", "github": "federicobrancasi"}
    data = {k: (v.strip() if isinstance(v, str) else v) for k, v in data.items()}
    if not data.get("name"):
        raise SystemExit("nameplate: the config has no name")
    for k in ("role", "before", "website", "github"):
        data[k] = data.get(k) or ""
    return data


def out_dir():
    d = os.environ.get("NAMEPLATE_OUT") or os.path.join(os.getcwd(), "out")
    os.makedirs(d, exist_ok=True)
    return d


def cache_dir():
    d = os.environ.get("NAMEPLATE_CACHE") or os.path.join(os.getcwd(), ".cache")
    os.makedirs(d, exist_ok=True)
    return d


def write(theme, data, ext="svg"):
    """Write the banner for one theme ('dark' or 'light'). `data` is str (SVG) or bytes."""
    path = os.path.join(out_dir(), f"{theme}.{ext}")
    if isinstance(data, str):
        with open(path, "w", encoding="utf8") as f:
            f.write(data)
    else:
        with open(path, "wb") as f:
            f.write(data)
    return path


def font(*parts):
    """Path of a vendored font, e.g. font('Inter', 'Inter[opsz,wght].ttf')."""
    p = os.path.join(FONTS, *parts)
    if not os.path.exists(p):
        raise SystemExit(f"nameplate: missing font {p}")
    return p


def words(name):
    return name.split()


def split_two(name):
    """Split a name into two lines with the most even length (by characters). One word stays one line."""
    w = words(name)
    if len(w) < 2:
        return [name]
    best = None
    for i in range(1, len(w)):
        a, b = " ".join(w[:i]), " ".join(w[i:])
        score = abs(len(a) - len(b))
        if best is None or score < best[0]:
            best = (score, a, b)
    return [best[1], best[2]]


def first_name(name):
    return words(name)[0]


_FOLD = {"ß": "ss", "Æ": "AE", "æ": "ae", "Ø": "O", "ø": "o", "Ł": "L", "ł": "l", "Đ": "D", "đ": "d",
         "Œ": "OE", "œ": "oe", "Þ": "Th", "þ": "th", "–": "-", "—": "-", "’": "'"}


def fold(text):
    """ASCII fallback for fonts that only cover ASCII (e.g. Hershey): 'Zoë Kühn' -> 'Zoe Kuhn'."""
    out = []
    for ch in unicodedata.normalize("NFKD", text):
        if unicodedata.combining(ch):
            continue
        out.append(_FOLD.get(ch, ch))
    return "".join(out)


ACCENT_NAMES = {"\u0301": "acute", "\u0300": "grave", "\u0302": "circumflex", "\u0308": "diaeresis",
                "\u0303": "tilde", "\u030a": "ring", "\u030c": "caron", "\u0327": "cedilla", "\u0304": "macron"}


def accents(text):
    """For each character: (base_letter, [accent names]). Lets single-stroke fonts draw é as e + an acute mark."""
    out = []
    for ch in text:
        d = unicodedata.normalize("NFD", ch)
        base = fold(d[0]) if d else ch
        marks = [ACCENT_NAMES.get(m, "other") for m in d[1:] if unicodedata.combining(m)]
        out.append((base, marks))
    return out


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def spans(text):
    """Split '*emphasis*' markup: 'working on *AI in VS Code*.' -> [('working on ', False), ('AI in VS Code', True), ('.', False)].

    The role and before lines may mark words to emphasise (italic, colour, …) with asterisks. Designs that
    don't emphasise anything use plain(text).
    """
    out, emph = [], False
    for i, part in enumerate(text.split("*")):
        if part:
            out.append((part, emph))
        emph = not emph
    return out


def plain(text):
    return text.replace("*", "")
