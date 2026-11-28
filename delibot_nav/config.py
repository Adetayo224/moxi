# Delibot navigation settings. Edit these after running calibrate.py.

PORT = 8000

# ---------- motors (same pins as the teleop test) ----------
PWMA, AIN1, AIN2 = 12, 6, 5        # motor A is the right wheel
PWMB, BIN1, BIN2 = 13, 23, 26      # motor B is the left wheel
INVERT_A, INVERT_B = True, False
PWM_FREQ = 1000
MIN_PWM = 18          # percent, below this the wheels do not turn
TURN_PWM = 35         # percent, minimum to spin on the spot
MAX_WHEEL_SPEED = 0.9  # m/s of a wheel at 100 percent

# ---------- encoders (channel A pin, channel B pin) ----------
ENC_RIGHT = (4, 17)
ENC_LEFT = (27, 22)
ENC_SIGN_RIGHT = 1    # calibrate.py tells you if these must be -1
ENC_SIGN_LEFT = -1
TICKS_PER_REV = 286   # rising edges on channel A per wheel turn, check with calibrate.py
WHEEL_DIAMETER = 0.065
TRACK = 0.25          # effective turning track (m), used only when the IMU is off

# ---------- IMU (MPU6050) ----------
USE_IMU = True
IMU_ADDR = 0x68
GYRO_AXIS = 2         # 0 x, 1 y, 2 z: the axis that points up
GYRO_SIGN = 1         # calibrate.py tells you if this must be -1

# ---------- lidar ----------
LIDAR_BAUD = 230400
LIDAR_OFFSET_DEG = 270.0   # so 0 degrees is the robot front (found on the test page)
LIDAR_MIRROR = False
LIDAR_X = 0.044            # lidar ahead of the robot centre (m)
LIDAR_MIN_RANGE = 0.16     # ignore hits on the robot itself
LIDAR_MAX_RANGE = 8.0

# ---------- robot body ----------
ROBOT_LENGTH = 0.25
ROBOT_WIDTH = 0.15
ROBOT_RADIUS = 0.15        # covers the body from its centre
SAFETY_MARGIN = 0.05

# ---------- map ----------
MAP_SIZE = 30.0            # metres, square, robot starts in the middle
MAP_RES = 0.05             # metres per cell
PLAN_RES = 0.10

# ---------- driving ----------
MAX_SPEED = 0.22           # m/s when driving to a goal
MAX_TURN = 1.0             # rad/s
LOOKAHEAD = 0.35
GOAL_TOL = 0.08            # metres
HEADING_TOL_DEG = 5.0
STOP_DIST = 0.22           # stop if something is this close in front of the body
MANUAL_WATCHDOG = 0.35

# ---------- camera ----------
CAM_W, CAM_H, CAM_FPS = 640, 480, 15
CAM_FLIP = "none"          # none, rotate-180, horizontal-flip, vertical-flip

DATA_DIR = "data"

# ---------- web ----------
HTTPS_PORT = 8443          # the browser only allows the microphone on https

# ---------- face, voice and ears ----------
VOICE_DIR = "/home/samfred/delibot_voice"     # models, voices and intents.py from the talking face
MIC_DEV = "plughw:1,0"     # INMP441
SPK_DEV = "plughw:0,0"     # headphone jack
MIC_GAIN = 4.0
WAKE_CONF = 0.55           # how sure the wake word must be
CONVO_TIMEOUT = 8.0        # seconds to keep listening after a reply

# ---------- PS4 controller ----------
PAD_DEAD = 0.10            # stick dead zone
PAD_LIMIT = 60             # start speed limit (percent), R1 and L1 change it
