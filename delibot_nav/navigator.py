# Drives the robot: manual hold to drive, or autonomous goal with final heading
import math, threading, time
import numpy as np
import config as C
from planner import plan
from slam import wrap


class Navigator:
    def __init__(self, robot, slam, odom):
        self.robot, self.slam, self.odom = robot, slam, odom
        self.lock = threading.Lock()
        self.mode = "idle"           # idle, manual, planning, driving, turning, blocked
        self.msg = "Ready"
        self.goal = None             # (x, y, heading or None)
        self.goal_name = None
        self.path = []
        self.keys = {}
        self.manual_speed = 50
        self.manual_t = 0.0
        self.cur = [0.0, 0.0]        # current wheel pwm (left, right)
        self.blocked_since = None
        self.last_plan = 0.0
        self.need_plan = False
        self.joy_lr = (0.0, 0.0)
        self.joy_t = 0.0
        self.on_event = None         # called as on_event(kind, name): arrived, failed, blocked
        self.said_blocked = False
        threading.Thread(target=self._loop, daemon=True).start()

    # ---------- commands from the web page ----------
    def manual(self, keys, speed):
        with self.lock:
            self.keys = dict(keys)
            self.manual_speed = max(10, min(100, int(speed)))
            self.manual_t = time.time()
            if any(self.keys.values()):
                if self.goal is not None:
                    self.msg = "Goal cancelled by manual drive"
                self.goal, self.path, self.mode = None, [], "manual"

    def joy(self, left, right):
        """PS4 controller: wheel percents. Zero for both hands control back."""
        with self.lock:
            self.joy_lr = (float(left), float(right))
            self.joy_t = time.time()
            if left or right:
                if self.goal is not None:
                    self.msg = "Goal cancelled by the controller"
                self.goal, self.path, self.mode = None, [], "controller"
            elif self.mode == "controller":
                self.mode = "idle"

    def _event(self, kind, name):
        if self.on_event:
            threading.Thread(target=self.on_event, args=(kind, name), daemon=True).start()

    def go(self, x, y, heading=None, name=None):
        with self.lock:
            self.goal = (x, y, heading)
            self.goal_name = name
            self.path = []
            self.mode = "planning"
            self.need_plan = True
            self.blocked_since = None
            self.said_blocked = False
            self.msg = f"Going to {name}" if name else "Going to the selected point"

    def stop(self):
        with self.lock:
            self.goal, self.path, self.mode, self.msg = None, [], "idle", "Stopped"

    # ---------- helpers ----------
    @staticmethod
    def _ramp(cur, tgt, up=6.0, down=12.0):
        step = down if (abs(tgt) < abs(cur) or cur * tgt < 0) else up
        return tgt if abs(tgt - cur) <= step else cur + (step if tgt > cur else -step)

    def _vw_to_pwm(self, v, w):
        vl, vr = v - w * C.TRACK / 2, v + w * C.TRACK / 2
        out = []
        spin = abs(v) < 0.02 and abs(w) > 0.05
        for s in (vl, vr):
            if abs(s) < 0.005:
                out.append(0.0)
                continue
            p = C.MIN_PWM + (100 - C.MIN_PWM) * min(1.0, abs(s) / C.MAX_WHEEL_SPEED)
            if spin:
                p = max(p, C.TURN_PWM)
            out.append(math.copysign(p, s))
        return out

    def _front_clear(self, v):
        """True if no lidar point sits in the strip the body will drive through."""
        pts = self.slam.scan_robot
        if len(pts) == 0:
            return True
        half_w = C.ROBOT_WIDTH / 2 + 0.03
        front = C.ROBOT_LENGTH / 2
        if v >= 0:
            m = (pts[:, 0] > front - 0.02) & (pts[:, 0] < front + C.STOP_DIST) & (np.abs(pts[:, 1]) < half_w)
        else:
            m = (pts[:, 0] < -front + 0.02) & (pts[:, 0] > -front - C.STOP_DIST) & (np.abs(pts[:, 1]) < half_w)
        return not m.any()

    # ---------- main loop, 20 Hz ----------
    def _loop(self):
        while True:
            time.sleep(0.05)
            try:
                tgt = self._step()
            except Exception as e:
                print("nav error:", e)
                tgt = (0.0, 0.0)
            self.cur = [self._ramp(self.cur[0], tgt[0]), self._ramp(self.cur[1], tgt[1])]
            if tgt == (0.0, 0.0) and max(abs(self.cur[0]), abs(self.cur[1])) < C.MIN_PWM:
                self.cur = [0.0, 0.0]
            self.robot.set_pwm(*self.cur)

    def _step(self):
        with self.lock:
            mode = self.mode
            if mode == "controller":
                if time.time() - self.joy_t > 0.5:
                    self.mode = "idle"
                    return (0.0, 0.0)
                return self.joy_lr
            if mode == "manual":
                if time.time() - self.manual_t > C.MANUAL_WATCHDOG or not any(self.keys.values()):
                    self.mode = "idle"
                    return (0.0, 0.0)
                k, spd = self.keys, self.manual_speed
                v = int(bool(k.get("up"))) - int(bool(k.get("down")))
                w = int(bool(k.get("left"))) - int(bool(k.get("right")))
                if v < 0:
                    w = -w
                if v == 0:
                    l, r = -w * 0.7, w * 0.7
                else:
                    l, r = v - w * 0.6, v + w * 0.6
                    m = max(1.0, abs(l), abs(r))
                    l, r = l / m, r / m
                return (spd * l, spd * r)
            if self.goal is None:
                return (0.0, 0.0)
            goal = self.goal
        pose = self.slam.current_pose()

        if self.need_plan or (mode == "driving" and time.time() - self.last_plan > 3.0):
            self.need_plan = False
            self.last_plan = time.time()
            path, why = plan(self.slam.grid, pose[:2], goal[:2])
            with self.lock:
                if self.goal is None:
                    return (0.0, 0.0)
                if path is None:
                    if mode == "planning":
                        self.mode, self.goal, self.msg = "idle", None, "Cannot reach it: " + why
                        self._event("failed", self.goal_name)
                        return (0.0, 0.0)
                else:
                    self.path = path
                    if mode == "planning":
                        self.mode = mode = "driving"

        dist = math.hypot(goal[0] - pose[0], goal[1] - pose[1])
        if mode in ("driving", "blocked") and dist < C.GOAL_TOL:
            with self.lock:
                self.mode = mode = "turning"
                self.path = []
        if mode == "turning":
            if goal[2] is None:
                return self._arrive()
            err = wrap(goal[2] - pose[2])
            if abs(err) < math.radians(C.HEADING_TOL_DEG):
                return self._arrive()
            w = math.copysign(min(C.MAX_TURN, max(0.35, 1.5 * abs(err))), err)
            return tuple(self._vw_to_pwm(0.0, w))
        if mode not in ("driving", "blocked"):
            return (0.0, 0.0)

        v, w = self._pursuit(pose, dist)
        if not self._front_clear(v) and abs(v) > 0.01:
            with self.lock:
                if self.blocked_since is None:
                    self.blocked_since = time.time()
                self.mode = "blocked"
                waited = time.time() - self.blocked_since
                self.msg = "Something is in front, waiting"
                if not self.said_blocked and waited > 1.0:
                    self.said_blocked = True
                    self._event("blocked", self.goal_name)
                if waited > 1.5:
                    self.need_plan = True          # plan around it with the new map
                if waited > 15:
                    self.mode, self.goal, self.path, self.msg = "idle", None, [], "Blocked, goal cancelled"
                    self._event("failed", self.goal_name)
            return (0.0, 0.0)
        with self.lock:
            if self.mode == "blocked":
                self.mode = "driving"
                self.msg = f"Going to {self.goal_name}" if self.goal_name else "Going to the selected point"
            self.blocked_since = None
        return tuple(self._vw_to_pwm(v, w))

    def _arrive(self):
        with self.lock:
            self.msg = f"Arrived at {self.goal_name}" if self.goal_name else "Arrived"
            self.mode, self.goal, self.path = "idle", None, []
            self._event("arrived", self.goal_name)
        return (0.0, 0.0)

    def _pursuit(self, pose, dist):
        path = self.path
        if len(path) < 2:
            tx, ty = self.goal[0], self.goal[1]
        else:
            p = np.array(path)
            d = np.hypot(p[:, 0] - pose[0], p[:, 1] - pose[1])
            i = int(np.argmin(d))
            with self.lock:
                self.path = path[i:]           # drop the part already driven
            p, d = p[i:], d[i:]
            ahead = np.nonzero(d >= C.LOOKAHEAD)[0]
            tx, ty = p[ahead[0]] if len(ahead) else p[-1]
        ang = wrap(math.atan2(ty - pose[1], tx - pose[0]) - pose[2])
        if abs(ang) > math.radians(50):        # face the path first
            return 0.0, math.copysign(min(C.MAX_TURN, max(0.4, 1.5 * abs(ang))), ang)
        ld = max(0.1, math.hypot(tx - pose[0], ty - pose[1]))
        v = C.MAX_SPEED * max(0.3, math.cos(ang))
        v = min(v, 0.06 + 0.6 * dist)
        w = 2.0 * v * math.sin(ang) / ld
        w = max(-C.MAX_TURN, min(C.MAX_TURN, w))
        return v, w

    def state(self):
        with self.lock:
            return {"mode": self.mode, "msg": self.msg, "goal": self.goal, "goal_name": self.goal_name,
                    "path": [[round(x, 3), round(y, 3)] for x, y in self.path[::2]],
                    "pwm": [round(self.cur[0]), round(self.cur[1])]}
