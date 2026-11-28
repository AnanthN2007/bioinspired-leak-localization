"""Wind field around equipment.

The steady part of the flow is a potential flow through the hall: we solve
Laplace's equation for the velocity potential on the grid with no flux into
equipment and an open outer boundary. Because the problem is linear, we solve
it once for a unit wind along +x and once along +y; the flow for any mean wind
vector (Ux, Uy) is then Ux * field_x + Uy * field_y. This makes a slowly
drifting wind direction essentially free to simulate.

On top of that, an Ornstein-Uhlenbeck process makes the mean direction and
speed drift slowly in time, and a turbulence map raises filament dispersion
in the wake of equipment (potential flow itself has no wake).
"""
from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve

from .world import FactoryMap


def solve_unit_flows(fmap: FactoryMap):
    """Return (ux_x, uy_x, ux_y, uy_y): cell-centred velocities for unit +x and +y flows."""
    ny, nx, h = fmap.ny, fmap.nx, fmap.resolution
    free = ~fmap.occ
    idx = -np.ones((ny, nx), dtype=int)
    idx[free] = np.arange(free.sum())
    n = int(free.sum())
    rows, cols, vals = [], [], []
    bx = np.zeros(n)
    by = np.zeros(n)
    diag = np.zeros(n)
    fi, fj = np.nonzero(free)
    for di, dj in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        ni, nj = fi + di, fj + dj
        outside = (ni < 0) | (ni >= ny) | (nj < 0) | (nj >= nx)
        k = idx[fi, fj]
        # Neighbour inside the domain and free: regular coupling.
        inside = ~outside
        nb_free = np.zeros_like(inside)
        nb_free[inside] = free[ni[inside], nj[inside]]
        m = inside & nb_free
        rows.append(k[m])
        cols.append(idx[ni[m], nj[m]])
        vals.append(-np.ones(m.sum()))
        diag[k[m]] += 1
        # Neighbour outside the domain: Dirichlet ghost value phi = x (or y).
        m = outside
        diag[k[m]] += 1
        gx = (nj[m] + 0.5) * h
        gy = (ni[m] + 0.5) * h
        np.add.at(bx, k[m], gx)
        np.add.at(by, k[m], gy)
        # Neighbour is equipment: no-flux, nothing added.
    rows.append(np.arange(n))
    cols.append(np.arange(n))
    vals.append(diag)
    A = coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n)).tocsr()

    out = []
    for b, ghost in ((bx, lambda I, J: (J + 0.5) * h), (by, lambda I, J: (I + 0.5) * h)):
        sol = spsolve(A, b)
        phi = np.full((ny + 2, nx + 2), np.nan)
        I, J = np.meshgrid(np.arange(-1, ny + 1), np.arange(-1, nx + 1), indexing="ij")
        phi[:, :] = ghost(I, J)  # ghost ring values (interior overwritten below)
        inner = np.full((ny, nx), np.nan)
        inner[free] = sol
        phi[1:-1, 1:-1] = inner
        occ_pad = np.zeros((ny + 2, nx + 2), dtype=bool)
        occ_pad[1:-1, 1:-1] = fmap.occ
        # Face velocities, zero where a face touches equipment.
        fu = (phi[1:-1, 1:] - phi[1:-1, :-1]) / h  # (ny, nx+1) x-faces
        fu[occ_pad[1:-1, 1:] | occ_pad[1:-1, :-1]] = 0.0
        fv = (phi[1:, 1:-1] - phi[:-1, 1:-1]) / h  # (ny+1, nx) y-faces
        fv[occ_pad[1:, 1:-1] | occ_pad[:-1, 1:-1]] = 0.0
        u = 0.5 * (fu[:, 1:] + fu[:, :-1])
        v = 0.5 * (fv[1:, :] + fv[:-1, :])
        u[fmap.occ] = 0.0
        v[fmap.occ] = 0.0
        out.append((np.nan_to_num(u), np.nan_to_num(v)))
    (ux_x, uy_x), (ux_y, uy_y) = out
    return ux_x, uy_x, ux_y, uy_y


class WindModel:
    """Time-varying wind: potential-flow pattern scaled by a drifting mean wind vector."""

    def __init__(self, fmap: FactoryMap, unit_flows, speed, direction, rng,
                 drift_std=np.deg2rad(15), drift_time=30.0, speed_std=0.1,
                 turbulence=0.02, wake_turbulence=2.0):
        self.fmap = fmap
        self.ux_x, self.uy_x, self.ux_y, self.uy_y = unit_flows
        self.speed0 = speed
        self.dir0 = direction
        self.rng = rng
        self.drift_std = drift_std
        self.drift_time = drift_time
        self.speed_std = speed_std
        self.direction = direction
        self.speed = speed
        # Turbulent diffusivity map: higher in a ~1.5 m band around equipment.
        near = np.exp(-fmap.clearance_grid / 1.5)
        self.k_map = turbulence * (1.0 + wake_turbulence * near)
        self._update_field()

    def _update_field(self):
        ux = self.speed * np.cos(self.direction)
        uy = self.speed * np.sin(self.direction)
        self.u = ux * self.ux_x + uy * self.ux_y
        self.v = ux * self.uy_x + uy * self.uy_y

    def step(self, dt):
        a = dt / self.drift_time
        self.direction += -a * (self.direction - self.dir0) + self.drift_std * np.sqrt(2 * a) * self.rng.standard_normal()
        ds = self.speed_std * self.speed0
        self.speed += -a * (self.speed - self.speed0) + ds * np.sqrt(2 * a) * self.rng.standard_normal()
        self.speed = max(self.speed, 0.05)
        self._update_field()

    def _interp(self, grid, x, y):
        h = self.fmap.resolution
        gx = np.clip(np.asarray(x) / h - 0.5, 0, self.fmap.nx - 1.001)
        gy = np.clip(np.asarray(y) / h - 0.5, 0, self.fmap.ny - 1.001)
        j0 = gx.astype(int)
        i0 = gy.astype(int)
        fx = gx - j0
        fy = gy - i0
        return (grid[i0, j0] * (1 - fx) * (1 - fy) + grid[i0, j0 + 1] * fx * (1 - fy)
                + grid[i0 + 1, j0] * (1 - fx) * fy + grid[i0 + 1, j0 + 1] * fx * fy)

    def at(self, x, y):
        return self._interp(self.u, x, y), self._interp(self.v, x, y)

    def diffusivity(self, x, y):
        i, j = self.fmap.cell_of(x, y)
        return self.k_map[i, j]
