#!/usr/bin/env python3
# Delibot autonomous navigation: map, named places, click to go, live video.
# Run on the robot:   sudo python3 app.py
# Run the simulator:  python3 app.py --sim
import asyncio, io, json, math, os, ssl, subprocess, sys, threading, time
import numpy as np
from aiohttp import web
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.chdir(HERE)
import config as C
from slam import Odometry, Slam
from navigator import Navigator
from maps import MapStore
from joystick import Pad
from assistant import Brain, map_word
import camera as camlib

SIM = "--sim" in sys.argv
if SIM:
    from sim import SimRobot as Robot
else:
    from hardware import RealRobot as Robot

os.makedirs(C.DATA_DIR, exist_ok=True)

robot = Robot()
odom = Odometry(robot)
slam = Slam(robot, odom)
nav = Navigator(robot, slam, odom)
cam = camlib.Camera(sim=SIM)
maps = MapStore(slam, nav, sim=SIM)
pad = None if SIM else Pad(nav)
brain = Brain(nav, slam, maps, cam, pad)

# ---------- web ----------
png_cache = {"ver": -1, "data": b""}


def map_png():
    g = slam.grid
    if png_cache["ver"] != g.version:
        with g.lock:
            log = g.log.copy()
            ver = g.version
        img = np.full(log.shape, 128, np.uint8)
        img[log < -0.3] = 245
        img[log > 0.6] = 20
        img = np.flipud(img)                      # row 0 is the top (largest y)
        b = io.BytesIO()
        Image.fromarray(img).save(b, "PNG", optimize=False)
        png_cache.update(ver=ver, data=b.getvalue())
    return png_cache["data"]


async def index(request):
    return web.FileResponse(os.path.join(HERE, "static", "index.html"))


async def get_map(request):
    return web.Response(body=map_png(), content_type="image/png", headers={"Cache-Control": "no-store"})


async def get_state(request):
    p = slam.current_pose()
    sw = slam.scan_world
    if len(sw) > 360:
        sw = sw[:: len(sw) // 360 + 1]
    lid = robot.lidar
    return web.json_response({
        "pose": [round(p[0], 3), round(p[1], 3), round(p[2], 4)],
        "scan": np.round(sw, 3).tolist(),
        "quality": round(slam.quality, 2),
        "locked": slam.locked,
        "map": {"ver": slam.grid.version, "n": slam.grid.n, "res": slam.grid.res, "origin": slam.grid.origin},
        "nav": nav.state(),
        "places": maps.places,
        "objects": maps.objects,
        "map_name": maps.name,
        "pad": pad.state() if pad else {"connected": False},
        "talk": brain.info(),
        "imu": robot.imu.data,
        "lidar": {"ok": lid.ok, "port": lid.port, "fmt": lid.fmt, "pps": lid.pps},
        "video": cam.mode,
        "sim": SIM,
    })


async def post(request):
    try:
        return await request.json()
    except Exception:
        return {}


async def cmd(request):
    m = await post(request)
    nav.manual(m.get("keys", {}), m.get("speed", 50))
    return web.json_response({"ok": True})


async def goal(request):
    m = await post(request)
    nav.go(float(m["x"]), float(m["y"]), None if m.get("theta") is None else float(m["theta"]), m.get("name"))
    return web.json_response({"ok": True})


async def stop(request):
    nav.stop()
    return web.json_response({"ok": True})


async def set_pose(request):
    m = await post(request)
    nav.stop()
    slam.set_pose((float(m["x"]), float(m["y"]), float(m.get("theta") or 0.0)), search=True)
    return web.json_response({"ok": True})


async def add_place(request):
    m = await post(request)
    th = m.get("theta")
    ok = maps.add_place(m.get("name", ""), float(m["x"]), float(m["y"]), None if th is None else float(th))
    return web.json_response({"ok": ok})


async def add_object(request):
    m = await post(request)
    ok = maps.add_object(m.get("name", ""), float(m["x"]), float(m["y"]))
    return web.json_response({"ok": ok})


async def del_name(request):
    m = await post(request)
    return web.json_response({"ok": maps.remove(m.get("name", ""))})


async def go_name(request):
    m = await post(request)
    return web.json_response({"ok": maps.go(m.get("name", ""))})


async def list_maps(request):
    return web.json_response({"current": maps.name, "maps": maps.list()})


async def map_action(request):
    m = await post(request)
    a = m.get("action")
    loop = asyncio.get_running_loop()
    if a == "save":
        await loop.run_in_executor(None, maps.save)
    elif a == "new":
        name = await loop.run_in_executor(None, maps.new, m.get("name") or None)
        if not name:
            return web.json_response({"ok": False, "err": "a map with that name already exists"})
        brain.say(f"I started a new map called {name}. Drive me around so I can learn it.", "happy", wait=False)
    elif a == "load":
        await loop.run_in_executor(None, maps.save)
        await loop.run_in_executor(None, maps.load, m.get("name", ""))
        brain.say(f"I loaded {map_word(maps.name)}. If I look lost, show me where I am on the map.", "normal", wait=False)
    elif a == "delete":
        if not maps.delete(m.get("name", "")):
            return web.json_response({"ok": False, "err": "cannot delete the map in use"})
    elif a == "lock":
        slam.locked = bool(m.get("locked"))
    return web.json_response({"ok": True, "current": maps.name})


async def say_cmd(request):
    m = await post(request)
    text = str(m.get("text", ""))[:200]
    reply = await asyncio.get_running_loop().run_in_executor(None, brain.command, text, "typed")
    return web.json_response({"ok": True, "text": text, "reply": reply})


async def voice_cmd(request):
    pcm = await request.read()
    if not brain.ears:
        return web.json_response({"ok": False, "err": "speech recognition is not installed"})
    loop = asyncio.get_running_loop()
    text = await loop.run_in_executor(None, brain.ears.transcribe, pcm)
    if not text:
        return web.json_response({"ok": False, "err": "I did not hear any command"})
    reply = await loop.run_in_executor(None, brain.command, text, "web voice")
    return web.json_response({"ok": True, "text": text, "reply": reply})


async def display(request):
    m = await post(request)
    if m.get("mode") in ("face", "camera"):
        brain.face.display = m["mode"]
    return web.json_response({"ok": True})


async def offer(request):
    if not camlib.HAVE_RTC:
        return web.json_response({"err": "no webrtc"}, status=400)
    m = await post(request)
    return web.json_response(await camlib.answer_offer(cam, m["sdp"], m["type"]))


async def mjpeg(request):
    resp = web.StreamResponse(headers={"Content-Type": "multipart/x-mixed-replace; boundary=frame", "Cache-Control": "no-store"})
    await resp.prepare(request)
    last = None
    try:
        while True:
            f = cam.latest()
            if f is not None and f is not last and cam.mode == "mjpeg":
                last = f
                await resp.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(f)).encode() + b"\r\n\r\n" + f + b"\r\n")
            await asyncio.sleep(1.0 / C.CAM_FPS)
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    return resp


async def on_shutdown(app):
    if camlib.HAVE_RTC:
        await camlib.close_all()


def main():
    app = web.Application(client_max_size=8 * 1024 * 1024)
    app.router.add_get("/", index)
    app.router.add_get("/api/map.png", get_map)
    app.router.add_get("/api/state", get_state)
    app.router.add_post("/api/cmd", cmd)
    app.router.add_post("/api/goal", goal)
    app.router.add_post("/api/stop", stop)
    app.router.add_post("/api/pose", set_pose)
    app.router.add_post("/api/place/add", add_place)
    app.router.add_post("/api/object/add", add_object)
    app.router.add_post("/api/name/delete", del_name)
    app.router.add_post("/api/name/go", go_name)
    app.router.add_get("/api/maps", list_maps)
    app.router.add_post("/api/map", map_action)
    app.router.add_post("/api/say", say_cmd)
    app.router.add_post("/api/voice", voice_cmd)
    app.router.add_post("/api/display", display)
    app.router.add_post("/api/offer", offer)
    app.router.add_get("/stream", mjpeg)
    app.on_shutdown.append(on_shutdown)
    host = "localhost" if SIM else "samfred.local"
    print(f"Delibot running{' (simulator)' if SIM else ''}.")
    print(f"  http://{host}:{C.PORT}")
    try:
        asyncio.run(serve(app))
    except KeyboardInterrupt:
        pass
    finally:
        try:
            maps.save()
            print("map saved")
        except Exception:
            pass
        nav.stop()
        robot.close()
        cam.close()
        brain.close()


def ssl_context():
    """self signed certificate so the browser allows the microphone"""
    cert, key = os.path.join(C.DATA_DIR, "cert.pem"), os.path.join(C.DATA_DIR, "key.pem")
    if not os.path.exists(cert):
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert,
                        "-days", "3650", "-subj", "/CN=samfred.local"], capture_output=True)
    if not os.path.exists(cert):
        return None
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(cert, key)
    return ctx


async def serve(app):
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", C.PORT).start()
    ctx = ssl_context()
    if ctx:
        await web.TCPSite(runner, "0.0.0.0", C.HTTPS_PORT, ssl_context=ctx).start()
        print(f"  https://{'localhost' if SIM else 'samfred.local'}:{C.HTTPS_PORT}  (use this one to talk from the browser)")
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    main()
