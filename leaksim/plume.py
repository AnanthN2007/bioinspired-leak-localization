"""Filament-based plume model (after Farrell et al., 2002).

The leak releases discrete puffs ("filaments") at a Poisson rate. Each filament
is carried by the local wind plus a coloured-noise eddy velocity, jittered by turbulent dispersion that is stronger
in the wake of equipment, and grows in size as it dilutes. Concentration at a
point is the sum of Gaussian contributions from all filaments. Because
filaments stay compact while the space between them is clean air, a fixed
sensor sees the on/off, intermittent signal of real plumes rather than a smooth
gradient.
"""
from __future__ import annotations

import numpy as np


class FilamentPlume:
    def __init__(self, source, wind, fmap, rng, release_rate=5.0, source_strength=20.0,
                 initial_radius=0.1, growth_rate=0.012, meander=0.15, max_age=90.0,
                 max_filaments=4000):
        self.source = np.asarray(source, dtype=float)
        self.wind = wind
        self.fmap = fmap
        self.rng = rng
        self.release_rate = release_rate
        self.Q = source_strength
        self.r0 = initial_radius
        self.growth = growth_rate
        self.meander = meander
        self.max_age = max_age
        self.max_filaments = max_filaments
        self.pos = np.zeros((0, 2))
        self.r2 = np.zeros(0)
        self.age = np.zeros(0)
        self.vel = np.zeros((0, 2))  # per-filament eddy velocity (Ornstein-Uhlenbeck)
        self.eddy_time = 2.0
        self.t = 0.0

    def step(self, dt):
        # 1. Release new filaments.
        n_new = self.rng.poisson(self.release_rate * dt)
        if n_new:
            new = self.source + 0.05 * self.rng.standard_normal((n_new, 2))
            self.pos = np.vstack([self.pos, new])
            self.r2 = np.concatenate([self.r2, np.full(n_new, self.r0 ** 2)])
            self.age = np.concatenate([self.age, self.rng.uniform(0, dt, n_new)])
            self.vel = np.vstack([self.vel, self.meander * self.rng.standard_normal((n_new, 2))])
        if len(self.pos) == 0:
            self.t += dt
            return
        # 2. Advect with the wind plus turbulent dispersion.
        x, y = self.pos[:, 0], self.pos[:, 1]
        u, v = self.wind.at(x, y)
        k = self.wind.diffusivity(x, y)
        # Eddy velocity: coloured noise with correlation time eddy_time, std `meander`.
        a = dt / self.eddy_time
        self.vel += -a * self.vel + self.meander * np.sqrt(2 * a) * self.rng.standard_normal(self.vel.shape)
        sig = np.sqrt(2 * k * dt)[:, None]
        new_pos = (self.pos + (np.column_stack([u, v]) + self.vel) * dt
                   + sig * self.rng.standard_normal(self.pos.shape))
        # 3. Filaments cannot enter equipment: those that would are kept in place.
        blocked = self.fmap.is_obstacle(new_pos[:, 0], new_pos[:, 1])
        new_pos[blocked] = self.pos[blocked]
        self.pos = new_pos
        self.r2 = self.r2 + self.growth * dt
        self.age = self.age + dt
        # 4. Remove filaments that left the hall, got too old, or exceed the budget.
        keep = self.fmap.inside(self.pos[:, 0], self.pos[:, 1]) & (self.age < self.max_age)
        if len(keep) - keep.sum() or len(keep) > self.max_filaments:
            keep &= np.cumsum(keep[::-1])[::-1] <= self.max_filaments  # drop oldest if over budget
            self.pos, self.r2, self.age, self.vel = self.pos[keep], self.r2[keep], self.age[keep], self.vel[keep]
        self.t += dt

    def concentration(self, x, y):
        """Concentration (ppm) at point(s) x, y."""
        if len(self.pos) == 0:
            return np.zeros(np.shape(x)) if np.ndim(x) else 0.0
        px = np.atleast_1d(np.asarray(x, dtype=float))[:, None]
        py = np.atleast_1d(np.asarray(y, dtype=float))[:, None]
        d2 = (px - self.pos[None, :, 0]) ** 2 + (py - self.pos[None, :, 1]) ** 2
        c = (self.Q / (2 * np.pi * self.r2))[None, :] * np.exp(-d2 / (2 * self.r2[None, :]))
        c = c.sum(axis=1)
        return c if np.ndim(x) else float(c[0])

    def concentration_grid(self, xs, ys):
        X, Y = np.meshgrid(xs, ys)
        out = np.zeros(X.size)
        flat_x, flat_y = X.ravel(), Y.ravel()
        for s in range(0, X.size, 2000):
            out[s:s + 2000] = self.concentration(flat_x[s:s + 2000], flat_y[s:s + 2000])
        return out.reshape(X.shape)
