# Camera frames from GStreamer, sent to the browser with WebRTC (MJPEG if aiortc is missing)
import asyncio, fractions, subprocess, threading, time
import numpy as np
import config as C

try:
    from aiortc import RTCPeerConnection, RTCSessionDescription, VideoStreamTrack
    from av import VideoFrame
    HAVE_RTC = True
except Exception:
    HAVE_RTC = False


class Camera:
    def __init__(self, sim=False):
        self.sim = sim
        self.frame = None            # I420 bytes (WebRTC) or JPEG bytes (MJPEG)
        self.cond = threading.Condition()
        self.proc = None
        self.mode = "webrtc" if HAVE_RTC else "mjpeg"
        threading.Thread(target=self._sim_loop if sim else self._loop, daemon=True).start()

    def _cmd(self):
        cmd = ["gst-launch-1.0", "-q", "libcamerasrc", "!", f"video/x-raw,width={C.CAM_W},height={C.CAM_H}", "!",
               "videoconvert", "!", "videorate", "!"]
        if C.CAM_FLIP != "none":
            cmd += ["videoflip", f"method={C.CAM_FLIP}", "!"]
        if self.mode == "webrtc":
            cmd += [f"video/x-raw,format=I420,width={C.CAM_W},height={C.CAM_H},framerate={C.CAM_FPS}/1", "!", "fdsink", "fd=1"]
        else:
            cmd += [f"video/x-raw,framerate={C.CAM_FPS}/1", "!", "jpegenc", "quality=70", "!", "fdsink", "fd=1"]
        return cmd

    def _publish(self, data):
        with self.cond:
            self.frame = data
            self.cond.notify_all()

    def _loop(self):
        size = C.CAM_W * C.CAM_H * 3 // 2
        while True:
            try:
                self.proc = subprocess.Popen(self._cmd(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                out = self.proc.stdout
                if self.mode == "webrtc":
                    while True:
                        data = out.read(size)
                        if not data or len(data) < size:
                            break
                        self._publish(data)
                else:
                    buf = b""
                    while True:
                        chunk = out.read(65536)
                        if not chunk:
                            break
                        buf += chunk
                        while True:
                            s = buf.find(b"\xff\xd8")
                            e = buf.find(b"\xff\xd9", s + 2) if s >= 0 else -1
                            if s < 0:
                                buf = b""
                                break
                            if e < 0:
                                buf = buf[s:]
                                break
                            self._publish(buf[s:e + 2])
                            buf = buf[e + 2:]
            except Exception as ex:
                print("camera error:", ex)
            if self.proc:
                self.proc.kill()
            time.sleep(2)

    def _sim_loop(self):
        """test pattern for the simulator"""
        y = np.tile(np.linspace(40, 200, C.CAM_W, dtype=np.uint8), (C.CAM_H, 1))
        uv = np.full((C.CAM_H // 2, C.CAM_W), 128, np.uint8)
        k = 0
        while True:
            img = y.copy()
            x = (k * 8) % C.CAM_W
            img[:, x:x + 20] = 255
            k += 1
            if self.mode == "webrtc":
                self._publish(np.vstack([img, uv]).tobytes())
            else:
                from io import BytesIO
                from PIL import Image
                b = BytesIO()
                Image.fromarray(img).save(b, "JPEG", quality=60)
                self._publish(b.getvalue())
            time.sleep(1.0 / C.CAM_FPS)

    def latest(self):
        return self.frame

    def close(self):
        if self.proc:
            self.proc.kill()


if HAVE_RTC:
    class CamTrack(VideoStreamTrack):
        def __init__(self, cam):
            super().__init__()
            self.cam = cam

        async def recv(self):
            pts, time_base = await self.next_timestamp()
            data = self.cam.latest()
            if data is None:
                arr = np.zeros((C.CAM_H * 3 // 2, C.CAM_W), np.uint8)
                arr[C.CAM_H:] = 128
            else:
                arr = np.frombuffer(data, np.uint8).reshape(C.CAM_H * 3 // 2, C.CAM_W)
            frame = VideoFrame.from_ndarray(arr, format="yuv420p")
            frame.pts, frame.time_base = pts, time_base
            return frame

    PCS = set()

    async def answer_offer(cam, sdp, typ):
        pc = RTCPeerConnection()
        PCS.add(pc)

        @pc.on("connectionstatechange")
        async def on_state():
            if pc.connectionState in ("failed", "closed"):
                await pc.close()
                PCS.discard(pc)

        pc.addTrack(CamTrack(cam))
        await pc.setRemoteDescription(RTCSessionDescription(sdp=sdp, type=typ))
        ans = await pc.createAnswer()
        await pc.setLocalDescription(ans)
        return {"sdp": pc.localDescription.sdp, "type": pc.localDescription.type}

    async def close_all():
        await asyncio.gather(*[pc.close() for pc in list(PCS)])
        PCS.clear()
