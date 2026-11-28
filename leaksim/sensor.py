"""Metal-oxide (MOX) gas sensor model.

    steady-state response   y_eq = a * C**beta          (power law)
    dynamics                dy/dt = (y_eq - y) / tau    tau = tau_rise if y_eq > y else tau_decay
    output                  y + Gaussian noise; detection when output > a * C_thr**beta

The first-order filter is integrated exactly over each time step, so any dt
is stable. Real MOX sensors recover (tau_decay) more slowly than they respond
(tau_rise), which is what smears brief filament contacts in time.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class MOXSensorParams:
    a: float = 1.0
    beta: float = 0.6
    tau_rise: float = 1.0
    tau_decay: float = 3.0
    noise_std: float = 0.02
    threshold_ppm: float = 0.4

    @property
    def threshold(self) -> float:
        """Detection threshold in sensor-response units."""
        return self.a * self.threshold_ppm ** self.beta

    @classmethod
    def from_config(cls, cfg: dict) -> "MOXSensorParams":
        return cls(**{k: cfg[k] for k in cls.__dataclass_fields__ if k in cfg})


class MOXSensor:
    def __init__(self, params: MOXSensorParams, rng):
        self.p = params
        self.rng = rng
        self.y = 0.0

    def reset(self):
        self.y = 0.0

    def step(self, concentration: float, dt: float) -> float:
        p = self.p
        y_eq = p.a * max(concentration, 0.0) ** p.beta
        tau = p.tau_rise if y_eq > self.y else p.tau_decay
        self.y += (y_eq - self.y) * (1.0 - np.exp(-dt / max(tau, 1e-6)))
        return self.y + p.noise_std * self.rng.standard_normal()

    def to_ppm(self, reading: float) -> float:
        """Invert the static power law (ignores lag)."""
        return (max(reading, 0.0) / self.p.a) ** (1.0 / self.p.beta)
