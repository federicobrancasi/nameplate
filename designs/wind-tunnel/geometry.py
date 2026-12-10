"""The name as dots, in hero coordinates (CSS px on desktop), shared by the flow solver, the smoke and the SVG.

The name is set in capitals on a 5x7 dot grid (the alphabet of 56 "Dot Matrix"), on two lines when it has two
words or more (NP.split_two; one very long word is hyphenated), with one red full stop after the last letter. Every
dot is a solid disc in the tunnel.
Accented capitals keep the 7-row grid: the letter is drawn 5 rows tall under a one-row mark (Ä, É, Ñ ...).
"""
import json
import os

import numpy as np

import nameplate as NP

HERE = os.path.dirname(os.path.abspath(__file__))
SCENE = json.load(open(os.path.join(HERE, 'scene.json')))

GLYPHS = {
	'A': ['.###.', '#...#', '#...#', '#####', '#...#', '#...#', '#...#'],
	'B': ['####.', '#...#', '#...#', '####.', '#...#', '#...#', '####.'],
	'C': ['.###.', '#...#', '#....', '#....', '#....', '#...#', '.###.'],
	'D': ['####.', '#...#', '#...#', '#...#', '#...#', '#...#', '####.'],
	'E': ['#####', '#....', '#....', '####.', '#....', '#....', '#####'],
	'F': ['#####', '#....', '#....', '####.', '#....', '#....', '#....'],
	'G': ['.###.', '#...#', '#....', '#.###', '#...#', '#...#', '.###.'],
	'H': ['#...#', '#...#', '#...#', '#####', '#...#', '#...#', '#...#'],
	'I': ['#', '#', '#', '#', '#', '#', '#'],
	'J': ['....#', '....#', '....#', '....#', '....#', '#...#', '.###.'],
	'K': ['#...#', '#..#.', '#.#..', '##...', '#.#..', '#..#.', '#...#'],
	'L': ['#....', '#....', '#....', '#....', '#....', '#....', '#####'],
	'M': ['#...#', '##.##', '#.#.#', '#.#.#', '#...#', '#...#', '#...#'],
	'N': ['#...#', '##..#', '#.#.#', '#..##', '#...#', '#...#', '#...#'],
	'O': ['.###.', '#...#', '#...#', '#...#', '#...#', '#...#', '.###.'],
	'P': ['####.', '#...#', '#...#', '####.', '#....', '#....', '#....'],
	'Q': ['.###.', '#...#', '#...#', '#...#', '#.#.#', '#..#.', '.##.#'],
	'R': ['####.', '#...#', '#...#', '####.', '#..#.', '#...#', '#...#'],
	'S': ['.###.', '#...#', '#....', '.###.', '....#', '#...#', '.###.'],
	'T': ['#####', '..#..', '..#..', '..#..', '..#..', '..#..', '..#..'],
	'U': ['#...#', '#...#', '#...#', '#...#', '#...#', '#...#', '.###.'],
	'V': ['#...#', '#...#', '#...#', '#...#', '#...#', '.#.#.', '..#..'],
	'W': ['#...#', '#...#', '#...#', '#.#.#', '#.#.#', '#.#.#', '.#.#.'],
	'X': ['#...#', '#...#', '.#.#.', '..#..', '.#.#.', '#...#', '#...#'],
	'Y': ['#...#', '#...#', '.#.#.', '..#..', '..#..', '..#..', '..#..'],
	'Z': ['#####', '....#', '...#.', '..#..', '.#...', '#....', '#####'],
	'0': ['.###.', '#...#', '#...#', '#...#', '#...#', '#...#', '.###.'],
	'1': ['..#..', '.##..', '..#..', '..#..', '..#..', '..#..', '.###.'],
	'2': ['.###.', '#...#', '....#', '...#.', '..#..', '.#...', '#####'],
	'3': ['.###.', '#...#', '....#', '..##.', '....#', '#...#', '.###.'],
	'4': ['...#.', '..##.', '.#.#.', '#..#.', '#####', '...#.', '...#.'],
	'5': ['#####', '#....', '####.', '....#', '....#', '#...#', '.###.'],
	'6': ['.###.', '#....', '#....', '####.', '#...#', '#...#', '.###.'],
	'7': ['#####', '....#', '...#.', '..#..', '.#...', '.#...', '.#...'],
	'8': ['.###.', '#...#', '#...#', '.###.', '#...#', '#...#', '.###.'],
	'9': ['.###.', '#...#', '#...#', '.####', '....#', '....#', '.###.'],
	'-': ['...', '...', '...', '###', '...', '...', '...'],
	'.': ['.', '.', '.', '.', '.', '.', '#'],
	',': ['.', '.', '.', '.', '.', '#', '#'],
	"'": ['#', '#', '.', '.', '.', '.', '.'],
	'!': ['#', '#', '#', '#', '#', '.', '#'],
	'?': ['.###.', '#...#', '....#', '...#.', '..#..', '.....', '..#..'],
	'&': ['.##..', '#..#.', '#.#..', '.#...', '#.#.#', '#..#.', '.##.#'],
	'/': ['....#', '....#', '...#.', '..#..', '.#...', '#....', '#....'],
	'(': ['.#', '#.', '#.', '#.', '#.', '#.', '.#'],
	')': ['#.', '.#', '.#', '.#', '.#', '.#', '#.'],
	':': ['.', '.', '#', '.', '.', '#', '.'],
}
# Capitals drawn 5 rows tall, under an accent.
SHORT = {
	'A': ['.###.', '#...#', '#####', '#...#', '#...#'],
	'C': ['.###.', '#...#', '#....', '#...#', '.###.'],
	'D': ['####.', '#...#', '#...#', '#...#', '####.'],
	'E': ['#####', '#....', '####.', '#....', '#####'],
	'G': ['.###.', '#....', '#.###', '#...#', '.###.'],
	'I': ['#', '#', '#', '#', '#'],
	'K': ['#...#', '#..#.', '###..', '#..#.', '#...#'],
	'L': ['#....', '#....', '#....', '#....', '#####'],
	'N': ['#...#', '##..#', '#.#.#', '#..##', '#...#'],
	'O': ['.###.', '#...#', '#...#', '#...#', '.###.'],
	'R': ['####.', '#...#', '####.', '#..#.', '#...#'],
	'S': ['.####', '#....', '.###.', '....#', '####.'],
	'T': ['#####', '..#..', '..#..', '..#..', '..#..'],
	'U': ['#...#', '#...#', '#...#', '#...#', '.###.'],
	'Y': ['#...#', '.#.#.', '..#..', '..#..', '..#..'],
	'Z': ['#####', '...#.', '..#..', '.#...', '#####'],
}
MARKS = {'diaeresis': (-1, 1), 'acute': (1,), 'grave': (-1,), 'circumflex': (0,), 'caron': (0,), 'tilde': (-1, 0, 1),
		 'macron': (-1, 0, 1), 'ring': (0,), 'other': (0,)}
SPACE = 3  # columns


def short(rows):
	"""A 7-row glyph squeezed to 5 rows: drop rows that repeat the one above (or the 2nd and 6th)."""
	keep = list(rows)
	for _ in range(2):
		dup = [i for i in range(1, len(keep)) if keep[i] == keep[i - 1]]
		keep.pop(dup[len(dup) // 2] if dup else (1 if len(keep) == 7 else len(keep) - 2))
	return keep


def glyph(ch):
	"""The glyph for one character (already in capitals): rows of '#'/'.', or None for a space. Unknown
	characters fall back to their plain letters (Ø -> O, Æ -> AE) or are left out."""
	if ch in GLYPHS:
		return [GLYPHS[ch]]
	(base, marks), = NP.accents(ch)
	base = base.upper()
	if base in GLYPHS and len(base) == 1:
		rows = list(GLYPHS[base])
		if 'cedilla' in marks:
			marks = [m for m in marks if m != 'cedilla']
			rows = rows + ['.' * (len(rows[0]) // 2) + '#' + '.' * (len(rows[0]) - len(rows[0]) // 2 - 1)]
		if not marks:
			return [rows]
		offs = MARKS.get(marks[0], (0,))
		body = SHORT.get(base) or short(rows[:7])
		w = len(body[0])
		if w < 3 and max(abs(o) for o in offs):  # a one-column I gets room for its mark
			body = ['.' + r + '.' for r in body]
			w += 2
		mark = ['.'] * w
		for o in offs:
			mark[min(w - 1, max(0, w // 2 + o))] = '#'
		return [[''.join(mark), '.' * w] + body + rows[7:]]
	out = []
	for c in NP.fold(ch).upper():
		if c in GLYPHS:
			out.append(GLYPHS[c])
	return out


def dots(text, gap=1):
	"""Lit dots of one line as (col, row), and its width in columns."""
	out, x = [], 0
	for ch in text.upper():
		if ch.isspace():
			x += SPACE + gap
			continue
		for g in glyph(ch):
			out += [(x + c, r) for r, line in enumerate(g) for c, v in enumerate(line) if v == '#']
			x += len(g[0]) + gap
	return out, max(0, x - gap)


def pitch(lines):
	"""The lines' dots, and the pitch: the original's 11 px, smaller when a long name needs it to end before the
	wake (`right`)."""
	h = SCENE['hero']
	sets = [(d, w) for d, w in (dots(ln) for ln in lines) if d] or [dots('?')]
	span = max(max(w - 1 for _, w in sets), sets[-1][1] + 1) + 2 * h['dot']   # in pitches, the stop included
	return sets, min(h['pitch'], (h['right'] - h['left']) / span)


def layout(name=None):
	"""Dot centres of the name in hero px: dots as (x, y, line), the stop, the pitch and the dot radius."""
	h = SCENE['hero']
	name = name or NP.config()['name']
	lines = [ln for ln in NP.split_two(' '.join(name.split())) if ln]
	sets, p = pitch(lines)
	if len(sets) == 1 and p < h['pitch'] / 2 and len(lines[0]) > 3:
		# one very long word: break it over two lines, as a dot-matrix sign would
		k = (len(lines[0]) + 1) // 2
		sets, p = pitch([lines[0][:k] + '-', lines[0][k:]])
	n = len(sets)
	last_w = sets[-1][1]
	r = h['dot'] * p
	x0 = h['left'] + r
	rows = 9 * (n - 1) + 6  # dot rows from the first line's top to the last line's bottom
	y0 = (h['h'] - rows * p) / 2
	lit = [(x0 + c * p, y0 + (rw + 9 * k) * p, k) for k, (d, _) in enumerate(sets) for c, rw in d]
	stop = (x0 + (last_w + 1) * p, y0 + rows * p)
	ys = [y for _, y, _ in lit] + [stop[1]]
	return dict(dots=lit, stop=stop, pitch=p, r=r, x0=x0, y0=y0, lines=n,
				right=max([x for x, _, _ in lit] + [stop[0]]) + r, top=min(ys) - r, bottom=max(ys) + r)


def mask(L, cell):
	"""Solid cells of the tunnel (cells `cell` px wide): a disc of radius obstacle*pitch around every dot."""
	s = SCENE['sim']
	ro = SCENE['obstacle'] * L['pitch']
	nx, ny = grid(cell)
	xs = s['x0'] + (np.arange(nx) + 0.5) * cell
	ys = s['y0'] + (np.arange(ny) + 0.5) * cell
	m = np.zeros((ny, nx), bool)
	for x, y, *_ in L['dots'] + [L['stop']]:
		i0, i1 = max(0, int((x - ro - s['x0']) / cell) - 1), min(nx, int((x + ro - s['x0']) / cell) + 2)
		j0, j1 = max(0, int((y - ro - s['y0']) / cell) - 1), min(ny, int((y + ro - s['y0']) / cell) + 2)
		X, Y = np.meshgrid(xs[i0:i1], ys[j0:j1])
		m[j0:j1, i0:i1] |= (X - x) ** 2 + (Y - y) ** 2 <= ro * ro
	return m


def grid(cell):
	s = SCENE['sim']
	return int(round(s['w'] / cell)), int(round(s['h'] / cell))


if __name__ == '__main__':
	import sys
	L = layout(' '.join(sys.argv[1:]) or None)
	print(f"{len(L['dots'])} dots in {L['lines']} lines, pitch {L['pitch']:.2f}, stop at {L['stop']}, right edge {L['right']:.0f}")
