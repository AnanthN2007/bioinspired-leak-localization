"""A* path planning on the occupancy grid and a simple waypoint follower (numpy + stdlib only)."""
from __future__ import annotations

import heapq

import numpy as np

from .interface import MapInfo

_MOVES = [(0, 1, 1.0), (0, -1, 1.0), (1, 0, 1.0), (-1, 0, 1.0),
          (1, 1, 2 ** 0.5), (1, -1, 2 ** 0.5), (-1, 1, 2 ** 0.5), (-1, -1, 2 ** 0.5)]


def _nearest_free(grid, cell):
    if not grid[cell]:
        return cell
    free = np.argwhere(~grid)
    if len(free) == 0:
        return None
    d = ((free - np.array(cell)) ** 2).sum(axis=1)
    return tuple(free[np.argmin(d)])


def astar(map_info: MapInfo, start, goal, grid=None):
    """Shortest 8-connected path from start (x, y) to goal (x, y), avoiding the
    inflated obstacles. Returns a list of (x, y) waypoints, or None."""
    grid = map_info.inflated if grid is None else grid
    res = map_info.resolution
    ny, nx = grid.shape
    s = _nearest_free(grid, map_info.cell(*start))
    g = _nearest_free(grid, map_info.cell(*goal))
    if s is None or g is None:
        return None
    open_heap = [(0.0, s)]
    came = {s: None}
    cost = {s: 0.0}
    gi, gj = g
    while open_heap:
        _, cur = heapq.heappop(open_heap)
        if cur == g:
            break
        ci, cj = cur
        for di, dj, w in _MOVES:
            ni, nj = ci + di, cj + dj
            if ni < 0 or nj < 0 or ni >= ny or nj >= nx or grid[ni, nj]:
                continue
            if di and dj and (grid[ci + di, cj] or grid[ci, cj + dj]):
                continue  # no corner cutting
            nc = cost[cur] + w
            if nc < cost.get((ni, nj), np.inf):
                cost[(ni, nj)] = nc
                came[(ni, nj)] = cur
                h = np.hypot(ni - gi, nj - gj)
                heapq.heappush(open_heap, (nc + h, (ni, nj)))
    if g not in came:
        return None
    cells = []
    c = g
    while c is not None:
        cells.append(c)
        c = came[c]
    cells.reverse()
    pts = [((j + 0.5) * res, (i + 0.5) * res) for i, j in cells]
    return simplify(map_info, pts, grid)


def simplify(map_info, pts, grid):
    """Drop waypoints that can be skipped with a straight, collision-free segment."""
    if len(pts) <= 2:
        return pts
    out = [pts[0]]
    k = 0
    while k < len(pts) - 1:
        nxt = k + 1
        for m in range(len(pts) - 1, k, -1):
            if _segment_free(map_info, pts[k], pts[m], grid):
                nxt = m
                break
        out.append(pts[nxt])
        k = nxt
    return out


def _segment_free(map_info, a, b, grid):
    d = np.hypot(b[0] - a[0], b[1] - a[1])
    n = max(2, int(d / (map_info.resolution * 0.5)))
    for t in np.linspace(0, 1, n):
        if map_info.blocked(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), grid):
            return False
    return True


def path_length(pts):
    if not pts or len(pts) < 2:
        return 0.0
    p = np.asarray(pts)
    return float(np.hypot(*np.diff(p, axis=0).T).sum())


class PathFollower:
    def __init__(self, waypoints, reach=0.35):
        self.wps = list(waypoints)
        self.reach = reach

    def done(self):
        return not self.wps

    def heading(self, x, y):
        while self.wps and np.hypot(self.wps[0][0] - x, self.wps[0][1] - y) < self.reach:
            self.wps.pop(0)
        if not self.wps:
            return None
        wx, wy = self.wps[0]
        return np.arctan2(wy - y, wx - x)
