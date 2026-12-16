"""Bent-wire Nixie cathode glyphs in a normalised 100 x 160 wire coordinate box.

Every glyph is a single-stroke monoline stainless-steel cathode shaped in the tall, graceful
proportion of classic IN-18 / Z568M cold-cathode tubes (smooth circular/stadium bowls,
gently softened corners, generous open counters so plasma halos never choke the letterform).
"""
import unicodedata

# Primary stroke geometry for A-Z, 0-9, and common punctuation inside x=[14..86], y=[16..144].
GLYPHS = {
    "A": "M18 144L48.5 18.5Q50 14 51.5 18.5L82 144M28.5 103H71.5",
    "B": (
        "M22 144V16H54C71 16 78 27 78 44C78 62 69 75 53 75H22"
        "M53 75C72 75 82 88 82 109C82 131 71 144 53 144H22"
    ),
    "C": (
        "M80 41C77 24 65 16 50 16C30 16 19 32 19 56V104"
        "C19 128 30 144 50 144C65 144 77 136 80 119"
    ),
    "D": (
        "M21 144V16H48C69 16 81 31 81 56V104"
        "C81 129 69 144 48 144H21"
    ),
    "E": "M79 16H23V144H81M23 78H69",
    "F": "M81 16H25V144M25 78H71",
    "G": (
        "M80 41C77 24 65 16 50 16C30 16 19 32 19 56V104"
        "C19 128 30 144 50 144C68 144 81 132 81 108V84H52"
    ),
    "H": "M20 16V144M80 16V144M20 78H80",
    "I": "M37 16H63M50 16V144M37 144H63",
    "J": "M38 16H71V106C71 130 61 144 44 144C29 144 21 134 20 120",
    "K": "M22 16V144M79 16L22 86M43 61L81 144",
    "L": "M25 16V144H81",
    "M": "M15 144V18L50 96L85 18V144",
    "N": "M20 144V18L80 142V16",
    "O": (
        "M50 16C69 16 81 31 81 55V105C81 129 69 144 50 144"
        "C31 144 19 129 19 105V55C19 31 31 16 50 16Z"
    ),
    "P": "M23 144V16H55C72 16 81 28 81 49C81 70 72 82 55 82H23",
    "Q": (
        "M50 16C69 16 81 31 81 55V105C81 129 69 144 50 144"
        "C31 144 19 129 19 105V55C19 31 31 16 50 16Z"
        "M58 118C68 128 76 138 84 148"
    ),
    "R": (
        "M22 144V16H54C71 16 80 28 80 48C80 68 71 80 54 80H22"
        "M55 80C66 80 74 92 78 116L82 144"
    ),
    "S": (
        "M79 41C77 24 66 16 49 16C31 16 20 27 20 45C20 63 32 71 51 77"
        "C70 83 82 93 82 113C82 133 69 144 50 144C32 144 21 134 19 117"
    ),
    "T": "M16 16H84M50 16V144",
    "U": "M20 16V104C20 129 31 144 50 144C69 144 80 129 80 104V16",
    "V": "M17 16L48.5 141.5Q50 146 51.5 141.5L83 16",
    "W": "M14 16L30 144L50 66L70 144L86 16",
    "X": "M19 16L81 144M81 16L19 144",
    "Y": "M17 16L50 82L83 16M50 82V144",
    "Z": "M20 16H80L20 144H80",

    # Classic IN-18 / Z568M numerals (also used as authentic stacked ghost/cascade cathodes!)
    "0": (
        "M50 16C69 16 80 32 80 56V104C80 128 69 144 50 144"
        "C31 144 20 128 20 104V56C20 32 31 16 50 16Z"
    ),
    "1": "M33 40L52 16V144M34 144H70",
    "2": (
        "M21 48C22 27 33 16 50 16C68 16 79 28 79 47"
        "C79 68 65 83 45 104L20 144H81"
    ),
    "3": (
        "M23 18H78L48 69C69 70 81 84 81 107"
        "C81 131 68 144 49 144C32 144 21 134 19 119"
    ),
    "4": "M64 144V16L18 104H83",
    "5": (
        "M77 16H26L22 76C30 68 41 64 52 64C70 64 81 79 81 104"
        "C81 130 69 144 49 144C32 144 21 134 19 119"
    ),
    "6": (
        "M75 34C69 21 60 16 49 16C31 16 20 33 20 66V102"
        "C20 129 31 144 50 144C69 144 80 129 80 105"
        "C80 82 69 68 51 68C35 68 23 79 20 96"
    ),
    "7": "M19 16H81C66 54 50 96 42 144",
    "8": (
        "M50 74C32 74 22 62 22 44C22 27 33 16 50 16C67 16 78 27 78 44"
        "C78 62 68 74 50 74C30 74 19 88 19 110C19 132 31 144 50 144"
        "C69 144 81 132 81 110C81 88 70 74 50 74Z"
    ),
    "9": (
        "M25 126C31 139 40 144 51 144C69 144 80 127 80 94V58"
        "C80 31 69 16 50 16C31 16 20 31 20 55"
        "C20 78 31 92 49 92C65 92 77 81 80 64"
    ),

    # Symbols & punctuation
    "-": "M24 80H76",
    ".": "M47 136A3 3 0 1 0 53 136A3 3 0 1 0 47 136Z",
    "'": "M52 18L47 44",
    "&": (
        "M79 144L32 74C23 61 21 48 25 36C29 24 39 16 52 16"
        "C64 16 73 25 73 38C73 53 60 64 43 76C26 88 18 100 18 117"
        "C18 134 30 144 47 144C62 144 74 134 82 114"
    ),
    "+": "M50 48V112M22 80H78",
    "/": "M74 16L26 144",
}

# Diacritic wire marks positioned above y=[4..18] when the base glyph is nudged downward.
ACCENT_PATHS = {
    "\u0308": "M34 11A2.8 2.8 0 1 0 39.6 11A2.8 2.8 0 1 0 34 11ZM60.4 11A2.8 2.8 0 1 0 66 11A2.8 2.8 0 1 0 60.4 11Z",  # diaeresis ¨
    "\u0301": "M44 18L60 5",  # acute ´
    "\u0300": "M56 18L40 5",  # grave `
    "\u0302": "M34 17L50 5L66 17",  # circumflex ^
    "\u0303": "M31 14C37 6 44 6 50 11C56 16 63 16 69 8",  # tilde ~
    "\u030a": "M50 5A6 6 0 1 0 50.1 5Z",  # ring °
    "\u030c": "M35 6L50 18L65 6",  # caron ˇ
    "\u0304": "M30 12H70",  # macron ¯
    "\u0327": "M50 144C50 152 57 156 53 160C50 162 45 161 44 159",  # cedilla ¸
}

# Special folded letters whose diacritic is structural (Ø, Ł, etc.).
SPECIAL_OVERLAY = {
    "Ø": ("O", "M16 138L84 22"),
    "Ł": ("L", "M14 90L46 66"),
    "Đ": ("D", "M10 80H40"),
}

# Where each letter's bottom contact stems drop toward the ceramic base pins (x positions).
STEM_LEGS = {
    "A": (18, 82), "B": (22, 60), "C": (42, 60), "D": (21, 56), "E": (23, 72),
    "F": (25,), "G": (42, 62), "H": (20, 80), "I": (50,), "J": (44,),
    "K": (22, 81), "L": (25, 72), "M": (15, 85), "N": (20, 80), "O": (38, 62),
    "P": (23,), "Q": (38, 78), "R": (22, 82), "S": (40, 60), "T": (50,),
    "U": (38, 62), "V": (50,), "W": (29, 71), "X": (19, 81), "Y": (50,),
    "Z": (20, 80),
}


def resolve_char(ch):
    """Return (base_key, accent_code_or_None, overlay_path_or_None, transform_for_base_or_None) for an upper-cased char."""
    u = ch.upper()
    if u in SPECIAL_OVERLAY:
        base, over = SPECIAL_OVERLAY[u]
        return base, None, over, None
    if u in GLYPHS:
        return u, None, None, None
    decomp = unicodedata.normalize("NFD", u)
    base = decomp[0] if decomp else u
    marks = [m for m in decomp[1:] if unicodedata.combining(m)]
    mark = next((m for m in marks if m in ACCENT_PATHS), None)
    if base not in GLYPHS:
        # Try simple ASCII fold fallback (e.g. ß -> S, Æ -> A)
        fallback = {"ß": "S", "Æ": "A", "Œ": "O", "–": "-", "—": "-", "’": "'"}.get(u, "O")
        return fallback, None, None, None
    if mark and mark != "\u0327":
        # Shift & slightly compress base letter vertically so top diacritic breathes inside the glass dome
        return base, mark, None, "translate(0 21) scale(1 0.855)"
    if mark == "\u0327":
        return base, mark, None, "scale(1 0.94)"
    return base, None, None, None


def glyph_svg(ch, defs_used=None):
    """Return inner SVG markup (using <use> or <path>) for a character in 100x160 wire coordinates."""
    base, mark, overlay, xform = resolve_char(ch)
    if defs_used is not None:
        defs_used.add(base)
    parts = []
    if xform:
        parts.append(f'<g transform="{xform}"><use href="#cg-{base}"/></g>')
    else:
        parts.append(f'<use href="#cg-{base}"/>')
    if overlay:
        parts.append(f'<path d="{overlay}"/>')
    if mark:
        parts.append(f'<path d="{ACCENT_PATHS[mark]}"/>')
    return "".join(parts)


def ghost_digits_for(index):
    """Pick 3 distinct classic IN-18 numerals for a tube's stacked depth cathodes and anti-poisoning cascade."""
    # Deterministic, visually varied cycle of classic Nixie digits
    pool = ("3", "8", "5", "0", "7", "2", "9", "4", "6", "1")
    a = pool[(index * 3) % len(pool)]
    b = pool[(index * 3 + 4) % len(pool)]
    c = pool[(index * 3 + 7) % len(pool)]
    return (a, b, c)
