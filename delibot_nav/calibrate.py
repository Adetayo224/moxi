#!/usr/bin/env python3
# Checks encoder and gyro directions and measures ticks per wheel turn.
# Put the robot on the floor with about 1 m of free space in front.  Run: sudo python3 calibrate.py
import math, time
import config as C
from hardware import RealRobot

r = RealRobot()
print("Keep the robot still, calibrating the gyro...")
time.sleep(2.5)
if not r.imu.ok:
    print("IMU not found, the robot will use the encoders to measure turning")


def run(left, right, secs, label):
    t0l, t0r = r.ticks()
    yaw, last, end = 0.0, time.time(), time.time() + secs
    while time.time() < end:
        r.set_pwm(left, right)
        time.sleep(0.01)
        now = time.time()
        g = r.gyro()
        if g is not None:
            yaw += g * (now - last)
        last = now
    r.set_pwm(0, 0)
    time.sleep(0.6)
    tl, tr = r.ticks()
    print(f"\n{label}: left ticks {tl - t0l}, right ticks {tr - t0r}, gyro turn {math.degrees(yaw):.1f} deg")
    return tl - t0l, tr - t0r, math.degrees(yaw)


try:
    input("\nStep 1: the robot drives forward for 1.5 s. Press Enter...")
    l, rr, y = run(45, 45, 1.5, "Forward")
    if l < 0:
        print("  Left count went down: set ENC_SIGN_LEFT = -1 in config.py")
    if rr < 0:
        print("  Right count went down: set ENC_SIGN_RIGHT = -1 in config.py")
    if l > 0 and rr > 0:
        print("  Both encoders count up going forward. Good.")

    input("\nStep 2: the robot spins to the LEFT (anticlockwise seen from above) for 1.5 s. Press Enter...")
    l, rr, y = run(-45, 45, 1.5, "Spin left")
    if r.imu.ok:
        if y < 0:
            print("  Gyro turn is negative: set GYRO_SIGN = -1 in config.py")
        elif abs(y) < 10:
            print("  Gyro barely moved: GYRO_AXIS is probably wrong. Try 0 or 1 in config.py")
        else:
            print("  Gyro direction is correct. Good.")

    input("\nStep 3: lift the robot. Mark the LEFT wheel, then press Enter and turn it forward by hand exactly 10 turns.")
    t0, _ = r.ticks()
    print("Turning... press Ctrl+C when you have done 10 turns")
    try:
        while True:
            tl, _ = r.ticks()
            print(f"\r  left ticks: {tl - t0}    ", end="", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        tl, _ = r.ticks()
        print(f"\n  TICKS_PER_REV = {abs(tl - t0) / 10:.0f}   (put this number in config.py)")
finally:
    r.close()
