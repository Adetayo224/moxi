# Simple simulator so the whole stack can run on a laptop: python3 app.py --sim
import math, threading, time
import numpy as np
import config as C

# rooms and a few boxes, as line segments (x1, y1, x2, y2) in metres
WALLS = [
    (-2, -1.5, 4, -1.5), (4, -1.5, 4, 2.5), (4, 2.5, -2, 2.5), (-2, 2.5, -2, -1.5),
    (1.2, -1.5, 1.2, 0.6), (1.2, 1.4, 1.2, 2.5),                     # wall with a door
    (-0.8, 1.2, -0.3, 1.2), (-0.3, 1.2, -0.3, 1.7), (-0.3, 1.7, -0.8, 1.7), (-0.8, 1.7, -0.8, 1.2),   # box
    (2.4, -0.4, 3.0, -0.4), (3.0, -0.4, 3.0, 0.3), (3.0, 0.3, 2.4, 0.3), (2.4, 0.3, 2.4, -0.4),       # box
]
SEG = np.array(WALLS, float)


class SimLidar:
    def __init__(self, robot):
        self.robot = robot
        self.ok, self.port, self.fmt, self.pps = True, "simulator", "sim", 3600

    def scan(self, max_age=0.15):
        x, y, th = self.robot.true_pose
        lx, ly = x + C.LIDAR_X * math.cos(th), y + C.LIDAR_X * math.sin(th)
        ang = np.radians(np.arange(0, 360, 1.0))
        dx, dy = np.cos(ang + th), np.sin(ang + th)
        x1, y1, x2, y2 = SEG.T
        ex, ey = x2 - x1, y2 - y1
        den = dx[:, None] * ey[None] - dy[:, None] * ex[None]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = ((x1 - lx)[None] * ey[None] - (y1 - ly)[None] * ex[None]) / den
            u = ((x1 - lx)[None] * dy[:, None] - (y1 - ly)[None] * dx[:, None]) / den
        hit = (t > 0) & (u >= 0) & (u <= 1) & np.isfinite(t)
        t = np.where(hit, t, np.inf).min(axis=1)
        m = np.isfinite(t) & (t < 8.0)
        r = t[m] + np.random.normal(0, 0.01, m.sum())
        return ang[m], r


class SimRobot:
    def __init__(self):
        self.true_pose = (0.0, 0.0, 0.0)
        self.pwm = (0.0, 0.0)
        self.tl = self.tr = 0
        self.rate = 0.0
        self.lidar = SimLidar(self)
        self.imu = type("I", (), {"ok": True, "data": {"ok": True, "gz": 0.0}})()
        self._dl = self._dr = 0.0
        threading.Thread(target=self._loop, daemon=True).start()

    def set_pwm(self, l, r):
        self.pwm = (l, r)

    def ticks(self):
        return self.tl, self.tr

    def gyro(self):
        return self.rate

    @staticmethod
    def _speed(p):
        if abs(p) < C.MIN_PWM:
            return 0.0
        return math.copysign(C.MAX_WHEEL_SPEED * (abs(p) - C.MIN_PWM) / (100 - C.MIN_PWM), p)

    def _free(self, x, y):
        x1, y1, x2, y2 = SEG.T
        ex, ey = x2 - x1, y2 - y1
        t = np.clip(((x - x1) * ex + (y - y1) * ey) / (ex * ex + ey * ey), 0, 1)
        d = np.hypot(x1 + t * ex - x, y1 + t * ey - y)
        return d.min() > 0.11

    def _loop(self):
        dt = 0.01
        mpt = math.pi * C.WHEEL_DIAMETER / C.TICKS_PER_REV
        while True:
            time.sleep(dt)
            vl, vr = self._speed(self.pwm[0]) * 0.97, self._speed(self.pwm[1]) * 1.02
            v, w = (vl + vr) / 2, (vr - vl) / 0.27
            x, y, th = self.true_pose
            nx, ny = x + v * math.cos(th) * dt, y + v * math.sin(th) * dt
            if not self._free(nx, ny):
                nx, ny, v = x, y, 0.0
            self.true_pose = (nx, ny, (th + w * dt + math.pi) % (2 * math.pi) - math.pi)
            self.rate = w + np.random.normal(0, 0.01) + 0.003
            self._dl += vl * dt / mpt
            self._dr += vr * dt / mpt
            self.tl, self.tr = int(self._dl), int(self._dr)
            if (vl or vr) and np.random.rand() < 0.02:
                self._dl += np.random.normal(0, 2)

    def close(self):
        pass
