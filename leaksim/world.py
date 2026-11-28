"""Factory floor map: obstacles, occupancy grid and clearance (distance to equipment)."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage


@dataclass
class FactoryMap:
    width: float
    height: float
    resolution: float
    obstacles: list = field(default_factory=list)

    def __post_init__(self):
        self.nx = int(round(self.width / self.resolution))
        self.ny = int(round(self.height / self.resolution))
        xs = (np.arange(self.nx) + 0.5) * self.resolution
        ys = (np.arange(self.ny) + 0.5) * self.resolution
        self.xc, self.yc = np.meshgrid(xs, ys)  # cell centres, shape (ny, nx)
        occ = np.zeros((self.ny, self.nx), dtype=bool)
        for ob in self.obstacles:
            occ |= self._mask(ob, self.xc, self.yc)
        self.occ = occ
        # Distance from each cell centre to the nearest obstacle cell or the outer wall.
        dist_obs = ndimage.distance_transform_edt(~occ) * self.resolution
        dist_wall = np.minimum.reduce([self.xc, self.width - self.xc, self.yc, self.height - self.yc])
        self.clearance_grid = np.minimum(dist_obs, dist_wall + 0.5 * self.resolution)

    # ------------------------------------------------------------------ geometry
    @staticmethod
    def _mask(ob, x, y):
        if ob["type"] == "circle":
            return (x - ob["x"]) ** 2 + (y - ob["y"]) ** 2 <= ob["r"] ** 2
        if ob["type"] == "rect":
            return (x >= ob["x0"]) & (x <= ob["x1"]) & (y >= ob["y0"]) & (y <= ob["y1"])
        raise ValueError(f"unknown obstacle type {ob['type']}")

    @classmethod
    def from_config(cls, cfg: dict) -> "FactoryMap":
        return cls(cfg["width"], cfg["height"], cfg["resolution"], list(cfg.get("obstacles", [])))

    def cell_of(self, x, y):
        j = np.clip((np.asarray(x) / self.resolution).astype(int), 0, self.nx - 1)
        i = np.clip((np.asarray(y) / self.resolution).astype(int), 0, self.ny - 1)
        return i, j

    def inside(self, x, y):
        x = np.asarray(x)
        y = np.asarray(y)
        return (x >= 0) & (x < self.width) & (y >= 0) & (y < self.height)

    def is_obstacle(self, x, y):
        """True where (x, y) lies in equipment (points outside the hall are not obstacles)."""
        i, j = self.cell_of(x, y)
        return self.occ[i, j] & self.inside(x, y)

    def clearance(self, x, y):
        i, j = self.cell_of(x, y)
        c = self.clearance_grid[i, j]
        return np.where(self.inside(x, y), c, -1.0)

    def random_free_point(self, rng, clearance=0.5, max_tries=10000):
        for _ in range(max_tries):
            x = rng.uniform(0, self.width)
            y = rng.uniform(0, self.height)
            if self.clearance(x, y) >= clearance:
                return np.array([x, y])
        raise RuntimeError("could not sample a free point")
