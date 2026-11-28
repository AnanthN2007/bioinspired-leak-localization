"""Differential-drive (unicycle) robot with speed and turn-rate limits and collision checks."""
from __future__ import annotations

import numpy as np


class Robot:
    def __init__(self, fmap, start, heading=0.0, max_speed=0.5, max_turn_rate=1.5, radius=0.25):
        self.fmap = fmap
        self.x, self.y = float(start[0]), float(start[1])
        self.heading = heading
        self.max_speed = max_speed
        self.max_turn_rate = max_turn_rate
        self.radius = radius
        self.path_length = 0.0
        self.collisions = 0
        self._in_contact = False

    @property
    def pos(self):
        return np.array([self.x, self.y])

    def step(self, v, omega, dt):
        v = float(np.clip(v, 0.0, self.max_speed))
        omega = float(np.clip(omega, -self.max_turn_rate, self.max_turn_rate))
        self.heading = (self.heading + omega * dt + np.pi) % (2 * np.pi) - np.pi
        nx = self.x + v * np.cos(self.heading) * dt
        ny = self.y + v * np.sin(self.heading) * dt
        if self.fmap.clearance(nx, ny) < self.radius:
            # Bump: the robot stops. Count one collision per contact event.
            if not self._in_contact and v > 0:
                self.collisions += 1
            self._in_contact = True
            return False
        self._in_contact = False
        self.path_length += np.hypot(nx - self.x, ny - self.y)
        self.x, self.y = nx, ny
        return True
