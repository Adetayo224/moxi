# Real robot hardware: motors, encoders, IMU and lidar
import glob, math, os, threading, time
import numpy as np
import config as C


class Lidar:
    """Reads the D6 lidar (COIN format) or an LD06 style lidar. Keeps the newest range in 720 half degree bins."""
    BINS = 720

    def __init__(self):
        self.dist = np.zeros(self.BINS, np.float32)     # metres
        self.stamp = np.zeros(self.BINS)
        self.port, self.fmt, self.ok, self.pps = None, "none", False, 0
        self._pts = 0
        self.lock = threading.Lock()
        self._crc = self._crc_table()
        threading.Thread(target=self._loop, daemon=True).start()

    @staticmethod
    def _crc_table():
        tab = []
        for i in range(256):
            c = i
            for _ in range(8):
                c = ((c << 1) ^ 0x4D) & 0xFF if c & 0x80 else (c << 1) & 0xFF
            tab.append(c)
        return tab

    def _add(self, ang_cw, mm):
        if mm <= 0:
            return
        if C.LIDAR_MIRROR:
            ang_cw = 360.0 - ang_cw
        ang_cw = (ang_cw + C.LIDAR_OFFSET_DEG) % 360.0
        b = int(ang_cw * 2) % self.BINS
        self.dist[b] = mm / 1000.0
        self.stamp[b] = time.time()
        self._pts += 1

    def _coin(self, buf, i):
        if len(buf) - i < 10:
            return None
        ct, lsn = buf[i + 2], buf[i + 3]
        total = 10 + lsn * 3
        if lsn == 0:
            return 1
        if len(buf) - i < total:
            return None
        fsa = buf[i + 4] | (buf[i + 5] << 8)
        lsa = buf[i + 6] | (buf[i + 7] << 8)
        cs = buf[i + 8] | (buf[i + 9] << 8)
        if not (fsa & 1 and lsa & 1):
            return 1
        calc = 0x55AA ^ fsa ^ (ct | (lsn << 8)) ^ lsa
        s = i + 10
        for k in range(lsn):
            calc ^= buf[s + 3 * k]
            calc ^= buf[s + 3 * k + 1] | (buf[s + 3 * k + 2] << 8)
        if calc != cs:
            return 1
        fa, la = (fsa >> 1) / 64.0, (lsa >> 1) / 64.0
        diff = la - fa
        if diff < 0:
            diff += 360.0
        step = diff / (lsn - 1) if lsn > 1 else 0.0
        with self.lock:
            for k in range(lsn):
                self._add(fa + step * k, buf[s + 3 * k + 2] * 64 + (buf[s + 3 * k + 1] >> 2))
        self.fmt = "COIN D6"
        return total

    def _ld(self, buf, i):
        if len(buf) - i < 47:
            return None
        c = 0
        for b in buf[i:i + 46]:
            c = self._crc[(c ^ b) & 0xFF]
        if c != buf[i + 46]:
            return 1
        start = (buf[i + 4] | (buf[i + 5] << 8)) / 100.0
        end = (buf[i + 42] | (buf[i + 43] << 8)) / 100.0
        step = ((end - start) % 360.0) / 11.0
        with self.lock:
            for k in range(12):
                o = i + 6 + 3 * k
                self._add(start + step * k, buf[o] | (buf[o + 1] << 8))
        self.fmt = "LD06 style"
        return 47

    def _parse(self, buf):
        i, n = 0, len(buf)
        while i < n - 1:
            a, b = buf[i], buf[i + 1]
            if a == 0xAA and b == 0x55:
                used = self._coin(buf, i)
            elif a == 0x54 and b == 0x2C:
                used = self._ld(buf, i)
            else:
                i += 1
                continue
            if used is None:
                break
            i += used
        return buf[i:]

    def _loop(self):
        import serial
        while True:
            ports = ["/dev/lidar"] + sorted(glob.glob("/dev/ttyUSB*")) + sorted(glob.glob("/dev/ttyACM*"))
            self.port = next((p for p in ports if os.path.exists(p)), None)
            if not self.port:
                self.ok = False
                time.sleep(2)
                continue
            try:
                with serial.Serial(self.port, C.LIDAR_BAUD, timeout=0.1) as ser:
                    ser.write(bytes([0xAA, 0x55, 0xF0, 0x0F]))
                    self.ok = True
                    buf, t0 = bytearray(), time.time()
                    while True:
                        buf += ser.read(4096)
                        buf = self._parse(buf)
                        if len(buf) > 20000:
                            buf = bytearray()
                        if time.time() - t0 >= 1.0:
                            self.pps, self._pts, t0 = self._pts, 0, time.time()
            except Exception:
                self.ok = False
                time.sleep(2)

    def scan(self, max_age=0.15):
        """Newest full turn as (angle_rad, range_m) in the robot frame: x forward, y left, angle counter clockwise."""
        now = time.time()
        with self.lock:
            m = (now - self.stamp < max_age) & (self.dist > 0)
            idx = np.nonzero(m)[0]
            r = self.dist[idx].copy()
        ang_cw = idx * 0.5
        return np.radians(-ang_cw), r


class Imu:
    def __init__(self):
        self.ok = False
        self.rate = 0.0          # yaw rate rad/s, counter clockwise positive
        self.data = {"ok": False}
        if C.USE_IMU:
            threading.Thread(target=self._loop, daemon=True).start()

    @staticmethod
    def _s16(h, l):
        v = (h << 8) | l
        return v - 65536 if v > 32767 else v

    def _read(self, bus):
        d = bus.read_i2c_block_data(C.IMU_ADDR, 0x3B, 14)
        a = [self._s16(d[i], d[i + 1]) / 16384.0 for i in (0, 2, 4)]
        t = self._s16(d[6], d[7]) / 340.0 + 36.53
        g = [self._s16(d[i], d[i + 1]) / 131.0 for i in (8, 10, 12)]
        return a, g, t

    def _loop(self):
        from smbus2 import SMBus
        while True:
            try:
                with SMBus(1) as bus:
                    bus.write_byte_data(C.IMU_ADDR, 0x6B, 0)
                    bus.write_byte_data(C.IMU_ADDR, 0x1A, 3)     # 44 Hz low pass filter
                    time.sleep(0.1)
                    bias = np.zeros(3)
                    for _ in range(200):                           # keep the robot still at start
                        bias += np.array(self._read(bus)[1]) / 200
                        time.sleep(0.004)
                    while True:
                        a, g, t = self._read(bus)
                        g = np.array(g) - bias
                        self.rate = math.radians(g[C.GYRO_AXIS]) * C.GYRO_SIGN
                        self.ok = True
                        self.data = {"ok": True, "gx": round(g[0], 1), "gy": round(g[1], 1), "gz": round(g[2], 1),
                                     "ax": round(a[0], 2), "ay": round(a[1], 2), "az": round(a[2], 2), "temp": round(t, 1)}
                        time.sleep(0.005)
            except Exception as e:
                self.ok = False
                self.data = {"ok": False, "err": str(e)}
                time.sleep(2)


class RealRobot:
    def __init__(self):
        import lgpio
        self.lg = lgpio
        self.h = lgpio.gpiochip_open(0)
        for p in (C.PWMA, C.AIN1, C.AIN2, C.PWMB, C.BIN1, C.BIN2):
            lgpio.gpio_claim_output(self.h, p, 0)
        self.tl = 0
        self.tr = 0
        self._cbs = []
        for (pa, pb), side in ((C.ENC_LEFT, "l"), (C.ENC_RIGHT, "r")):
            lgpio.gpio_claim_input(self.h, pb)
            lgpio.gpio_claim_alert(self.h, pa, lgpio.RISING_EDGE)
            self._cbs.append(lgpio.callback(self.h, pa, lgpio.RISING_EDGE, self._make_cb(pb, side)))
        self.lidar = Lidar()
        self.imu = Imu()

    def _make_cb(self, pb, side):
        def cb(chip, gpio, level, tick):
            d = 1 if self.lg.gpio_read(self.h, pb) == 0 else -1
            if side == "l":
                self.tl += d * C.ENC_SIGN_LEFT
            else:
                self.tr += d * C.ENC_SIGN_RIGHT
        return cb

    def _motor(self, pwm, in1, in2, pct, invert):
        if invert:
            pct = -pct
        lg, h = self.lg, self.h
        if pct > 0:
            lg.gpio_write(h, in1, 1); lg.gpio_write(h, in2, 0)
        elif pct < 0:
            lg.gpio_write(h, in1, 0); lg.gpio_write(h, in2, 1)
        else:
            lg.gpio_write(h, in1, 0); lg.gpio_write(h, in2, 0)
        lg.tx_pwm(h, pwm, C.PWM_FREQ, min(100.0, abs(pct)))

    def set_pwm(self, left, right):
        self._motor(C.PWMA, C.AIN1, C.AIN2, right, C.INVERT_A)
        self._motor(C.PWMB, C.BIN1, C.BIN2, left, C.INVERT_B)

    def ticks(self):
        return self.tl, self.tr

    def gyro(self):
        return self.imu.rate if self.imu.ok else None

    def close(self):
        try:
            self.set_pwm(0, 0)
            self.lg.gpiochip_close(self.h)
        except Exception:
            pass
