"""The camera and the time-warp of Powers of Ten.

One loop of T seconds, in four phases:
  A  pull-back  Z goes from ZMAX to 1 while the camera tracks the pen (and unwinds its roll);
  B  writing    Z = 1, the whole plate, the pen at the base speed (one pass in P1 seconds);
  C  hold       Z = 1, the name is finished, the machine slows down;
  D  dive       Z goes from 1 back to ZMAX; the camera rides the pen along its last (pen-up) jump
                back into the first point of the F, and the ink fades.
Pen time tau (one pass = 1) runs at b(t) / (P1 * Z(t)^ALPHA): slow motion when close, so the pen keeps
about the same speed on screen at every zoom. tau(t) is stored as a few knots joined by cubic
Hermite pieces, written as CSS cubic-bezier(1/3, y1, 2/3, y2) timing functions (x(s) = s for those
control points, so the browser's curve is the Hermite cubic); everything else (the chain's clock, camera, ink,
comet) is sampled from that same tau(t), so the machine, the ink and the camera agree.
The SVG shows the loop from LEAD seconds before the dive (one shared negative animation-delay), so a
visitor first sees the finished name. The closing jump always takes the same share of pen time (CLOSE_FRAC,
"Federico / Brancasi"'s), so every name gets the same loop and the same dive.
The dive's depth is ZMAX (NP_ZMAX in the environment, default 120). Everything that grows on screen with the
zoom (pen, ink width, comet) is scaled so it reaches the same size at ZMAX as it does at 120x.
"""
import math
import os

import numpy as np

_trapz = getattr(np, "trapezoid", None) or np.trapz  # numpy < 2 has only trapz

ZMAX = float(os.environ.get("NP_ZMAX") or 120.0)
if not 10.0 <= ZMAX <= 10000.0:
    raise SystemExit(f"NP_ZMAX must be between 10 and 10000 (got {ZMAX:g})")
GROW = math.log(120.0) / math.log(ZMAX)  # on-screen growth exponents were tuned for a 120x dive
# graph paper: (level, square size in plate px, opacity, lowest zoom it is drawn at); a finer level only when the dive shows it
GRID = [(1, 100.0, 0.30, None), (2, 10.0, 0.22, 1.7), (3, 1.0, 0.16, 9.0), (4, 0.1, 0.13, 90.0), (5, 0.01, 0.11, 900.0), (6, 0.001, 0.1, 9000.0)]
GRID = [g for g in GRID if g[0] <= 3 or g[1] * ZMAX >= 20]
ALPHA = 1.0
P1 = 9.0  # seconds per pass at 1x
DA = 7.0  # pull-back
DH = 3.4  # hold
DD = 4.6  # dive
EPS = 0.004  # the last stroke is finished a little before the hold starts
CLOSE_FRAC = 0.16442687696454342  # share of pen time on the closing jump (the dive flies along it); fixed so every name gets the same loop
GAMMA = 0.72  # < 1 shortens the hang at the deepest zoom
SB_MAX = 125.0  # the scale bar is at most this long on screen (px)
SIGMA = 0.16  # camera smoothing (s)
ROLL = -30.0  # camera roll at the deepest zoom (deg); it unwinds to 0 at 1x
LEAD = 2.0  # the loop is shown starting this many seconds before the dive (on the finished name)
CAM_TOL = 0.45  # px: camera keyframes reproduce the intended pen screen position this well
TS = 1e4  # the chain's clock --t runs at TS per pass (see timer_css)


def ease(u):
    u = np.clip(u, 0.0, 1.0)
    return u * u * (3 - 2 * u)


def lz_pull(u):
    """log Z / log ZMAX during the pull-back, u in [0, 1]: 1 -> 0."""
    return 1 - ease(np.clip(u, 0, 1) ** GAMMA)


def lz_dive(u):
    """The dive is the pull-back played backwards."""
    return lz_pull(1 - np.asarray(u, float))


def fmt(v, nd=2):
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        return "0"
    if s.startswith("0."):
        return s[1:]
    if s.startswith("-0."):
        return "-" + s[2:]
    return s


def smooth(a, b, x):
    u = np.clip((np.asarray(x, float) - a) / (b - a), 0.0, 1.0)
    return u * u * (3 - 2 * u)


def buckets(radii):
    """Octave buckets of circle radius (radii are sorted biggest first along the chain).

    Each octave fades in on its own size, so even the tiniest circles appear only once they are a pixel or two
    on screen (bucket 0 holds radii 1/256 to 1/128 px; smaller ones get negative ids, named n1, n2, ...)."""
    def of(r):
        return int(math.floor(math.log2(max(r, 1e-12)))) + 8
    ids = sorted({of(r) for r in radii}, reverse=True)
    return dict(of=of, ids=ids, rep={b: 2 ** (b - 8 + 0.5) for b in ids})


def bname(b):
    return f"{b}" if b >= 0 else f"n{-b}"


def sb_levels():
    """Scale-bar powers of ten (plate px, as exponents) that the dive needs: 100 px down to the deepest."""
    return list(range(2, int(math.floor(math.log10(SB_MAX / ZMAX) + 1e-9)) - 1, -1))


def nd_for(z):
    """Decimals that keep a plate coordinate within ~0.05 screen px at zoom z."""
    return 1 if z < 1.6 else (2 if z < 14 else (3 if z < 140 else (4 if z < 1400 else 5)))


ARM_IN, RING_IN = (1.5, 5.0), (2.5, 9.0)  # on-screen radius (px) over which arms and rings fade in


def fade(z):
    """Scale of the fade-in sizes at zoom z: 1 up to 120x; a deeper dive shrinks them to half at ZMAX, so its
    tiniest circles appear from under a pixel close up, while the plate at 1x looks as it does with a 120x dive."""
    z = np.asarray(z, float)
    if ZMAX <= 120:
        return np.ones_like(z)
    return 1 - 0.5 * np.clip(np.log(np.maximum(z, 1e-9) / 120) / math.log(ZMAX / 120), 0, 1)


TAIL_A = 0.4  # opacity of an arm as long as the fade-in start; shorter ones fade with the square root of their length


def arm_alpha(rho, f=1.0):
    """Opacity of an arm whose on-screen length is rho px (relative to the theme's arm alpha); f scales the fade-in.
    Arms shorter than the fade-in keep a faint TAIL_A * sqrt(rho / fade-in start): the hundreds of sub-pixel arms at
    the end of the chain then still show the way to the pen."""
    rho = np.asarray(rho, float)
    tail = TAIL_A * np.sqrt(np.clip(rho / (ARM_IN[0] * f), 0, 1))
    return np.maximum(smooth(ARM_IN[0] * f, ARM_IN[1] * f, rho), tail) * (1 - 0.68 * smooth(220, 1800, rho))


def ring_extra(rho, f=1.0):
    """A ring is fainter than its arm: ring alpha = arm alpha * ring_extra (<= 1)."""
    rho = np.asarray(rho, float)
    return smooth(RING_IN[0] * f, RING_IN[1] * f, rho) * (1 - 0.78 * smooth(150, 1400, rho))


def mix(c1, c2, f):
    a = [int(c1[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(a, b))


def tint(stops, f):
    """Piecewise-linear colour ramp; stops = [(f, '#rrggbb'), ...]."""
    for (f0, c0), (f1, c1) in zip(stops, stops[1:]):
        if f <= f1:
            return mix(c0, c1, (f - f0) / (f1 - f0) if f1 > f0 else 0)
    return stops[-1][1]


class Warp:
    def __init__(self, co, ranges, M, W, H):
        self.co, self.W, self.H, self.M = co, W, H, M
        self.LZ = math.log(ZMAX)
        self.tau_e = (ranges[-1][1] + 1) / M + EPS
        self.ruler = None
        self._solve()
        self._knots()
        self._camera()

    # ---- zoom and speed ----
    def Z(self, t):
        t = np.asarray(t, float)
        z = np.ones_like(t)
        a = t < self.tA
        z[a] = np.exp(self.LZ * lz_pull(t[a] / DA))
        d = t >= self.tC
        z[d] = np.exp(self.LZ * lz_dive((t[d] - self.tC) / self.DD))
        return z

    def b(self, t):
        t = np.asarray(t, float)
        out = np.ones_like(t)
        c = (t >= self.tB) & (t < self.tC)
        out[c] = 1 - (1 - self.bh) * smooth(0, 0.45, (t[c] - self.tB) / DH)
        d = t >= self.tC
        out[d] = self.bh + (1 - self.bh) * ease((t[d] - self.tC) / self.DD)
        return out

    def speed(self, t):
        return self.b(t) * self.Z(t) ** (-ALPHA) / P1

    def _solve(self):
        dt = 1e-4
        self.tA = DA
        ta = np.arange(0, DA + dt / 2, dt)
        za = np.exp(self.LZ * lz_pull(ta / DA))
        tauA = _trapz(za ** (-ALPHA) / P1, ta)
        if tauA >= self.tau_e:
            raise SystemExit(f"pull-back writes too much ({tauA:.3f})")
        DB = (self.tau_e - tauA) * P1
        self.tB = DA + DB
        self.tC = self.tB + DH
        self.T = round(self.tC + DD, 3)
        self.DD = self.T - self.tC
        uc = np.arange(0, 1 + 1e-9, dt / DH)
        ec = smooth(0, 0.45, uc)
        ud = np.arange(0, 1 + 1e-9, dt / self.DD)
        zd = np.exp(self.LZ * lz_dive(ud)) ** (-ALPHA)
        ed = ease(ud)
        # tau_C + tau_D = 1 - tau_e, linear in bh
        c0 = _trapz(1 - ec, uc) * DH / P1
        c1 = _trapz(ec, uc) * DH / P1
        d0 = _trapz(ed * zd, ud) * self.DD / P1
        d1 = _trapz((1 - ed) * zd, ud) * self.DD / P1
        R = 1 - self.tau_e
        self.bh = (R - c0 - d0) / (c1 + d1)
        self.tauA = tauA
        if not (0.05 < self.bh < 1.2):
            raise SystemExit(f"hold speed out of range: bh = {self.bh:.3f} (adjust CLOSE_FRAC)")
        # exact tau on a fine grid
        self.tg = np.arange(0, self.T + dt / 2, dt)
        v = self.speed(self.tg)
        tau = np.concatenate([[0], np.cumsum((v[1:] + v[:-1]) / 2 * dt)])
        self.tau_exact = tau / tau[-1]  # tiny normalisation (< 1e-6) so tau(T) = 1 exactly
        self.v_exact = v / tau[-1]

    def _knots(self):
        tg, v = self.tg, self.v_exact
        lv = np.log(v)
        kt = [0.0]
        bounds = [self.tA, self.tB, self.tB + 0.45 * DH, self.tC, self.T]
        last = 0
        for i in range(1, len(tg)):
            t = tg[i]
            nb = next(bd for bd in bounds if bd > kt[-1] + 1e-9)
            if t >= nb - 1e-9:
                kt.append(nb)
                last = i
                continue
            if self.tA <= t < self.tB:
                continue
            if abs(lv[i] - lv[last]) >= math.log(2.4) or t - kt[-1] >= 1.6:
                kt.append(t)
                last = i
        # knot times on a 0.001 % grid of the loop, so the CSS percentages are exact
        kt = sorted(set(round(x / self.T * 100, 3) * self.T / 100 for x in kt))
        kt[-1] = self.T
        self.kt = np.array(kt)
        self.ktau = np.interp(self.kt, tg, self.tau_exact)
        self.ktau[0], self.ktau[-1] = 0.0, 1.0
        kv = np.interp(self.kt, tg, v)
        self.kbez = []
        self.seg = []
        for j in range(len(kt) - 1):
            dt = kt[j + 1] - kt[j]
            dtau = self.ktau[j + 1] - self.ktau[j]
            s0 = kv[j] * dt / dtau
            s1 = kv[j + 1] * dt / dtau
            if not (0 <= s0 <= 3 and 0 <= s1 <= 3):
                raise SystemExit(f"knot segment {j} not monotone: {s0:.2f} {s1:.2f}")
            y1, y2 = s0 / 3, 1 - s1 / 3
            self.seg.append((kt[j], dt, self.ktau[j], dtau, y1, y2))
            if abs(s0 - 1) < 1e-3 and abs(s1 - 1) < 1e-3:
                self.kbez.append(None)
            else:
                self.kbez.append(f"cubic-bezier(.3333,{fmt(y1, 5)},.6667,{fmt(y2, 5)})")
        # Hermite tau on the fine grid (what the browser shows)
        self.tau_h = self.tau(self.tg)
        self.knot_err = np.abs(self.tau_h - self.tau_exact).max()

    def tau(self, t):
        t = np.asarray(t, float)
        out = np.zeros_like(t)
        for (t0, dt, tau0, dtau, y1, y2) in self.seg:
            m = (t >= t0) & (t <= t0 + dt + 1e-12)
            u = (t[m] - t0) / dt
            y = 3 * (1 - u) ** 2 * u * y1 + 3 * (1 - u) * u * u * y2 + u ** 3
            out[m] = tau0 + dtau * y
        return out

    def t_of_tau(self, taus):
        return np.interp(np.asarray(taus, float), self.tau_h, self.tg)

    # ---- the camera ----
    def pen(self, taus):
        co = self.co
        ks = np.array([k for k in co], float)
        cs = np.array([co[k] for k in co], complex)
        out = np.zeros(len(taus), complex)
        for i in range(0, len(taus), 4096):
            tt = taus[i : i + 4096]
            with np.errstate(all="ignore"):  # spurious FP flags from some BLAS builds (macOS Accelerate)
                out[i : i + 4096] = np.exp(2j * math.pi * np.outer(tt, ks)) @ cs
        return out

    def roll(self, z):
        return ROLL * (np.log(np.asarray(z, float)) / self.LZ) ** 1.6

    def _camera(self):
        W, H = self.W, self.H
        dt = 1 / 240
        n = int(round(self.T / dt))
        t = np.arange(n) * (self.T / n)
        z = self.Z(t)
        th = self.roll(z)
        p = self.pen(self.tau(t))
        # periodic gaussian smoothing of the pen path (the camera operator's hand)
        k = int(4 * SIGMA / dt)
        w = np.exp(-0.5 * (np.arange(-k, k + 1) * dt / SIGMA) ** 2)
        w /= w.sum()
        pp = np.concatenate([p[-k:], p, p[:k]])
        c = np.convolve(pp, w, mode="valid")
        # keep the (rotated) window on the plate
        ca, sa = np.abs(np.cos(np.radians(th))), np.abs(np.sin(np.radians(th)))
        hw, hh = (W * ca + H * sa) / (2 * z), (W * sa + H * ca) / (2 * z)
        cx = np.where(hw < W / 2, np.clip(c.real, hw, W - hw), W / 2)
        cy = np.where(hh < H / 2, np.clip(c.imag, hh, H - hh), H / 2)
        c = cx + 1j * cy
        self.ct, self.cz, self.cc, self.cp, self.cth = t, z, c, p, th
        rot = np.exp(1j * np.radians(th))
        scr = (W / 2 + 1j * H / 2) + z * rot * (p - c)
        self.pen_screen = scr
        # keyframes: greedy, linear interpolation of (Z, roll, c) must keep the pen within CAM_TOL px
        keys = [0]
        i = 0
        while i < n - 1:
            j = i + 1
            while j + 1 < n:
                jj = j + 1
                f = (t[i : jj + 1] - t[i]) / (t[jj] - t[i])
                zi = z[i] + (z[jj] - z[i]) * f
                ci = c[i] + (c[jj] - c[i]) * f
                ti = th[i] + (th[jj] - th[i]) * f
                s_lin = (W / 2 + 1j * H / 2) + zi * np.exp(1j * np.radians(ti)) * (p[i : jj + 1] - ci)
                e1 = np.abs(s_lin - scr[i : jj + 1]).max()
                e2 = (np.abs(zi / z[i : jj + 1] - 1) * W / 2).max()
                if max(e1, e2) > CAM_TOL or t[jj] - t[i] > 1.5:
                    break
                j = jj
            keys.append(j)
            i = j
        self.ckeys = keys

    def window(self, t_idx):
        z = self.cz[t_idx]
        c = self.cc[t_idx]
        th = np.radians(self.cth[t_idx])
        ca, sa = np.abs(np.cos(th)), np.abs(np.sin(th))
        hw, hh = (self.W * ca + self.H * sa) / (2 * z), (self.W * sa + self.H * ca) / (2 * z)
        return c.real - hw, c.imag - hh, c.real + hw, c.imag + hh

    def ink_alpha(self, t):
        """Opacity of the ink group: it fades while the camera dives back in."""
        t = np.asarray(t, float)
        z = self.Z(t)
        a = np.ones_like(t)
        d = t >= self.tC
        a[d] = 1 - smooth(2.0, 9.0, z[d])
        return a

    def zseen(self, pts):
        """Highest zoom at which each world point is on screen while the ink is visible."""
        idx = np.where((self.cz > 1.5) & (self.ink_alpha(self.ct) > 0.02))[0][::2]
        out = np.ones(len(pts))
        if len(idx) == 0:
            return out
        x0, y0, x1, y1 = self.window(idx)
        sub = np.arange(0, len(pts), 4)
        px, py = pts.real[sub], pts.imag[sub]
        zz = np.ones(len(sub))
        for a in range(0, len(idx), 256):
            sl = slice(a, a + 256)
            inside = (px[:, None] >= x0[None, sl] - 2) & (px[:, None] <= x1[None, sl] + 2) & (py[:, None] >= y0[None, sl] - 2) & (py[:, None] <= y1[None, sl] + 2)
            zc = np.where(inside, self.cz[idx][None, sl], 1.0).max(axis=1)
            zz = np.maximum(zz, zc)
        out = np.interp(np.arange(len(pts)), sub, zz)
        return out

    def grid_boxes(self):
        boxes = {1: (0.0, 0.0, float(self.W), float(self.H))}
        for lvl, s, _, zmin in GRID[1:]:
            idx = np.where(self.cz >= zmin)[0]
            if len(idx) == 0:
                boxes[lvl] = None
                continue
            x0, y0, x1, y1 = self.window(idx)
            boxes[lvl] = (
                math.floor(x0.min() / s) * s - s, math.floor(y0.min() / s) * s - s,
                math.ceil(x1.max() / s) * s + s, math.ceil(y1.max() / s) * s + s,
            )
        return boxes

    def slow_times(self, step=0.1):
        ts = set([0.0, self.tA, self.tB, self.tC, self.T])
        for t in np.arange(0, self.tA, step):
            ts.add(round(float(t), 4))
        for t in np.arange(self.tC, self.T, step):
            ts.add(round(float(t), 4))
        return np.array(sorted(ts))

    def _kf(self, name, times, vals, prop):
        T = self.T
        out = [f"{fmt(t / T * 100, 4)}%{{{prop}:{v}}}" for t, v in zip(times, vals)]
        return f"@keyframes {name}{{{''.join(out)}}}"

    def camera_css(self):
        W, H, T = self.W, self.H, self.T
        idx = self.ckeys
        t = self.ct[idx]
        z = self.cz[idx]
        c = self.cc[idx]
        # close the loop with the t = 0 sample at 100%
        t = np.append(t, T)
        z = np.append(z, self.cz[0])
        c = np.append(c, self.cc[0])
        th = np.append(self.cth[idx], self.cth[0])
        css = []
        nc = max(4, math.ceil(math.log10(ZMAX * 10)))  # the camera centre to ~0.05 screen px at the deepest zoom
        cam = [
            f"translate({fmt(W / 2, 1)}px,{fmt(H / 2, 1)}px) scale({fmt(zz, 5)}) rotate({fmt(a, 3)}deg) translate({fmt(-cc.real, nc)}px,{fmt(-cc.imag, nc)}px)"
            for zz, cc, a in zip(z, c, th)
        ]
        css.append(self._kf("cam", t, cam, "transform"))
        # the pen grows on screen as Z^0.18 and the strokes as Z^0.1 at 120x; a deeper dive reaches the same size at ZMAX
        nw = 5 if ZMAX <= 120 else 7
        ep, ew = -(1 - 0.18 * GROW), -(1 - 0.1 * GROW)
        css.append(self._kf("pm", t, [fmt(zz ** ep, nw) for zz in z], "scale"))
        css.append(self._kf("cs", t, [fmt(1 / zz, 8) for zz in z], "--s"))  # the chain's line width, 1 / zoom
        css.append(self._kf("iw", t, [fmt(2.1 * zz ** ew, nw) for zz in z], "stroke-width"))
        css.append(self._kf("cw", t, [fmt(2.9 * zz ** ew, nw) for zz in z], "stroke-width"))
        css.append(self._kf("iwm", t, [fmt(4.4 * zz ** ew, nw) for zz in z], "stroke-width"))
        css.append(self._kf("cwm", t, [fmt(6.0 * zz ** ew, nw) for zz in z], "stroke-width"))
        st = self.slow_times()
        sz = self.Z(st)
        fd = list(self.ink_alpha(st))
        fd[-1] = 0.0
        css.append(self._kf("fd", st, [fmt(v, 3) for v in fd], "opacity"))
        g = smooth(1.03, 1.8, sz)
        for lvl, s, base, _ in GRID:
            sp = s * sz
            a = base * g * smooth(7, 40, sp) * (1 - 0.5 * smooth(800, 6000, sp))
            css.append(self._kf(f"g{lvl}", st, [fmt(v, 3) for v in a], "stroke-opacity"))
        css.append(self._kf("vf", st, [fmt(0.6 * v, 3) for v in smooth(1.04, 2.5, sz)], "opacity"))
        css.append(self._kf("wl", st, [fmt(1 - v, 3) for v in smooth(1.05, 1.9, sz)], "opacity"))
        zt, zb = self.ruler
        y = zb - (zb - zt) * np.log10(sz) / math.log10(ZMAX)
        css.append(self._kf("zk", st, [f"0px {fmt(v, 2)}px" for v in y], "translate"))
        css.append(self._kf("zq", st, [fmt(0.55 + 0.45 * v, 3) for v in smooth(1.04, 2.0, sz)], "opacity"))
        return css

    def timer_css(self, tol=0.05):
        """The shared clock --t, animated once; every circle turns calc(var(--t) * dk / TS turn), i.e. dk * tau turns.

        Browsers round a custom property when they substitute var(): WebKit to 6 decimals, Chrome to 6 significant
        digits. So --t is TS * tau in the first half of the loop and TS * (tau - 1) in the second (whole turns don't
        show), switching mid-way through the writing at 1x: wherever the camera is close, |--t| is small and its 6
        decimals resolve tau to 5e-11. Linear keyframes, as many as needed to follow the warp's tau(t) within `tol`
        px along the pen's path on screen."""
        T = self.T
        t, tau, p = self.ct, self.tau(self.ct), self.cp
        px = self.cz * np.abs(np.gradient(p)) / np.maximum(np.abs(np.gradient(tau)), 1e-15)  # screen px per unit of tau
        n = len(t)
        sw = int(np.searchsorted(t, (self.tA + self.tB) / 2))  # the switch, in the middle of the writing (Z = 1)
        keys = set()
        for i0, i1 in ((0, sw), (sw, n - 1)):
            keys.add(i0)
            i = i0
            while i < i1:
                j = i + 1
                while j + 1 <= i1:
                    jj = j + 1
                    f = (t[i : jj + 1] - t[i]) / (t[jj] - t[i])
                    err = (px[i : jj + 1] * np.abs(tau[i] + (tau[jj] - tau[i]) * f - tau[i : jj + 1])).max()
                    if err > tol:
                        break
                    j = jj
                keys.add(j)
                i = j
        out = []
        for k in sorted(keys):
            if k == sw:
                out.append(f"{fmt(t[k] / T * 100, 4)}%{{--t:{fmt(TS * tau[k], 6)};animation-timing-function:step-end}}")
                t2 = round(t[k] / T * 100, 4) + 0.0001
                out.append(f"{fmt(t2, 4)}%{{--t:{fmt(TS * (float(self.tau(np.array([t2 * T / 100]))[0]) - 1), 6)}}}")
            else:
                out.append(f"{fmt(t[k] / T * 100, 4)}%{{--t:{fmt(TS * (tau[k] - (k > sw)), 6)}}}")
        out.append("100%{--t:0}")
        return [f"@keyframes tt{{{''.join(out)}}}"]

    def hud_css(self, barw):
        """The t-rule's dot follows tau exactly (the warp's knots and timing curves)."""
        W, H, T = self.W, self.H, self.T
        bx, by = (W - barw) / 2, H - 50
        out = []
        for j, (tk, tauk) in enumerate(zip(self.kt, self.ktau)):
            s = f"{fmt(tk / T * 100, 4)}%{{translate:{fmt(bx + barw * tauk, 2)}px {by}px"
            if j < len(self.kbez) and self.kbez[j]:
                s += f";animation-timing-function:{self.kbez[j]}"
            out.append(s + "}")
        return [f"@keyframes sw{{{''.join(out)}}}"]

    def bucket_css(self, bk, theme):
        """Per size bucket: arm colour (tinted by depth, alpha in the colour) and the ring's extra opacity.

        The depth tint runs from the biggest bucket down to bucket 0, or deeper if the dive shows smaller circles
        (bigger than where arms start to fade in there); buckets below that share the last colour."""
        st = self.slow_times(0.125)
        sz = self.Z(st)
        ids = bk["ids"]
        low = min([0] + [b for b in ids if bk["rep"][b] * ZMAX >= ARM_IN[0] * float(fade(ZMAX)) * 1.5])
        ramp = sorted({b for b in ids if b >= low} | {low}, reverse=True)
        css = []
        for b in ids:
            r = bk["rep"][b]
            f = ramp.index(b) / max(1, len(ramp) - 1) if b in ramp else 1.0
            col = tint(theme["depth"], f)
            arm = theme["arm_a"] * arm_alpha(sz * r, fade(sz))
            ext = theme["ring_a"] / theme["arm_a"] * ring_extra(sz * r, fade(sz))
            a0 = theme["arm_a"] * float(arm_alpha(r))
            e0 = theme["ring_a"] / theme["arm_a"] * float(ring_extra(r))
            css.append(f".q{bname(b)}{{color:{col}{round(a0 * 255):02x};stroke-opacity:{fmt(e0, 3)};animation-name:qa{bname(b)}}}")
            kf = [
                f"{fmt(t / self.T * 100, 3)}%{{color:{col}{round(av * 255):02x};stroke-opacity:{fmt(ev, 3)}}}"
                for t, av, ev in zip(st, arm, ext)
            ]
            css.append(f"@keyframes qa{bname(b)}{{{''.join(kf)}}}")
        return "\n".join(css)

    def scalebar_css(self, x0):
        """A Powers-of-Ten scale bar: the longest power of ten (in plate px) that fits in SB_MAX on screen."""
        T = self.T
        tg = np.arange(0, T, 1 / 200)
        z = self.Z(tg)
        e = np.floor(np.log10(SB_MAX / z) + 1e-9)
        switches = [i for i in range(1, len(tg)) if e[i] != e[i - 1]]
        st = list(self.slow_times(0.1))
        eps = 0.0004
        for i in switches:
            ts = (tg[i - 1] + tg[i]) / 2
            st += [ts - eps, ts + eps]
        st = np.array(sorted(set(round(float(x), 5) for x in st)))
        sz = self.Z(st)
        se = np.floor(np.log10(SB_MAX / sz) + 1e-9)
        L = 10 ** se * sz
        css = [self._kf("sbl", st, [f"{fmt(v, 3)} 1" for v in L], "scale")]
        css.append(self._kf("sbt", st, [f"{fmt(x0 + v, 2)}px 0px" for v in L], "translate"))
        for lvl in sb_levels():
            vis = (se == lvl).astype(float)
            out = []
            for i, (t, v) in enumerate(zip(st, vis)):
                if i == 0 or i == len(st) - 1 or v != vis[i - 1]:
                    out.append(f"{fmt(t / T * 100, 4)}%{{opacity:{int(v)};animation-timing-function:step-end}}")
            out.append(f"100%{{opacity:{int(vis[0])}}}")
            css.append(f"@keyframes sb{bname(lvl)}{{{''.join(out)}}}")
        return css

    def report(self):
        W, H = self.W, self.H
        d = self.pen_screen - (W / 2 + 1j * H / 2)
        zoomed = self.cz > 1.5
        print(f"T = {self.T:.2f} s  (A {self.tA:.2f}, B ends {self.tB:.2f}, C ends {self.tC:.2f})  tauA = {self.tauA:.3f}  hold speed bh = {self.bh:.3f}")
        print(f"knots {len(self.kt)}, hermite tau error {self.knot_err:.2e}, camera keyframes {len(self.ckeys)}")
        print(f"pen off-centre while zoomed (Z>1.5): max |dx| {np.abs(d.real[zoomed]).max():.0f} px, max |dy| {np.abs(d.imag[zoomed]).max():.0f} px")
        inside = (np.abs(d.real) < W / 2 - 20) & (np.abs(d.imag) < H / 2 - 20)
        print(f"pen on screen {inside.mean() * 100:.1f}% of the loop; dive {ZMAX:g}x")
