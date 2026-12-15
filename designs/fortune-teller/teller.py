"""The paper fortune teller as a small 3D model: four beaks, two halves that hinge open.

World axes: x to the right, y towards the viewer, z up. The four beaks sit in the quadrants (sx, sy) with
sx, sy in {-1, +1}. Closed, every beak is a pyramid on the apex P = (0, 0, H): two outer faces (the coloured
square, creased along its diagonal P-K) and two inner faces in the planes x = 0 and y = 0 (the numbered
triangles, pressed against the neighbours'). Opening side to side turns the right half (sx = +1) about the
y axis and the left half the other way; opening front to back turns the front and back halves about x.
"""
import math

import numpy as np

# Closed, the paper's lengths fix the shape exactly (unit: half the folded square's side). Each beak's coloured
# square (side 1) is creased along its diagonal P-K; each numbered triangle is P-Q-S with legs 1 and P-Q = sqrt 2.
R2 = math.sqrt(2)
H = R2  # the apex P
S = R2 / 2  # the side points S sit at (S, 0, S): 1 from P and from Q
KK = 2 * R2 / 3  # the pocket corner K = (KK, KK, KK): 1 from both side points, sqrt 2 from P
HINGE = 0.0  # height of the axis each half turns about


def beak_points(sx, sy):
    P = np.array([0.0, 0.0, H])
    Q = np.array([0.0, 0.0, 0.0])
    SX = np.array([sx * S, 0.0, S])
    SY = np.array([0.0, sy * S, S])
    K = np.array([sx * KK, sy * KK, KK])
    return {"P": P, "Q": Q, "SX": SX, "SY": SY, "K": K}


# Faces of one beak, as vertex names. "ox"/"oy": the outer faces on the x and y sides; "ix": the inner face in
# the plane x = 0 (seen when it opens side to side); "iy": the inner face in the plane y = 0 (front to back).
FACES = {"ox": ("P", "SX", "K"), "oy": ("P", "K", "SY"), "ix": ("P", "Q", "SY"), "iy": ("P", "Q", "SX")}
BEAKS = [(-1, -1), (1, -1), (-1, 1), (1, 1)]  # back row first: it is drawn first


def rot_y(theta):
    c, s = math.cos(theta), math.sin(theta)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_x(phi):
    # +phi takes the apex (0, 0, H) towards +y
    c, s = math.cos(phi), math.sin(phi)
    return np.array([[1, 0, 0], [0, c, s], [0, -s, c]])


def place(sx, sy, ax, ay, hinge=None):
    """World points of beak (sx, sy) when the teller is open by ax (side to side) and ay (front to back).

    Each half turns about a horizontal axis at height `hinge` through the middle; the side points it shares
    with the other half (SY when it opens side to side, SX front to back) stay put, so the paper never tears.
    """
    h = HINGE if hinge is None else hinge
    o = np.array([0.0, 0.0, h])
    pts = beak_points(sx, sy)
    Ry, Rx = rot_y(sx * ax), rot_x(sy * ay)
    out = {}
    for k, v in pts.items():
        w = v
        if k != "SY":
            w = Ry @ (w - o) + o
        if k != "SX":
            w = Rx @ (w - o) + o
        out[k] = w
    if h > 0:  # the bottom centre is shared by all four beaks
        out["Q"] = pts["Q"]
    return out


class Camera:
    def __init__(self, elev_deg, az_deg, scale, cx, cy):
        e, a = math.radians(elev_deg), math.radians(az_deg)
        rz = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        # camera frame: u (screen right), v (screen down), w (towards the camera)
        tilt = np.array([[1, 0, 0], [0, math.sin(e), -math.cos(e)], [0, math.cos(e), math.sin(e)]])
        self.M = tilt @ rz
        self.scale, self.cx, self.cy = scale, cx, cy

    def cam(self, p):
        return self.M @ p

    def screen(self, p):
        c = self.M @ p
        return np.array([self.cx + self.scale * c[0], self.cy + self.scale * c[1]])

    def toward(self):
        """World direction pointing at the camera."""
        return self.M.T @ np.array([0.0, 0.0, 1.0])


def face_frames(ax, ay):
    """For every beak and face: the world vertices and the outward normal at opening (ax, ay)."""
    out = {}
    for sx, sy in BEAKS:
        world = place(sx, sy, ax, ay)
        centre = sum(world[k] for k in ("P", "Q", "SX", "SY", "K")) / 5
        for f, names in FACES.items():
            v = [world[n] for n in names]
            n = np.cross(v[1] - v[0], v[2] - v[0])
            n /= np.linalg.norm(n)
            if np.dot(n, (v[0] + v[1] + v[2]) / 3 - centre) < 0:
                n = -n
            out[(sx, sy, f)] = (v, n)
    return out


def beak_order(cam):
    """The beaks from the farthest to the nearest (painter's order), judged closed."""
    def depth(b):
        pts = beak_points(*b)
        return float(cam.cam(sum(pts.values()) / len(pts))[2])
    return sorted(BEAKS, key=depth)


def ease(u):
    u = min(1.0, max(0.0, u))
    return 4 * u ** 3 if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2
