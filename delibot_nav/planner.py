# A* path planning on the occupancy grid
import heapq, math
import numpy as np
from scipy.ndimage import distance_transform_edt
import config as C


def plan(grid, start, goal):
    """start, goal: (x, y) in metres. Returns list of (x, y) or None, plus a reason."""
    with grid.lock:
        log = grid.log.copy()
    f = max(1, int(round(C.PLAN_RES / grid.res)))
    n = log.shape[0] // f
    log = log[:n * f, :n * f].reshape(n, f, n, f)
    occ = (log > 0.6).any(axis=(1, 3))
    known = (np.abs(log) > 0.3).any(axis=(1, 3))
    res = grid.res * f
    org = grid.origin

    def cell(p):
        return int((p[0] - org) / res), int((p[1] - org) / res)

    sx, sy = cell(start)
    gx, gy = cell(goal)
    if not (0 <= sx < n and 0 <= sy < n and 0 <= gx < n and 0 <= gy < n):
        return None, "goal is outside the map"

    # work only in a window around the known area, the robot and the goal
    ys, xs = np.nonzero(known | occ)
    pad = int(1.5 / res)
    x0 = max(0, min([sx, gx] + ([xs.min()] if len(xs) else [])) - pad)
    x1 = min(n, max([sx, gx] + ([xs.max()] if len(xs) else [])) + pad + 1)
    y0 = max(0, min([sy, gy] + ([ys.min()] if len(ys) else [])) - pad)
    y1 = min(n, max([sy, gy] + ([ys.max()] if len(ys) else [])) + pad + 1)
    occ_w = occ[y0:y1, x0:x1]
    known_w = known[y0:y1, x0:x1]
    dist = distance_transform_edt(~occ_w) * res if occ_w.any() else np.full(occ_w.shape, 99.0)
    r = C.ROBOT_RADIUS + C.SAFETY_MARGIN
    blocked = dist < r
    cost = 1.0 + 4.0 * np.exp(-np.clip(dist - r, 0, None) / 0.15) + np.where(known_w, 0.0, 1.5)
    H, W = occ_w.shape
    s = (sy - y0, sx - x0)
    g = (gy - y0, gx - x0)

    # let the robot leave a tight spot: clear the blocked cells around the start
    if blocked[s]:
        yy, xx = np.ogrid[:H, :W]
        near = (yy - s[0]) ** 2 + (xx - s[1]) ** 2 <= (r / res + 1) ** 2
        blocked = blocked & ~(near & (dist > 0.06))
    # if the goal is too close to a wall, use the nearest free cell
    if blocked[g]:
        free = np.argwhere(~blocked)
        if len(free) == 0:
            return None, "no free space"
        d2 = ((free - np.array(g)) ** 2).sum(1)
        k = int(np.argmin(d2))
        if d2[k] * res * res > 0.5 ** 2:
            return None, "goal is inside an obstacle"
        g = tuple(free[k])

    nbr = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
           (-1, -1, 1.414), (-1, 1, 1.414), (1, -1, 1.414), (1, 1, 1.414)]
    INF = 1e18
    gs = np.full((H, W), INF)
    came = np.full((H, W, 2), -1, np.int32)
    gs[s] = 0.0
    openh = [(0.0, s)]
    found = False
    while openh:
        fcur, cur = heapq.heappop(openh)
        if cur == g:
            found = True
            break
        cy, cx = cur
        base = gs[cy, cx]
        if fcur - math.hypot(cy - g[0], cx - g[1]) > base + 1e-6:
            continue
        for dy, dx, dd in nbr:
            ny, nx = cy + dy, cx + dx
            if ny < 0 or nx < 0 or ny >= H or nx >= W or blocked[ny, nx]:
                continue
            ng = base + dd * cost[ny, nx]
            if ng < gs[ny, nx]:
                gs[ny, nx] = ng
                came[ny, nx] = (cy, cx)
                heapq.heappush(openh, (ng + math.hypot(ny - g[0], nx - g[1]), (ny, nx)))
    if not found:
        return None, "no path found"
    cells = [g]
    while cells[-1] != s:
        py, px = came[cells[-1]]
        cells.append((int(py), int(px)))
    cells.reverse()

    # shortcut: skip cells while the straight line stays clear and away from walls
    def clear(a, b):
        k = int(max(abs(a[0] - b[0]), abs(a[1] - b[1])) * 2) + 1
        for t in np.linspace(0, 1, k + 1):
            y = int(round(a[0] + (b[0] - a[0]) * t))
            x = int(round(a[1] + (b[1] - a[1]) * t))
            if blocked[y, x] or cost[y, x] > 2.5:
                return False
        return True

    pts = [cells[0]]
    i = 0
    while i < len(cells) - 1:
        j = len(cells) - 1
        while j > i + 1 and not clear(cells[i], cells[j]):
            j -= 1
        pts.append(cells[j])
        i = j
    path = [((x + x0 + 0.5) * res + org, (y + y0 + 0.5) * res + org) for y, x in pts]
    path[0] = (start[0], start[1])
    if tuple(g) == (gy - y0, gx - x0):
        path[-1] = (goal[0], goal[1])
    # resample every 5 cm
    out = [path[0]]
    for a, b in zip(path, path[1:]):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        k = max(1, int(L / 0.05))
        for t in range(1, k + 1):
            out.append((a[0] + (b[0] - a[0]) * t / k, a[1] + (b[1] - a[1]) * t / k))
    return out, "ok"
