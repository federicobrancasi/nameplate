"""Run the wind tunnel: build the solid mask of the name, compile lbm.c and record the developed flow.

    meta = sim.run(work, layout)   ->  work/field.f16 (float16 [ux, uy] planes per sample) and work/field.json

The grid is `cell` px per lattice cell (scene.json): 1, as in the original. Coarser cells are supported (the
viscosity is scaled so the Reynolds number stays the same) but at 2 px the gaps between the letters close up and
far less smoke passes through the name.
"""
import json
import os
import platform
import shutil
import subprocess
import time

import geometry

HERE = geometry.HERE
S = geometry.SCENE['sim']


def compile_lbm(work):
	exe = os.path.join(work, 'lbm')
	cc = os.environ.get('CC') or shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
	if not cc:
		raise SystemExit('wind-tunnel: needs a C compiler (cc, gcc or clang)')
	src = os.path.join(HERE, 'lbm.c')
	base = [cc, '-O3', '-ffast-math', '-pthread', '-o', exe, src, '-lm']
	native = ['-mcpu=native'] if platform.machine() in ('arm64', 'aarch64') and platform.system() == 'Darwin' else ['-march=native']
	if subprocess.run(base[:2] + native + base[2:], capture_output=True).returncode:
		subprocess.run(base, check=True)
	return exe


def run(work, L):
	cell = S['cell']
	nx, ny = geometry.grid(cell)
	m = geometry.mask(L, cell)
	mask = os.path.join(work, 'mask.bin')
	m.astype('uint8').tofile(mask)
	exe = compile_lbm(work)
	K = max(1, round(S['steps_per_second'] / cell / S['rate']))
	samples = int(round(S['seconds'] * S['rate']))
	tau = 0.5 + (S['tau'] - 0.5) / cell
	sptau = 0.5 + (S['sponge'][1] - 0.5) / cell
	spx = int(round((S['sponge'][0] - S['x0']) / cell))
	cx, cy, cw, ch = S['crop']
	ci, cj = int((cx - S['x0']) // cell), int((cy - S['y0']) // cell)
	cwc, chc = int(-(-cw // cell)), int(-(-ch // cell))
	out = os.path.join(work, 'field.f16')
	threads = os.cpu_count() or 1
	args = [exe, mask, out, nx, ny, S['u'], round(tau, 5), S['cs'], spx, round(sptau, 5), int(round(S['warm'] / cell)),
			samples, K, ci, cj, cwc, chc, int(round(S['ramp'] / cell)), threads]
	t0 = time.time()
	subprocess.run([str(a) for a in args], check=True)
	meta = dict(origin=[S['x0'] + ci * cell, S['y0'] + cj * cell], size=[cwc, chc], cell=cell, samples=samples,
				rate=S['rate'], u=S['u'], px_per_s=cell * K * S['rate'])
	with open(os.path.join(work, 'field.json'), 'w') as fh:
		json.dump(meta, fh)
	print(f'wind-tunnel: flow simulated on {nx}x{ny} cells ({threads} threads) in {time.time() - t0:.0f} s', flush=True)
	return meta
