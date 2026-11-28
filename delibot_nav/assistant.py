# Delibot face on the HDMI screen, voice, ears and the command brain.
# Voice commands and typed or spoken commands from the web page all go through Brain.handle().
import collections, io, json, math, os, queue, random, re, subprocess, sys, threading, time, wave
from datetime import datetime
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import config as C

sys.path.insert(0, C.VOICE_DIR)
try:
    from intents import WAKE, INTENTS, NOT_UNDERSTOOD, LISTENING
except Exception:
    WAKE = ["hey deli bot", "deli bot"]
    INTENTS, NOT_UNDERSTOOD, LISTENING = [], ["Sorry, I did not catch that."], ["Yes?"]

VOSK_MODEL = os.path.join(C.VOICE_DIR, "models", "vosk-model-small-en-us-0.15")
VOICE_FILE = os.path.join(C.VOICE_DIR, "voices", "voice.onnx")
BG = (4, 8, 20)


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


# ------------------------------------------------------------------ face
class Face:
    def __init__(self, cam):
        self.cam = cam
        self.ok = os.path.exists("/dev/fb0")
        self.mode, self.mood, self.mouth = "idle", "normal", 0.0
        self.display = "face"            # face or camera
        self.status = ""
        self.x = self.y = self.tx = self.ty = 0.0
        self.next_move = self.next_blink = time.time()
        self.font = _font(26)
        if not self.ok:
            print("face: no screen found")
            return
        self.W, self.H = [int(v) for v in open("/sys/class/graphics/fb0/virtual_size").read().split(",")]
        self.bpp = int(open("/sys/class/graphics/fb0/bits_per_pixel").read())
        self.fb = open("/dev/fb0", "wb")
        try:
            open("/sys/class/graphics/fbcon/cursor_blink", "w").write("0")
        except Exception:
            pass
        threading.Thread(target=self._loop, daemon=True).start()

    def _show(self, img):
        a = np.asarray(img, dtype=np.uint16)
        if self.bpp == 16:
            px = ((a[:, :, 0] >> 3) << 11) | ((a[:, :, 1] >> 2) << 5) | (a[:, :, 2] >> 3)
            data = px.astype("<u2").tobytes()
        else:
            out = np.zeros((self.H, self.W, 4), np.uint8)
            out[:, :, 0], out[:, :, 1], out[:, :, 2] = a[:, :, 2], a[:, :, 1], a[:, :, 0]
            data = out.tobytes()
        self.fb.seek(0)
        self.fb.write(data)
        self.fb.flush()

    def _camera(self):
        f = self.cam.latest() if self.cam else None
        if f is None:
            return None
        if self.cam.mode == "webrtc":
            W, H = C.CAM_W, C.CAM_H
            a = np.frombuffer(f, np.uint8)
            y = a[:W * H].reshape(H, W)
            u = a[W * H:W * H * 5 // 4].reshape(H // 2, W // 2).repeat(2, 0).repeat(2, 1)
            v = a[W * H * 5 // 4:].reshape(H // 2, W // 2).repeat(2, 0).repeat(2, 1)
            img = Image.merge("YCbCr", [Image.fromarray(y), Image.fromarray(u), Image.fromarray(v)]).convert("RGB")
        else:
            img = Image.open(io.BytesIO(f)).convert("RGB")
        s = min(self.W / img.width, self.H / img.height)
        img = img.resize((int(img.width * s), int(img.height * s)))
        out = Image.new("RGB", (self.W, self.H), (0, 0, 0))
        out.paste(img, ((self.W - img.width) // 2, (self.H - img.height) // 2))
        return out

    def _draw(self, open_amt):
        W, H = self.W, self.H
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        mode, mood = self.mode, self.mood
        col = {"idle": (0, 170, 230), "listen": (60, 240, 255), "think": (120, 160, 255), "speak": (0, 210, 255)}[mode]
        ew, eh = int(W * 0.22), int(H * 0.42)
        if mode == "listen":
            ew, eh = int(ew * 1.12), int(eh * 1.12)
        if mode == "think":
            open_amt = min(open_amt, 0.45)
        cy = H * 0.38
        for side, cx in ((-1, W * 0.31), (1, W * 0.69)):
            h = max(6, int(eh * open_amt))
            box = [cx - ew / 2, cy - h / 2, cx + ew / 2, cy + h / 2]
            if mode == "listen":
                for g in range(3, 0, -1):
                    e = g * 7
                    d.rounded_rectangle([box[0] - e, box[1] - e, box[2] + e, box[3] + e], radius=min(ew, h) // 2 + e,
                                        fill=(10, 40 + 25 * (3 - g), 60 + 30 * (3 - g)))
            d.rounded_rectangle(box, radius=min(ew, h) // 2, fill=col)
            if open_amt > 0.3:
                px, py = cx + self.x * ew * 0.25, cy + self.y * h * 0.2
                r = int(ew * 0.2)
                d.ellipse([px - r, py - r, px + r, py + r], fill=(5, 25, 55))
                s = r * 0.32
                d.ellipse([px + r * 0.25 - s, py - r * 0.35 - s, px + r * 0.25 + s, py - r * 0.35 + s], fill=(230, 250, 255))
            if mood == "happy" and open_amt > 0.3:
                d.ellipse([cx - ew * 0.75, cy + h * 0.18, cx + ew * 0.75, cy + h * 1.3], fill=BG)
            if mood == "sad" and open_amt > 0.3:
                if side < 0:
                    d.polygon([(box[0] - 2, box[1] - 2), (box[2] + 2, box[1] - 2), (box[0] - 2, box[1] + h * 0.45)], fill=BG)
                else:
                    d.polygon([(box[0] - 2, box[1] - 2), (box[2] + 2, box[1] - 2), (box[2] + 2, box[1] + h * 0.45)], fill=BG)
        mx, my, mw = W * 0.5, H * 0.8, W * 0.2
        if mode == "speak":
            mh = 10 + self.mouth * H * 0.24
            d.rounded_rectangle([mx - mw / 2, my - mh / 2, mx + mw / 2, my + mh / 2], radius=int(min(mw, mh) / 2), fill=col)
            if mh > 22:
                d.rounded_rectangle([mx - mw / 2 + 10, my - mh / 2 + 6, mx + mw / 2 - 10, my + mh / 2 - 6],
                                    radius=int(min(mw, mh) / 2) - 6, fill=(10, 30, 60))
        elif mode == "think":
            d.ellipse([mx - 10, my - 10, mx + 10, my + 10], fill=col)
        elif mood == "sad":
            d.arc([mx - mw / 2, my, mx + mw / 2, my + H * 0.15], 200, 340, fill=col, width=10)
        else:
            d.arc([mx - mw / 2, my - H * 0.12, mx + mw / 2, my + H * 0.04], 20, 160, fill=col, width=10)
        return img

    def _loop(self):
        while True:
            now = time.time()
            if self.mode == "idle" and now > self.next_move:
                self.tx, self.ty = random.uniform(-1, 1), random.uniform(-0.6, 0.6)
                self.next_move = now + random.uniform(0.8, 2.5)
            elif self.mode in ("listen", "speak"):
                self.tx, self.ty = 0.0, 0.0
            elif self.mode == "think":
                self.tx, self.ty = 0.7, -0.8
            self.x += (self.tx - self.x) * 0.25
            self.y += (self.ty - self.y) * 0.25
            open_amt = 1.0
            if now > self.next_blink:
                t = now - self.next_blink
                open_amt = abs(math.cos(min(t / 0.16, 1) * math.pi))
                if t > 0.16:
                    self.next_blink = now + random.uniform(2.5, 6)
            try:
                img = None
                if self.display == "camera" and self.mode == "idle":
                    img = self._camera()
                if img is None:
                    img = self._draw(open_amt)
                if self.status:
                    d = ImageDraw.Draw(img)
                    tw = d.textlength(self.status, font=self.font)
                    d.rounded_rectangle([(self.W - tw) / 2 - 14, 8, (self.W + tw) / 2 + 14, 46], radius=12, fill=(0, 0, 0))
                    d.text(((self.W - tw) / 2, 13), self.status, fill=(255, 210, 90), font=self.font)
                self._show(img)
            except Exception as e:
                print("face error:", e)
                time.sleep(1)
            time.sleep(0.04)

    def off(self):
        if self.ok:
            self.ok = False
            try:
                self._show(Image.new("RGB", (self.W, self.H), (0, 0, 0)))
            except Exception:
                pass


# ------------------------------------------------------------------ voice
class Voice:
    def __init__(self, face):
        self.face = face
        self.speaking = False
        self.lock = threading.Lock()
        self.piper = None
        try:
            from piper import PiperVoice
            self.piper = PiperVoice.load(VOICE_FILE)
            print("voice: piper", os.path.basename(os.path.realpath(VOICE_FILE)))
        except Exception as e:
            print("voice: piper not available, using espeak-ng.", e)

    def _synth(self, text):
        if self.piper:
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                self.piper.synthesize_wav(text, w)
            buf.seek(0)
        else:
            out = subprocess.run(["espeak-ng", "-s", "150", "--stdout", text], capture_output=True).stdout
            buf = io.BytesIO(out)
        with wave.open(buf, "rb") as w:
            rate, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
            data = np.frombuffer(w.readframes(n), np.int16)
        if ch > 1:
            data = data[::ch]
        return data, rate

    def say(self, text, mood="normal"):
        print("Delibot:", text)
        with self.lock:
            try:
                data, rate = self._synth(text)
            except Exception as e:
                print("voice error:", e)
                return
            step = int(rate * 0.03)
            env = np.array([np.sqrt(np.mean(data[i:i + step].astype(np.float32) ** 2)) for i in range(0, len(data), step)] or [0])
            env = np.clip(env / (env.max() + 1e-6) * 1.3, 0, 1)
            tmp = "/tmp/delibot_say.wav"
            with wave.open(tmp, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(data.tobytes())
            self.speaking = True
            old = self.face.mode
            self.face.mood, self.face.mode = mood, "speak"
            try:
                p = subprocess.Popen(["aplay", "-q", "-D", C.SPK_DEV, tmp], stderr=subprocess.DEVNULL)
                t0 = time.time()
                while p.poll() is None:
                    k = int((time.time() - t0) / 0.03)
                    self.face.mouth = float(env[min(k, len(env) - 1)])
                    time.sleep(0.02)
            except Exception as e:
                print("speaker error:", e)
            self.face.mouth = 0.0
            self.face.mode = old if old != "speak" else "idle"
            time.sleep(0.3)
            self.speaking = False


# ------------------------------------------------------------------ ears
class Ears:
    def __init__(self, voice):
        from vosk import Model, KaldiRecognizer, SetLogLevel
        SetLogLevel(-1)
        self.KR = KaldiRecognizer
        self.voice = voice
        self.model = Model(VOSK_MODEL)
        self.grammar = json.dumps(["[unk]"])
        self.rec = None
        self.rlock = threading.Lock()
        self.q = queue.Queue()
        threading.Thread(target=self._loop, daemon=True).start()

    def set_phrases(self, phrases):
        self.grammar = json.dumps(sorted(set(phrases)) + ["[unk]"])
        rec = self.KR(self.model, 16000, self.grammar)
        rec.SetWords(True)
        with self.rlock:
            self.rec = rec

    def transcribe(self, pcm):
        """16 kHz mono int16 audio from the web page"""
        rec = self.KR(self.model, 16000, self.grammar)
        rec.SetWords(True)
        rec.AcceptWaveform(pcm)
        r = json.loads(rec.FinalResult())
        return r.get("text", "").replace("[unk]", "").strip()

    def _loop(self):
        cmd = ["arecord", "-q", "-D", C.MIC_DEV, "-c", "1", "-r", "16000", "-f", "S16_LE", "-t", "raw"]
        while True:
            try:
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            except Exception:
                time.sleep(5)
                continue
            while True:
                chunk = p.stdout.read(3200)
                if not chunk:
                    break
                with self.rlock:
                    rec = self.rec
                if rec is None:
                    continue
                if self.voice.speaking:
                    rec.Reset()
                    continue
                a = np.frombuffer(chunk, np.int16).astype(np.float32) * C.MIC_GAIN
                a = np.clip(a, -32768, 32767).astype(np.int16).tobytes()
                if rec.AcceptWaveform(a):
                    r = json.loads(rec.Result())
                    words = r.get("result", [])
                    text = r.get("text", "").strip()
                    conf = float(np.mean([w["conf"] for w in words])) if words else 0.0
                    if text and text != "[unk]":
                        self.q.put((text, conf))
            p.kill()
            time.sleep(3)

    def get(self, timeout=None):
        try:
            return self.q.get(timeout=timeout)
        except queue.Empty:
            return None


# ------------------------------------------------------------------ brain
GO_PREFIX = ["go to the", "go to", "take me to the", "take me to", "take this to the", "take this to",
             "deliver to the", "deliver to", "drive to the", "drive to", "move to the", "move to", "go and find the", "find the"]
GO_SPOKEN = ["go to the", "go to", "take me to the", "take this to the", "find the"]
STOP = ["stop", "stop moving", "wait", "cancel", "hold on", "freeze", "stop stop"]
NEW_MAP = ["start a new map", "scan a new map", "make a new map", "new map", "map a new place", "start scanning"]
SAVE_MAP = ["save the map", "save map", "save this map"]
WHERE = ["where are you", "where are we", "where am i"]
LIST = ["what places do you know", "where can you go", "list the places", "list places", "what do you know"]
YES = ["yes", "yes please", "do it", "okay", "go ahead", "sure"]
NO = ["no", "no thanks", "do not", "leave it"]
TURN = {"turn left": 90, "turn right": -90, "turn around": 180}
FORWARD = ["move forward", "go forward", "come forward"]
HOME = ["go home", "come home", "go back home", "return home"]
CAMERA = ["show the camera", "show camera", "show what you see"]
FACE = ["show your face", "show your eyes", "show face"]


def map_word(name):
    return f"the {name}" if name.endswith("map") else f"the {name} map"


def has(text, phrases):
    t = f" {text} "
    return any(f" {p} " in t for p in phrases)


class Brain:
    def __init__(self, nav, slam, maps, cam, pad=None):
        self.nav, self.slam, self.maps, self.cam, self.pad = nav, slam, maps, cam, pad
        self.face = Face(cam)
        self.voice = Voice(self.face)
        self.log = collections.deque(maxlen=14)
        self.pending = None
        self.pending_t = 0.0
        self.wake_evt = threading.Event()
        self.state = "sleeping"
        self.ears = None
        try:
            if not os.path.isdir(VOSK_MODEL):
                raise RuntimeError("no model at " + VOSK_MODEL)
            self.ears = Ears(self.voice)
            self.rebuild()
            threading.Thread(target=self._loop, daemon=True).start()
            print("ears ready, say: Hey Delibot")
        except Exception as e:
            print("ears off:", e)
        maps.on_change = self.rebuild
        nav.on_event = self.nav_event
        if pad:
            pad.on_button = self.pad_button
        threading.Thread(target=self._status_loop, daemon=True).start()

    # ---------- speech grammar ----------
    def rebuild(self):
        if not self.ears:
            return
        cmds = set(STOP + NEW_MAP + SAVE_MAP + WHERE + LIST + YES + NO + list(TURN) + FORWARD + HOME + CAMERA + FACE)
        for it in INTENTS:
            cmds.update(it["phrases"])
        for n in self.maps.names():
            for g in GO_SPOKEN:
                cmds.add(f"{g} {n}")
        phrases = set(WAKE) | cmds
        for w in WAKE[:3]:
            for c in cmds:
                phrases.add(f"{w} {c}")
        try:
            self.ears.set_phrases(phrases)
        except Exception as e:
            print("grammar error:", e)

    # ---------- talking ----------
    def say(self, text, mood="normal", wait=True):
        self.log.append({"who": "delibot", "text": text, "t": time.time()})
        if wait:
            self.voice.say(text, mood)
        else:
            threading.Thread(target=self.voice.say, args=(text, mood), daemon=True).start()

    def heard(self, text, source):
        self.log.append({"who": "you" if source == "voice" else source, "text": text, "t": time.time()})

    def nav_event(self, kind, name):
        place = f"the {name}" if name else "the point"
        if kind == "arrived":
            self.say(f"I have arrived at {place}.", "happy", wait=False)
        elif kind == "failed":
            self.say(f"Sorry, I cannot get to {place}.", "sad", wait=False)
        elif kind == "blocked":
            self.say("Excuse me, please let me pass.", "normal", wait=False)

    def pad_button(self, name):
        if name == "cross":
            self.wake_evt.set()
        elif name == "triangle":
            text, mood, _ = self.handle("go home")
            self.say(text, mood, wait=False)
        elif name == "options":
            self.face.display = "face" if self.face.display == "camera" else "camera"

    def _status_loop(self):
        while True:
            n = self.nav.state()
            self.face.status = n["msg"] if n["mode"] in ("planning", "driving", "turning", "blocked") else ""
            time.sleep(0.3)

    # ---------- understanding ----------
    @staticmethod
    def strip_wake(text):
        for w in sorted(WAKE, key=len, reverse=True):
            if text.startswith(w):
                return True, text[len(w):].strip()
        return False, text

    def handle(self, text, source="voice"):
        """returns (reply, mood, end_conversation)"""
        text = re.sub(r"[^a-z0-9 ]", "", text.lower().replace("[unk]", "")).strip()
        text = re.sub(r"\s+", " ", text)
        if not text:
            return random.choice(NOT_UNDERSTOOD), "normal", False
        names = self.maps.names()

        if self.pending and time.time() - self.pending_t < 15:
            p, self.pending = self.pending, None
            if has(text, YES):
                if p == "new_map":
                    name = self.maps.new()
                    return f"Done. I saved the old map and started a new one called {name}. Drive me around so I can learn it.", "happy", False
            if has(text, NO):
                return "Okay, I will keep the current map.", "normal", False
        self.pending = None

        if has(text, STOP):
            self.nav.stop()
            return "Okay, stopping.", "normal", False
        if has(text, NEW_MAP):
            self.pending, self.pending_t = "new_map", time.time()
            return f"Should I save {map_word(self.maps.name)} and start a new one? Say yes or no.", "normal", False
        if has(text, SAVE_MAP):
            self.maps.save()
            return f"I saved {map_word(self.maps.name)}.", "happy", False
        if has(text, WHERE):
            pose = self.slam.current_pose()
            n = self.maps.nearest(pose[:2])
            if n:
                return f"I am near the {n}, on {map_word(self.maps.name)}.", "normal", False
            return f"I am {math.hypot(pose[0], pose[1]):.1f} metres from where this map started.", "normal", False
        if has(text, LIST):
            if not names:
                return "I do not know any places yet. Name some places on my map first.", "normal", False
            return "I know " + ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1] + ".", "happy", False
        if has(text, CAMERA):
            self.face.display = "camera"
            return "Okay, showing my camera.", "normal", False
        if has(text, FACE):
            self.face.display = "face"
            return "Here I am!", "happy", False
        for k, deg in TURN.items():
            if has(text, [k]):
                x, y, th = self.slam.current_pose()
                self.nav.go(x, y, th + math.radians(deg), None)
                return "Okay, turning.", "normal", False
        if has(text, FORWARD):
            x, y, th = self.slam.current_pose()
            self.nav.go(x + 0.5 * math.cos(th), y + 0.5 * math.sin(th), th, None)
            return "Moving forward.", "normal", False
        if has(text, HOME):
            if self.maps.go("home"):
                return "Okay, going home.", "happy", False
            return "I do not have a place called home yet. Name it on my map.", "normal", False
        best, best_len = None, 0
        for it in INTENTS:
            for p in it["phrases"]:
                if f" {p} " in f" {text} " and len(p) > best_len:
                    best, best_len = it, len(p)
        for g in GO_PREFIX:
            if f" {g} " in f" {text} ":
                target = re.sub(r"^the ", "", text.split(g, 1)[1].strip())
                if target and self.maps.go(target):
                    return f"Okay, going to the {target}.", "happy", False
                if not best:
                    return f"I do not know a place called {target} yet. You can name it on my map.", "normal", False
                break
        if best:
            return self.fill(random.choice(best["replies"])), best.get("mood", "normal"), bool(best.get("end"))
        return random.choice(NOT_UNDERSTOOD), "normal", False

    def fill(self, reply):
        now = datetime.now()
        temp = "unknown"
        try:
            temp = f"{self.nav.robot.imu.data.get('temp', 0):.0f}"
        except Exception:
            pass
        return reply.format(time=now.strftime("%I:%M %p").lstrip("0"), date=now.strftime("%A, %d %B %Y"), temp=temp)

    def command(self, text, source="web"):
        """typed or recorded on the web page: no wake word needed. The robot also says the reply."""
        _, text = self.strip_wake(text.lower().strip())
        self.heard(text, source)
        reply, mood, _ = self.handle(text, source)
        self.say(reply, mood, wait=False)
        return reply

    # ---------- the conversation loop ----------
    def _answer(self, text):
        self.heard(text, "voice")
        self.face.mode = "think"
        time.sleep(0.3)
        reply, mood, end = self.handle(text)
        self.say(reply, mood)
        return end

    def _loop(self):
        ears, face = self.ears, self.face
        while True:
            face.mode, face.mood, self.state = "idle", "normal", "sleeping"
            got = ears.get(timeout=0.2)
            woke_by_button = self.wake_evt.is_set()
            self.wake_evt.clear()
            rest = ""
            if not woke_by_button:
                if not got:
                    continue
                text, conf = got
                woke, rest = self.strip_wake(text)
                print(f"heard: '{text}' ({conf:.2f})")
                if not woke or conf < C.WAKE_CONF:
                    continue
            face.mode, self.state = "listen", "listening"
            if rest:
                if self._answer(rest):
                    continue
            else:
                self.say(random.choice(LISTENING), "happy")
            deadline = time.time() + C.CONVO_TIMEOUT
            while time.time() < deadline:
                face.mode, face.mood, self.state = "listen", "normal", "listening"
                got = ears.get(timeout=max(0.1, deadline - time.time()))
                if not got:
                    break
                text, conf = got
                print(f"heard: '{text}' ({conf:.2f})")
                _, text = self.strip_wake(text)
                if not text:
                    continue
                if self._answer(text):
                    break
                deadline = time.time() + C.CONVO_TIMEOUT

    def info(self):
        return {"ears": self.ears is not None, "state": self.state, "display": self.face.display,
                "log": list(self.log)}

    def close(self):
        self.face.off()
