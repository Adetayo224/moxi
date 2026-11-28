# Named maps. Each map has its own folder with the grid, the places and the objects.
import json, math, os, re, shutil, threading, time
import numpy as np
from scipy.ndimage import distance_transform_edt
import config as C


def clean(name):
    name = re.sub(r"[^a-zA-Z0-9 ]", "", str(name)).strip().lower()
    return re.sub(r"\s+", " ", name)[:40]


class MapStore:
    def __init__(self, slam, nav, sim=False):
        self.slam, self.nav = slam, nav
        self.root = os.path.join(C.DATA_DIR, "sim_maps" if sim else "maps")
        self.cur_file = os.path.join(C.DATA_DIR, "sim_current_map.txt" if sim else "current_map.txt")
        os.makedirs(self.root, exist_ok=True)
        self.lock = threading.RLock()
        self.places, self.objects = {}, {}
        self.saved_version = -1
        self.on_change = None            # called when names change (the voice grammar is rebuilt)
        self._migrate(sim)
        name = None
        try:
            name = open(self.cur_file).read().strip()
        except Exception:
            pass
        if not name or not os.path.isdir(self._dir(name)):
            names = self.list()
            name = names[0]["name"] if names else "first map"
        self.name = name
        self.load(name)
        threading.Thread(target=self._autosave, daemon=True).start()

    # ---------- files ----------
    def _dir(self, name):
        return os.path.join(self.root, name)

    def _migrate(self, sim):
        """the old single map from the first version becomes the map called 'first map'"""
        old = os.path.join(C.DATA_DIR, "sim_map.npz" if sim else "map.npz")
        oldp = os.path.join(C.DATA_DIR, "sim_places.json" if sim else "places.json")
        if os.path.exists(old) and not os.listdir(self.root):
            d = self._dir("first map")
            os.makedirs(d, exist_ok=True)
            shutil.move(old, os.path.join(d, "map.npz"))
            if os.path.exists(oldp):
                places = json.load(open(oldp))
                json.dump({clean(k): v for k, v in places.items() if clean(k)}, open(os.path.join(d, "places.json"), "w"), indent=1)
                os.remove(oldp)
            print("moved the old map into 'first map'")

    def list(self):
        out = []
        for n in sorted(os.listdir(self.root)):
            d = self._dir(n)
            if not os.path.isdir(d):
                continue
            f = os.path.join(d, "map.npz")
            out.append({"name": n, "time": os.path.getmtime(f) if os.path.exists(f) else 0})
        out.sort(key=lambda m: -m["time"])
        return out

    def save(self):
        with self.lock:
            d = self._dir(self.name)
            os.makedirs(d, exist_ok=True)
            g = self.slam.grid
            with g.lock:
                log = g.log.copy()
                ver = g.version
            p = self.slam.current_pose()
            np.savez_compressed(os.path.join(d, "map.npz"), log=log, pose=np.array(p), res=g.res, origin=g.origin)
            json.dump(self.places, open(os.path.join(d, "places.json"), "w"), indent=1)
            json.dump(self.objects, open(os.path.join(d, "objects.json"), "w"), indent=1)
            open(self.cur_file, "w").write(self.name)
            self.saved_version = ver

    def _save_names(self):
        d = self._dir(self.name)
        os.makedirs(d, exist_ok=True)
        json.dump(self.places, open(os.path.join(d, "places.json"), "w"), indent=1)
        json.dump(self.objects, open(os.path.join(d, "objects.json"), "w"), indent=1)
        if self.on_change:
            threading.Thread(target=self.on_change, daemon=True).start()

    def load(self, name):
        name = clean(name)
        with self.lock:
            self.nav.stop()
            d = self._dir(name)
            g = self.slam.grid
            f = os.path.join(d, "map.npz")
            ok = False
            if os.path.exists(f):
                m = np.load(f)
                if m["log"].shape == g.log.shape:
                    with g.lock:
                        g.log[:] = m["log"]
                        occ = g.log > 0.6
                        dist = distance_transform_edt(~occ) * g.res if occ.any() else np.full(g.log.shape, 9.0)
                        g.field = np.exp(-(dist ** 2) / (2 * 0.06 ** 2)).astype(np.float32)
                        g.version += 1
                    self.slam.set_pose(tuple(m["pose"]), search=True)
                    ok = True
                else:
                    print("saved map has a different size")
            if not ok:
                g.clear()
                self.slam.set_pose((0.0, 0.0, 0.0), search=False)
            self.name = name
            self.places = self._read(d, "places.json")
            self.objects = self._read(d, "objects.json")
            os.makedirs(d, exist_ok=True)
            open(self.cur_file, "w").write(name)
            self.saved_version = g.version
            print(f"map '{name}' {'loaded' if ok else 'is new'}: {len(self.places)} places, {len(self.objects)} objects")
        if self.on_change:
            threading.Thread(target=self.on_change, daemon=True).start()
        return ok

    @staticmethod
    def _read(d, fname):
        try:
            return json.load(open(os.path.join(d, fname)))
        except Exception:
            return {}

    def new(self, name=None):
        """save the current map, then start an empty one where the robot stands now"""
        name = clean(name) if name else ""
        existing = {m["name"] for m in self.list()}
        if not name:
            k = 1
            while f"map {k}" in existing:
                k += 1
            name = f"map {k}"
        if name in existing:
            return None
        with self.lock:
            try:
                self.save()
            except Exception as e:
                print("save error:", e)
            self.nav.stop()
            self.slam.grid.clear()
            self.slam.set_pose((0.0, 0.0, 0.0), search=False)
            self.slam.locked = False
            self.name, self.places, self.objects = name, {}, {}
            self.save()
        if self.on_change:
            threading.Thread(target=self.on_change, daemon=True).start()
        return name

    def delete(self, name):
        name = clean(name)
        if name == self.name or not os.path.isdir(self._dir(name)):
            return False
        shutil.rmtree(self._dir(name))
        return True

    def _autosave(self):
        while True:
            time.sleep(30)
            try:
                if self.slam.grid.version != self.saved_version:
                    self.save()
            except Exception as e:
                print("autosave error:", e)

    # ---------- places and objects ----------
    def add_place(self, name, x, y, theta=None):
        name = clean(name)
        if not name:
            return False
        with self.lock:
            self.objects.pop(name, None)
            self.places[name] = [round(x, 3), round(y, 3), None if theta is None else round(theta, 4)]
            self._save_names()
        return True

    def add_object(self, name, x, y):
        name = clean(name)
        if not name:
            return False
        with self.lock:
            self.places.pop(name, None)
            self.objects[name] = [round(x, 3), round(y, 3)]
            self._save_names()
        return True

    def remove(self, name):
        name = clean(name)
        with self.lock:
            a = self.places.pop(name, None)
            b = self.objects.pop(name, None)
            self._save_names()
        return a is not None or b is not None

    def names(self):
        return sorted(set(self.places) | set(self.objects))

    def approach(self, obj, robot_xy):
        """a free spot next to an object, close to it, preferring the side the robot comes from"""
        g = self.slam.grid
        with g.lock:
            log = g.log.copy()
        ix, iy = int((obj[0] - g.origin) / g.res), int((obj[1] - g.origin) / g.res)
        w = int(1.5 / g.res)
        x0, y0 = max(0, ix - w), max(0, iy - w)
        sub = log[y0:iy + w + 1, x0:ix + w + 1]
        occ = sub > 0.6
        dist = distance_transform_edt(~occ) * g.res if occ.any() else np.full(sub.shape, 9.0)
        r = C.ROBOT_RADIUS + C.SAFETY_MARGIN
        ok = (sub < -0.3) & (dist >= r)
        ys, xs = np.nonzero(ok)
        if len(xs) == 0:
            return None
        wx = (xs + x0 + 0.5) * g.res + g.origin
        wy = (ys + y0 + 0.5) * g.res + g.origin
        d_obj = np.hypot(wx - obj[0], wy - obj[1])
        d_rob = np.hypot(wx - robot_xy[0], wy - robot_xy[1])
        k = int(np.argmin(d_obj + 0.15 * d_rob))
        x, y = float(wx[k]), float(wy[k])
        return x, y, math.atan2(obj[1] - y, obj[0] - x)

    def go(self, name):
        """start driving to a place or object by name. Returns True if the name is known."""
        name = clean(name)
        if name in self.places:
            p = self.places[name]
            self.nav.go(p[0], p[1], p[2], name)
            return True
        if name in self.objects:
            o = self.objects[name]
            pose = self.slam.current_pose()
            a = self.approach(o, pose[:2])
            if a is None:
                self.nav.go(o[0], o[1], None, name)
            else:
                self.nav.go(a[0], a[1], a[2], name)
            return True
        return False

    def nearest(self, xy, max_d=1.5):
        best, bd = None, max_d
        for n, p in list(self.places.items()) + list(self.objects.items()):
            d = math.hypot(p[0] - xy[0], p[1] - xy[1])
            if d < bd:
                best, bd = n, d
        return best
