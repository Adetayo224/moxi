# Occupancy grid mapping with scan to map matching (pure Python + numpy + scipy)
import math, threading, time
import numpy as np
from scipy.ndimage import distance_transform_edt
import config as C

L_OCC, L_FREE, L_MIN, L_MAX = 0.9, -0.35, -4.0, 6.0


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def compose(p, d):
    """pose p plus a motion d given in the frame of p"""
    c, s = math.cos(p[2]), math.sin(p[2])
    return (p[0] + c * d[0] - s * d[1], p[1] + s * d[0] + c * d[1], wrap(p[2] + d[2]))


def relative(a, b):
    """motion from pose a to pose b, in the frame of a"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    c, s = math.cos(a[2]), math.sin(a[2])
    return (c * dx + s * dy, -s * dx + c * dy, wrap(b[2] - a[2]))


class Grid:
    def __init__(self, size=C.MAP_SIZE, res=C.MAP_RES):
        self.res = res
        self.n = int(round(size / res))
        self.origin = -size / 2.0                 # world x and y of the corner of cell (0, 0)
        self.log = np.zeros((self.n, self.n), np.float32)   # [iy, ix]
        self.field = np.zeros((self.n, self.n), np.float32)
        self.version = 0
        self.lock = threading.Lock()

    def to_cell(self, x, y):
        return (np.floor((x - self.origin) / self.res).astype(np.int64),
                np.floor((y - self.origin) / self.res).astype(np.int64))

    def inside(self, ix, iy):
        return (ix >= 0) & (iy >= 0) & (ix < self.n) & (iy < self.n)

    def occupied(self):
        return self.log > 0.6

    def known(self):
        return np.abs(self.log) > 0.3

    def update(self, pose, pts):
        """pts: Mx2 hit points in the robot frame. Rays start at the lidar."""
        if len(pts) == 0:
            return
        c, s = math.cos(pose[2]), math.sin(pose[2])
        sx, sy = pose[0] + c * C.LIDAR_X, pose[1] + s * C.LIDAR_X
        wx = pose[0] + c * pts[:, 0] - s * pts[:, 1]
        wy = pose[1] + s * pts[:, 0] + c * pts[:, 1]
        dx, dy = wx - sx, wy - sy
        d = np.hypot(dx, dy)
        step = self.res * 0.5
        nmax = int(d.max() / step) + 1
        t = np.arange(nmax) * step                       # distance along the ray
        tt = t[None, :]
        valid = tt < (d[:, None] - self.res)              # free space stops one cell before the hit
        fx = sx + dx[:, None] / d[:, None] * tt
        fy = sy + dy[:, None] / d[:, None] * tt
        fx, fy = fx[valid], fy[valid]
        fix, fiy = self.to_cell(fx, fy)
        hix, hiy = self.to_cell(wx, wy)
        with self.lock:
            m = self.inside(fix, fiy)
            free = np.unique(fiy[m] * self.n + fix[m])
            m = self.inside(hix, hiy)
            hit = np.unique(hiy[m] * self.n + hix[m])
            flat = self.log.reshape(-1)
            flat[free] += L_FREE
            flat[hit] += L_OCC - L_FREE * np.isin(hit, free)
            np.clip(self.log, L_MIN, L_MAX, out=self.log)
            occ = self.log > 0.6
            dist = distance_transform_edt(~occ) * self.res if occ.any() else np.full(self.log.shape, 9.0)
            self.field = np.exp(-(dist ** 2) / (2 * 0.06 ** 2)).astype(np.float32)
            self.version += 1

    def score(self, poses, pts):
        """poses: Kx3, pts: Mx2 (robot frame, already lidar shifted). Returns K scores."""
        c, s = np.cos(poses[:, 2])[:, None], np.sin(poses[:, 2])[:, None]
        wx = poses[:, 0:1] + c * pts[None, :, 0] - s * pts[None, :, 1]
        wy = poses[:, 1:2] + s * pts[None, :, 0] + c * pts[None, :, 1]
        ix, iy = self.to_cell(wx, wy)
        ok = self.inside(ix, iy)
        ix, iy = np.where(ok, ix, 0), np.where(ok, iy, 0)
        v = self.field[iy, ix] * ok
        return v.sum(axis=1)

    def match(self, guess, pts, xy=0.15, th=0.14, steps=((0.03, 0.02), (0.01, 0.006))):
        best = np.array(guess, float)
        with self.lock:
            for i, (dxy, dth) in enumerate(steps):
                rx = xy if i == 0 else steps[i - 1][0]
                rt = th if i == 0 else steps[i - 1][1]
                ox = np.arange(-rx, rx + 1e-9, dxy)
                ot = np.arange(-rt, rt + 1e-9, dth)
                gx, gy, gt = np.meshgrid(ox, ox, ot, indexing="ij")
                cand = np.stack([best[0] + gx.ravel(), best[1] + gy.ravel(), best[2] + gt.ravel()], 1)
                sc = self.score(cand, pts)
                best = cand[int(np.argmax(sc))]
                top = sc.max()
        return (float(best[0]), float(best[1]), wrap(float(best[2]))), float(top) / max(1, len(pts))

    def clear(self):
        with self.lock:
            self.log[:] = 0
            self.field[:] = 0
            self.version += 1


class Slam:
    """Keeps the robot pose in the map. Odometry predicts, the lidar scan corrects."""

    def __init__(self, robot, odom):
        self.robot, self.odom = robot, odom
        self.grid = Grid()
        self.pose = (0.0, 0.0, 0.0)          # map pose at the last scan
        self.odom_at = odom.pose             # odometry pose at the last scan
        self.locked = False                  # True: localise only, do not change the map
        self.quality = 0.0
        self.scan_world = np.zeros((0, 2))
        self.scan_robot = np.zeros((0, 2))
        self.last_map_pose = None
        self.last_map_t = 0.0
        self.lock = threading.Lock()
        self._reloc = None
        threading.Thread(target=self._loop, daemon=True).start()

    def current_pose(self):
        """map pose now = map pose at last scan plus odometry since then"""
        with self.lock:
            return compose(self.pose, relative(self.odom_at, self.odom.pose))

    def set_pose(self, pose, search=True):
        with self.lock:
            self.pose = tuple(pose)
            self.odom_at = self.odom.pose
            self._reloc = search

    def _points(self):
        ang, r = self.robot.lidar.scan()
        m = (r > C.LIDAR_MIN_RANGE) & (r < C.LIDAR_MAX_RANGE)
        ang, r = ang[m], r[m]
        if len(r) == 0:
            return np.zeros((0, 2))
        # keep about one point per degree
        key = np.round(np.degrees(ang)).astype(int)
        _, first = np.unique(key, return_index=True)
        ang, r = ang[first], r[first]
        pts = np.stack([C.LIDAR_X + r * np.cos(ang), r * np.sin(ang)], 1)
        body = (np.abs(pts[:, 0]) < C.ROBOT_LENGTH / 2 + 0.02) & (np.abs(pts[:, 1]) < C.ROBOT_WIDTH / 2 + 0.02)
        return pts[~body]

    def _loop(self):
        while True:
            time.sleep(0.1)
            try:
                self.step()
            except Exception as e:
                print("slam error:", e)

    def step(self):
        pts = self._points()
        if len(pts) < 30:
            return
        with self.lock:
            odom_now = self.odom.pose
            guess = compose(self.pose, relative(self.odom_at, odom_now))
            reloc = self._reloc
            self._reloc = None
        empty = self.grid.version == 0
        if empty:
            new, q = guess, 1.0
        elif reloc:
            new, q = self.grid.match(guess, pts[::2], xy=0.4, th=0.4, steps=((0.05, 0.035), (0.02, 0.01), (0.01, 0.005)))
        else:
            new, q = self.grid.match(guess, pts[::2])
            if q < 0.25:                      # poor match, trust odometry
                new = guess
        with self.lock:
            self.pose = new
            self.odom_at = odom_now
            self.quality = q
            c, s = math.cos(new[2]), math.sin(new[2])
            self.scan_robot = pts
            self.scan_world = np.stack([new[0] + c * pts[:, 0] - s * pts[:, 1], new[1] + s * pts[:, 0] + c * pts[:, 1]], 1)
        if self.locked and not empty:
            return
        moved = self.last_map_pose is None or math.hypot(new[0] - self.last_map_pose[0], new[1] - self.last_map_pose[1]) > 0.04 \
            or abs(wrap(new[2] - self.last_map_pose[2])) > 0.05
        if moved or time.time() - self.last_map_t > 1.0:
            if q >= 0.25 or empty:
                self.grid.update(new, pts)
                self.last_map_pose, self.last_map_t = new, time.time()


class Odometry:
    """Wheel encoders for distance, gyro for turning (encoders if the IMU is off)."""

    def __init__(self, robot):
        self.robot = robot
        self.pose = (0.0, 0.0, 0.0)
        self.v = 0.0
        self.w = 0.0
        self.m_per_tick = math.pi * C.WHEEL_DIAMETER / C.TICKS_PER_REV
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        tl, tr = self.robot.ticks()
        last = time.time()
        while True:
            time.sleep(0.02)
            now = time.time()
            dt, last = now - last, now
            nl, nr = self.robot.ticks()
            dl, dr = (nl - tl) * self.m_per_tick, (nr - tr) * self.m_per_tick
            tl, tr = nl, nr
            ds = (dl + dr) / 2
            g = self.robot.gyro()
            dth = g * dt if g is not None else (dr - dl) / C.TRACK
            x, y, th = self.pose
            mid = th + dth / 2
            self.pose = (x + ds * math.cos(mid), y + ds * math.sin(mid), wrap(th + dth))
            self.v, self.w = ds / dt, dth / dt
