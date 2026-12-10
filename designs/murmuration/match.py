"""Match the birds at the end of the loop to the birds at its start, one to one, so the end can glide into the start.

  python3 match.py <dir> N     reads <dir>/match-in.bin, writes <dir>/match-out.bin (int32 permutation)

Cost of letting bird i (end) become bird j (start): squared distance now, plus the squared distance their
different headings would open up over TAU seconds. Solved exactly (Hungarian / Jonker-Volgenant).
"""
import os
import sys
import time

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

TAU = 0.45
build, n = sys.argv[1], int(sys.argv[2])
d = np.fromfile(os.path.join(build, 'match-in.bin'), dtype=np.float32).reshape(4, n, 3).astype(np.float64)
pe, ve, ps, vs = d
t = time.time()
cost = cdist(np.hstack([pe, ve * TAU]), np.hstack([ps, vs * TAU]), 'sqeuclidean')
rows, cols = linear_sum_assignment(cost)
perm = np.empty(n, dtype=np.int32)
perm[rows] = cols
gap = np.linalg.norm(pe - ps[perm], axis=1)
print(f'matched {n} birds in {time.time() - t:.1f}s: gap mean {gap.mean():.1f}px, 95% {np.percentile(gap, 95):.1f}px, max {gap.max():.1f}px')
perm.tofile(os.path.join(build, 'match-out.bin'))
