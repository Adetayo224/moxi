# PS4 controller over Bluetooth. It always wins over autonomous driving.
# Left stick = drive, right stick = steer, D pad = slow moves, R1 / L1 = speed limit,
# Circle = stop everything, Triangle = go to the place called "home",
# Cross = talk to Delibot (same as saying "Hey Delibot"), Options = face or camera on the screen.
import glob, os, select, struct, threading, time
import config as C

DEAD = getattr(C, "PAD_DEAD", 0.10)


def find_pad():
    """the js device of the controller sticks, not its motion sensor or touchpad"""
    for js in sorted(glob.glob("/dev/input/js*")):
        try:
            name = open(f"/sys/class/input/{os.path.basename(js)}/device/name").read().strip()
        except Exception:
            name = ""
        if "Motion" in name or "Touchpad" in name:
            continue
        return js, name
    return None, ""


def stick(v):
    v = v / 32767.0
    if abs(v) < DEAD:
        return 0.0
    return (abs(v) - DEAD) / (1 - DEAD) * (1 if v > 0 else -1)


class Pad:
    def __init__(self, nav):
        self.nav = nav
        self.connected = False
        self.name = ""
        self.limit = float(getattr(C, "PAD_LIMIT", 60))
        self.on_button = None          # on_button(name) for cross, triangle, options
        self.axes = {i: 0 for i in range(8)}
        self.active = False
        threading.Thread(target=self._loop, daemon=True).start()

    def state(self):
        return {"connected": self.connected, "name": self.name, "limit": int(self.limit), "active": self.active}

    def _button(self, num):
        if num == 5:
            self.limit = min(100.0, self.limit + 10)
        elif num == 4:
            self.limit = max(30.0, self.limit - 10)
        elif num == 1:
            self.nav.stop()
        elif self.on_button:
            name = {0: "cross", 2: "triangle", 3: "square", 9: "options"}.get(num)
            if name:
                threading.Thread(target=self.on_button, args=(name,), daemon=True).start()

    def _wheels(self):
        a = self.axes
        v = -stick(a[1])
        w = -stick(a[3])
        if a[7] or a[6]:
            v = -0.35 * (a[7] / 32767)
            w = -0.35 * (a[6] / 32767)
        if abs(v) < 0.01 and abs(w) < 0.01:
            return 0.0, 0.0
        if abs(v) < 0.01:
            l, r = -w * 0.8, w * 0.8
        else:
            if v < 0:
                w = -w
            l, r = v - w * 0.5, v + w * 0.5
            m = max(1.0, abs(l), abs(r))
            l, r = l / m, r / m
        lim, lo = self.limit, C.MIN_PWM

        def pct(x):
            if abs(x) < 0.01:
                return 0.0
            return (lo + (lim - lo) * min(1.0, abs(x))) * (1 if x > 0 else -1)
        return pct(l), pct(r)

    def _loop(self):
        fd = None
        while True:
            if fd is None:
                js, name = find_pad()
                try:
                    if not js:
                        raise OSError
                    fd = os.open(js, os.O_RDONLY | os.O_NONBLOCK)
                    self.axes = {i: 0 for i in range(8)}
                    self.connected, self.name = True, name
                    print("controller connected:", js, name)
                except OSError:
                    self.connected = False
                    time.sleep(2)
                    continue
            try:
                while select.select([fd], [], [], 0)[0]:
                    data = os.read(fd, 8)
                    if len(data) < 8:
                        break
                    _, value, typ, num = struct.unpack("IhBB", data)
                    init = typ & 0x80
                    typ &= 0x7F
                    if typ == 2 and num in self.axes:
                        self.axes[num] = value
                    elif typ == 1 and value == 1 and not init:
                        self._button(num)
            except OSError:
                os.close(fd)
                fd = None
                self.connected = False
                if self.active:
                    self.nav.joy(0, 0)
                    self.active = False
                print("controller lost")
                continue
            l, r = self._wheels()
            if l or r:
                self.nav.joy(l, r)
                self.active = True
            elif self.active:
                self.nav.joy(0, 0)
                self.active = False
            time.sleep(0.02)
