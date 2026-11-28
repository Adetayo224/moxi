#!/usr/bin/env python3
# Delibot face and voice: say "Hey Delibot", then ask a question. Runs fully offline.
import io, json, math, os, queue, random, subprocess, sys, threading, time, wave
from datetime import datetime
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from intents import WAKE, INTENTS, NOT_UNDERSTOOD, LISTENING

MIC_DEV = "plughw:1,0"          # INMP441 (googlevoicehat card)
SPK_DEV = "plughw:0,0"          # headphone jack
MIC_GAIN = 4.0
VOSK_MODEL = os.path.join(HERE, "models", "vosk-model-small-en-us-0.15")
VOICE = os.path.join(HERE, "voices", "voice.onnx")
CONVO_TIMEOUT = 8.0             # seconds to wait for the next question before going back to sleep


# ------------------------------------------------------------------ face
class Face:
    def __init__(self):
        self.W, self.H = [int(v) for v in open("/sys/class/graphics/fb0/virtual_size").read().split(",")]
        self.bpp = int(open("/sys/class/graphics/fb0/bits_per_pixel").read())
        self.fb = open("/dev/fb0", "wb")
        self.mode = "idle"        # idle, listen, think, speak
        self.mood = "normal"
        self.mouth = 0.0
        self.x = self.y = self.tx = self.ty = 0.0
        self.next_move = self.next_blink = time.time()
        self.run = True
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
        self.fb.seek(0); self.fb.write(data); self.fb.flush()

    def _draw(self, open_amt):
        W, H = self.W, self.H
        img = Image.new("RGB", (W, H), (4, 8, 20)); d = ImageDraw.Draw(img)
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
            if mode == "listen":                                   # glow ring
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
            bg = (4, 8, 20)
            if mood == "happy" and open_amt > 0.3:                 # smiling eyes: cut the bottom with a curve
                d.ellipse([cx - ew * 0.75, cy + h * 0.18, cx + ew * 0.75, cy + h * 1.3], fill=bg)
            if mood == "sad" and open_amt > 0.3:                   # drooping lids
                if side < 0:
                    d.polygon([(box[0] - 2, box[1] - 2), (box[2] + 2, box[1] - 2), (box[0] - 2, box[1] + h * 0.45)], fill=bg)
                else:
                    d.polygon([(box[0] - 2, box[1] - 2), (box[2] + 2, box[1] - 2), (box[2] + 2, box[1] + h * 0.45)], fill=bg)
        # mouth
        mx, my, mw = W * 0.5, H * 0.8, W * 0.2
        if mode == "speak":
            mh = 10 + self.mouth * H * 0.24
            d.rounded_rectangle([mx - mw / 2, my - mh / 2, mx + mw / 2, my + mh / 2], radius=int(min(mw, mh) / 2), fill=col)
            if mh > 22:
                d.rounded_rectangle([mx - mw / 2 + 10, my - mh / 2 + 6, mx + mw / 2 - 10, my + mh / 2 - 6], radius=int(min(mw, mh) / 2) - 6, fill=(10, 30, 60))
        elif mode == "think":
            d.ellipse([mx - 10, my - 10, mx + 10, my + 10], fill=col)
        elif mood == "sad":
            d.arc([mx - mw / 2, my, mx + mw / 2, my + H * 0.15], 200, 340, fill=col, width=10)
        else:
            d.arc([mx - mw / 2, my - H * 0.12, mx + mw / 2, my + H * 0.04], 20, 160, fill=col, width=10)
        return img

    def _loop(self):
        while self.run:
            now = time.time()
            if self.mode == "idle" and now > self.next_move:
                self.tx, self.ty = random.uniform(-1, 1), random.uniform(-0.6, 0.6)
                self.next_move = now + random.uniform(0.8, 2.5)
            elif self.mode in ("listen", "speak"):
                self.tx, self.ty = 0.0, 0.0                         # look straight at you
            elif self.mode == "think":
                self.tx, self.ty = 0.7, -0.8                        # look up while thinking
            self.x += (self.tx - self.x) * 0.25; self.y += (self.ty - self.y) * 0.25
            open_amt = 1.0
            if now > self.next_blink:
                t = now - self.next_blink
                open_amt = abs(math.cos(min(t / 0.16, 1) * math.pi))
                if t > 0.16:
                    self.next_blink = now + random.uniform(2.5, 6)
            try:
                self._show(self._draw(open_amt))
            except Exception as e:
                print("face error:", e)
            time.sleep(0.03)

    def off(self):
        self.run = False
        time.sleep(0.1)
        self._show(Image.new("RGB", (self.W, self.H), (0, 0, 0)))


# ------------------------------------------------------------------ voice
class Voice:
    def __init__(self, face):
        self.face = face
        self.speaking = False
        self.piper = None
        try:
            from piper import PiperVoice
            self.piper = PiperVoice.load(VOICE)
            print("voice: piper", os.path.basename(os.path.realpath(VOICE)))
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
        data, rate = self._synth(text)
        step = int(rate * 0.03)
        env = np.array([np.sqrt(np.mean(data[i:i + step].astype(np.float32) ** 2)) for i in range(0, len(data), step)] or [0])
        env = np.clip(env / (env.max() + 1e-6) * 1.3, 0, 1)
        tmp = "/tmp/delibot_say.wav"
        with wave.open(tmp, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(data.tobytes())
        self.speaking = True
        self.face.mood, self.face.mode = mood, "speak"
        p = subprocess.Popen(["aplay", "-q", "-D", SPK_DEV, tmp])
        t0 = time.time()
        while p.poll() is None:
            k = int((time.time() - t0) / 0.03)
            self.face.mouth = float(env[min(k, len(env) - 1)])
            time.sleep(0.02)
        self.face.mouth = 0.0
        time.sleep(0.3)                    # let the room go quiet before listening again
        self.speaking = False


# ------------------------------------------------------------------ ears
class Ears:
    def __init__(self, voice):
        from vosk import Model, KaldiRecognizer, SetLogLevel
        SetLogLevel(-1)
        self.voice = voice
        phrases = set(WAKE)
        for it in INTENTS:
            phrases.update(it["phrases"])
        for w in WAKE:                       # allow "hey delibot what is your name" in one breath
            for it in INTENTS:
                for p in it["phrases"]:
                    phrases.add(f"{w} {p}")
        grammar = json.dumps(sorted(phrases) + ["[unk]"])
        self.rec = KaldiRecognizer(Model(VOSK_MODEL), 16000, grammar)
        self.rec.SetWords(True)
        self.q = queue.Queue()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        cmd = ["arecord", "-q", "-D", MIC_DEV, "-c", "1", "-r", "16000", "-f", "S16_LE", "-t", "raw"]
        while True:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
            while True:
                chunk = p.stdout.read(3200)                      # 0.1 s
                if not chunk:
                    break
                if self.voice.speaking:                          # do not listen to ourselves
                    self.rec.Reset()
                    continue
                a = np.frombuffer(chunk, np.int16).astype(np.float32) * MIC_GAIN
                a = np.clip(a, -32768, 32767).astype(np.int16).tobytes()
                if self.rec.AcceptWaveform(a):
                    r = json.loads(self.rec.Result())
                    words = r.get("result", [])
                    text = r.get("text", "").strip()
                    conf = float(np.mean([w["conf"] for w in words])) if words else 0.0
                    if text:
                        self.q.put((text, conf))
            p.kill()
            time.sleep(1)

    def get(self, timeout=None):
        try:
            return self.q.get(timeout=timeout)
        except queue.Empty:
            return None


# ------------------------------------------------------------------ brain
def imu_temp():
    try:
        from smbus2 import SMBus
        with SMBus(1) as b:
            b.write_byte_data(0x68, 0x6B, 0)
            h, l = b.read_i2c_block_data(0x68, 0x41, 2)
            v = (h << 8) | l
            v = v - 65536 if v > 32767 else v
            return f"{v / 340.0 + 36.53:.0f}"
    except Exception:
        return "unknown"


def fill(reply):
    now = datetime.now()
    return reply.format(time=now.strftime("%I:%M %p").lstrip("0"), date=now.strftime("%A, %d %B %Y"), temp=imu_temp())


def strip_wake(text):
    for w in sorted(WAKE, key=len, reverse=True):
        if text.startswith(w):
            return True, text[len(w):].strip()
    return False, text


def match(text):
    text = text.replace("[unk]", "").strip()
    best, best_len = None, 0
    for it in INTENTS:
        for p in it["phrases"]:
            if (f" {p} " in f" {text} ") and len(p) > best_len:
                best, best_len = it, len(p)
    return best


def answer(voice, face, text):
    it = match(text)
    face.mode = "think"
    time.sleep(0.4)
    if it is None:
        voice.say(random.choice(NOT_UNDERSTOOD), "normal")
        return False
    voice.say(fill(random.choice(it["replies"])), it.get("mood", "normal"))
    return bool(it.get("end"))


def main():
    face = Face()
    voice = Voice(face)
    ears = Ears(voice)
    print("Ready. Say: Hey Delibot")
    try:
        while True:
            face.mode, face.mood = "idle", "normal"
            got = ears.get()
            if not got:
                continue
            text, conf = got
            woke, rest = strip_wake(text)
            print(f"heard: '{text}' (confidence {conf:.2f})")
            if not woke or conf < 0.55:
                continue
            face.mode = "listen"
            if rest and rest != "[unk]":
                if answer(voice, face, rest):
                    continue
            else:
                voice.say(random.choice(LISTENING), "happy")
            # conversation: keep listening without the wake word
            deadline = time.time() + CONVO_TIMEOUT
            while time.time() < deadline:
                face.mode, face.mood = "listen", "normal"
                got = ears.get(timeout=max(0.1, deadline - time.time()))
                if not got:
                    break
                text, conf = got
                print(f"heard: '{text}' (confidence {conf:.2f})")
                _, text = strip_wake(text)
                if not text or text == "[unk]":
                    continue
                if answer(voice, face, text):
                    break
                deadline = time.time() + CONVO_TIMEOUT
    except KeyboardInterrupt:
        pass
    finally:
        face.off()


if __name__ == "__main__":
    main()
