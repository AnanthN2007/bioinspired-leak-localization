// leaksim (browser port). Mirrors the Python package in leaksim/: same models, same
// parameters, simplified where noted. Exposes window.LeakSim.
(function () {
  "use strict";

  // ------------------------------------------------------------------ utilities
  function mulberry32(a) {
    return function () {
      a |= 0; a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  class RNG {
    constructor(seed) { this.r = mulberry32(seed >>> 0); this.spare = null; }
    random() { return this.r(); }
    uniform(a, b) { return a + (b - a) * this.r(); }
    normal() {
      if (this.spare !== null) { const s = this.spare; this.spare = null; return s; }
      let u = 0, v = 0;
      while (u === 0) u = this.r();
      v = this.r();
      const m = Math.sqrt(-2 * Math.log(u));
      this.spare = m * Math.sin(2 * Math.PI * v);
      return m * Math.cos(2 * Math.PI * v);
    }
    poisson(lam) {
      const L = Math.exp(-lam); let k = 0, p = 1;
      do { k++; p *= this.r(); } while (p > L);
      return k - 1;
    }
    exponential(mean) { return -mean * Math.log(1 - this.r()); }
    sign() { return this.r() < 0.5 ? -1 : 1; }
  }
  const wrap = (a) => { a = (a + Math.PI) % (2 * Math.PI); if (a < 0) a += 2 * Math.PI; return a - Math.PI; };
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const DEG = Math.PI / 180;

  // ------------------------------------------------------------------ factory map
  const DEFAULT_MAP = {
    width: 30, height: 20, resolution: 0.25,
    obstacles: [
      { type: "circle", x: 8, y: 6, r: 1.6 }, { type: "circle", x: 8, y: 14, r: 1.6 },
      { type: "circle", x: 21, y: 15.5, r: 1.3 },
      { type: "rect", x0: 14, y0: 4, x1: 17, y1: 8 }, { type: "rect", x0: 23, y0: 5, x1: 26, y1: 7 },
      { type: "rect", x0: 12, y0: 11.5, x1: 19, y1: 12.1 }, { type: "rect", x0: 3, y0: 9.7, x1: 5.5, y1: 10.3 },
      { type: "rect", x0: 27.5, y0: 9, x1: 28, y1: 17 },
    ],
  };

  class FactoryMap {
    constructor(cfg) {
      Object.assign(this, { width: cfg.width, height: cfg.height, res: cfg.resolution, obstacles: cfg.obstacles });
      this.nx = Math.round(this.width / this.res);
      this.ny = Math.round(this.height / this.res);
      const n = this.nx * this.ny;
      this.occ = new Uint8Array(n);
      for (let i = 0; i < this.ny; i++) for (let j = 0; j < this.nx; j++) {
        const x = (j + 0.5) * this.res, y = (i + 0.5) * this.res;
        for (const o of this.obstacles) {
          const inside = o.type === "circle" ? (x - o.x) ** 2 + (y - o.y) ** 2 <= o.r * o.r
            : x >= o.x0 && x <= o.x1 && y >= o.y0 && y <= o.y1;
          if (inside) { this.occ[i * this.nx + j] = 1; break; }
        }
      }
      // Clearance: brute-force distance to the nearest obstacle cell (BFS-free; small grid).
      this.clear = new Float32Array(n);
      const obsCells = [];
      for (let k = 0; k < n; k++) if (this.occ[k]) obsCells.push([(k % this.nx + 0.5) * this.res, (Math.floor(k / this.nx) + 0.5) * this.res]);
      for (let i = 0; i < this.ny; i++) for (let j = 0; j < this.nx; j++) {
        const k = i * this.nx + j;
        const x = (j + 0.5) * this.res, y = (i + 0.5) * this.res;
        let d = Math.min(x, this.width - x, y, this.height - y) + 0.5 * this.res;
        if (this.occ[k]) d = 0;
        else for (const [ox, oy] of obsCells) { const dd = Math.hypot(x - ox, y - oy); if (dd < d) d = dd; }
        this.clear[k] = d;
      }
    }
    inside(x, y) { return x >= 0 && x < this.width && y >= 0 && y < this.height; }
    idx(x, y) {
      const j = clamp(Math.floor(x / this.res), 0, this.nx - 1), i = clamp(Math.floor(y / this.res), 0, this.ny - 1);
      return i * this.nx + j;
    }
    isObstacle(x, y) { return this.inside(x, y) && this.occ[this.idx(x, y)] === 1; }
    clearance(x, y) { return this.inside(x, y) ? this.clear[this.idx(x, y)] : -1; }
    randomFree(rng, c) {
      for (let t = 0; t < 10000; t++) {
        const x = rng.uniform(0, this.width), y = rng.uniform(0, this.height);
        if (this.clearance(x, y) >= c) return [x, y];
      }
      return [1, 1];
    }
  }

  // ------------------------------------------------------------------ wind (potential flow)
  function solveUnitFlows(fm) {
    const { nx, ny, res: h, occ } = fm;
    function solve(ghost) {
      const phi = new Float64Array(nx * ny);
      for (let i = 0; i < ny; i++) for (let j = 0; j < nx; j++) phi[i * nx + j] = ghost(i, j);
      const w = 1.9;
      for (let it = 0; it < 3000; it++) {
        let maxd = 0;
        for (let i = 0; i < ny; i++) for (let j = 0; j < nx; j++) {
          const k = i * nx + j;
          if (occ[k]) continue;
          let s = 0, c = 0;
          const nb = [[i, j + 1], [i, j - 1], [i + 1, j], [i - 1, j]];
          for (const [a, b] of nb) {
            if (a < 0 || a >= ny || b < 0 || b >= nx) { s += ghost(a, b); c++; }
            else if (!occ[a * nx + b]) { s += phi[a * nx + b]; c++; }
          }
          if (c === 0) continue;
          const nv = phi[k] + w * (s / c - phi[k]);
          maxd = Math.max(maxd, Math.abs(nv - phi[k]));
          phi[k] = nv;
        }
        if (maxd < 1e-6) break;
      }
      const P = (i, j) => (i < 0 || i >= ny || j < 0 || j >= nx) ? ghost(i, j) : phi[i * nx + j];
      const O = (i, j) => (i < 0 || i >= ny || j < 0 || j >= nx) ? 0 : occ[i * nx + j];
      const u = new Float32Array(nx * ny), v = new Float32Array(nx * ny);
      for (let i = 0; i < ny; i++) for (let j = 0; j < nx; j++) {
        const k = i * nx + j;
        if (occ[k]) continue;
        const fr = O(i, j + 1) ? 0 : (P(i, j + 1) - P(i, j)) / h;
        const fl = O(i, j - 1) ? 0 : (P(i, j) - P(i, j - 1)) / h;
        const fu = O(i + 1, j) ? 0 : (P(i + 1, j) - P(i, j)) / h;
        const fd = O(i - 1, j) ? 0 : (P(i, j) - P(i - 1, j)) / h;
        u[k] = 0.5 * (fr + fl); v[k] = 0.5 * (fu + fd);
      }
      return [u, v];
    }
    const [uxx, uyx] = solve((i, j) => (j + 0.5) * h);
    const [uxy, uyy] = solve((i, j) => (i + 0.5) * h);
    return { uxx, uyx, uxy, uyy };
  }

  class Wind {
    constructor(fm, flows, p, rng) {
      Object.assign(this, { fm, flows, rng });
      this.speed0 = p.speed; this.dir0 = p.direction; this.speed = p.speed; this.direction = p.direction;
      this.driftStd = p.driftStd; this.driftTime = p.driftTime; this.speedStd = p.speedStd;
      const n = fm.nx * fm.ny;
      this.u = new Float32Array(n); this.v = new Float32Array(n); this.k = new Float32Array(n);
      for (let c = 0; c < n; c++) this.k[c] = p.turbulence * (1 + p.wake * Math.exp(-fm.clear[c] / 1.5));
      this.update();
    }
    update() {
      const ux = this.speed * Math.cos(this.direction), uy = this.speed * Math.sin(this.direction);
      const f = this.flows;
      for (let c = 0; c < this.u.length; c++) {
        this.u[c] = ux * f.uxx[c] + uy * f.uxy[c];
        this.v[c] = ux * f.uyx[c] + uy * f.uyy[c];
      }
    }
    step(dt) {
      const a = dt / this.driftTime;
      this.direction += -a * (this.direction - this.dir0) + this.driftStd * Math.sqrt(2 * a) * this.rng.normal();
      this.speed += -a * (this.speed - this.speed0) + this.speedStd * this.speed0 * Math.sqrt(2 * a) * this.rng.normal();
      this.speed = Math.max(this.speed, 0.05);
      this.update();
    }
    at(x, y) {
      const fm = this.fm, h = fm.res;
      const gx = clamp(x / h - 0.5, 0, fm.nx - 1.001), gy = clamp(y / h - 0.5, 0, fm.ny - 1.001);
      const j0 = Math.floor(gx), i0 = Math.floor(gy), fx = gx - j0, fy = gy - i0;
      const k00 = i0 * fm.nx + j0, k01 = k00 + 1, k10 = k00 + fm.nx, k11 = k10 + 1;
      const w00 = (1 - fx) * (1 - fy), w01 = fx * (1 - fy), w10 = (1 - fx) * fy, w11 = fx * fy;
      return [this.u[k00] * w00 + this.u[k01] * w01 + this.u[k10] * w10 + this.u[k11] * w11,
              this.v[k00] * w00 + this.v[k01] * w01 + this.v[k10] * w10 + this.v[k11] * w11];
    }
    diffusivity(x, y) { return this.k[this.fm.idx(x, y)]; }
  }

  // ------------------------------------------------------------------ filament plume
  class Plume {
    constructor(source, wind, fm, rng, p) {
      Object.assign(this, { source, wind, fm, rng });
      this.rate = p.releaseRate; this.Q = p.strength; this.r0 = p.r0; this.growth = p.growth;
      this.meander = p.meander; this.maxAge = p.maxAge; this.eddyTime = 2.0;
      this.f = []; // {x, y, r2, age, vx, vy}
    }
    step(dt) {
      const n = this.rng.poisson(this.rate * dt);
      for (let i = 0; i < n; i++) this.f.push({
        x: this.source[0] + 0.05 * this.rng.normal(), y: this.source[1] + 0.05 * this.rng.normal(),
        r2: this.r0 * this.r0, age: this.rng.uniform(0, dt),
        vx: this.meander * this.rng.normal(), vy: this.meander * this.rng.normal(),
      });
      const a = dt / this.eddyTime, s = this.meander * Math.sqrt(2 * a);
      const out = [];
      for (const f of this.f) {
        const [u, v] = this.wind.at(f.x, f.y);
        const sig = Math.sqrt(2 * this.wind.diffusivity(f.x, f.y) * dt);
        f.vx += -a * f.vx + s * this.rng.normal();
        f.vy += -a * f.vy + s * this.rng.normal();
        const nx = f.x + (u + f.vx) * dt + sig * this.rng.normal();
        const ny = f.y + (v + f.vy) * dt + sig * this.rng.normal();
        if (!this.fm.isObstacle(nx, ny)) { f.x = nx; f.y = ny; }
        f.r2 += this.growth * dt; f.age += dt;
        if (this.fm.inside(f.x, f.y) && f.age < this.maxAge) out.push(f);
      }
      this.f = out;
    }
    conc(x, y) {
      let c = 0;
      for (const f of this.f) {
        const d2 = (x - f.x) ** 2 + (y - f.y) ** 2;
        if (d2 < 25 * f.r2) c += this.Q / (2 * Math.PI * f.r2) * Math.exp(-d2 / (2 * f.r2));
      }
      return c;
    }
  }

  // ------------------------------------------------------------------ MOX sensor
  class MOXSensor {
    constructor(p, rng) { Object.assign(this, p); this.rng = rng; this.y = 0; }
    get threshold() { return this.a * Math.pow(this.thresholdPpm, this.beta); }
    step(C, dt) {
      const yeq = this.a * Math.pow(Math.max(C, 0), this.beta);
      const tau = yeq > this.y ? this.tauRise : this.tauDecay;
      this.y += (yeq - this.y) * (1 - Math.exp(-dt / Math.max(tau, 1e-6)));
      return this.y + this.noise * this.rng.normal();
    }
  }

  // ------------------------------------------------------------------ robot
  class Robot {
    constructor(fm, start, heading, p) {
      Object.assign(this, { fm, x: start[0], y: start[1], heading });
      this.maxSpeed = p.speed; this.maxTurn = p.maxTurn; this.radius = p.radius;
      this.pathLength = 0; this.collisions = 0; this.contact = false;
    }
    step(v, w, dt) {
      v = clamp(v, 0, this.maxSpeed); w = clamp(w, -this.maxTurn, this.maxTurn);
      this.heading = wrap(this.heading + w * dt);
      const nx = this.x + v * Math.cos(this.heading) * dt, ny = this.y + v * Math.sin(this.heading) * dt;
      if (this.fm.clearance(nx, ny) < this.radius) {
        if (!this.contact && v > 0) this.collisions++;
        this.contact = true; return;
      }
      this.contact = false;
      this.pathLength += Math.hypot(nx - this.x, ny - this.y);
      this.x = nx; this.y = ny;
    }
  }

  // ================================================================== CONTROL (hardware-agnostic)
  class MapInfo {
    constructor(fm, margin) {
      this.nx = fm.nx; this.ny = fm.ny; this.res = fm.res; this.width = fm.width; this.height = fm.height;
      this.occ = fm.occ;
      const r = Math.ceil(margin / this.res);
      this.inflated = new Uint8Array(this.nx * this.ny);
      for (let i = 0; i < this.ny; i++) for (let j = 0; j < this.nx; j++) {
        let b = 0;
        for (let di = -r; di <= r && !b; di++) for (let dj = -r; dj <= r; dj++) {
          if (di * di + dj * dj > r * r) continue;
          const a = i + di, c = j + dj;
          if (a < 0 || a >= this.ny || c < 0 || c >= this.nx || this.occ[a * this.nx + c]) { b = 1; break; }
        }
        this.inflated[i * this.nx + j] = b;
      }
    }
    cell(x, y) { return [clamp(Math.floor(y / this.res), 0, this.ny - 1), clamp(Math.floor(x / this.res), 0, this.nx - 1)]; }
    blocked(x, y, grid) {
      grid = grid || this.inflated;
      if (x < 0 || y < 0 || x >= this.width || y >= this.height) return true;
      const [i, j] = this.cell(x, y); return grid[i * this.nx + j] === 1;
    }
    rayFree(x, y, h, len) {
      const st = this.res * 0.5;
      for (let s = st; s <= len + 1e-9; s += st) if (this.blocked(x + s * Math.cos(h), y + s * Math.sin(h))) return false;
      return true;
    }
  }

  function astar(map, start, goal) {
    const { nx, ny, res } = map, g = map.inflated;
    const nearestFree = ([i, j]) => {
      if (!g[i * nx + j]) return [i, j];
      let best = null, bd = Infinity;
      for (let a = 0; a < ny; a++) for (let b = 0; b < nx; b++) if (!g[a * nx + b]) {
        const d = (a - i) ** 2 + (b - j) ** 2; if (d < bd) { bd = d; best = [a, b]; }
      }
      return best;
    };
    const s = nearestFree(map.cell(start[0], start[1])), t = nearestFree(map.cell(goal[0], goal[1]));
    if (!s || !t) return null;
    const S = s[0] * nx + s[1], T = t[0] * nx + t[1];
    const cost = new Float64Array(nx * ny).fill(Infinity), came = new Int32Array(nx * ny).fill(-1);
    cost[S] = 0;
    const heap = [[0, S]];
    const push = (it) => { heap.push(it); let c = heap.length - 1; while (c > 0) { const p = (c - 1) >> 1; if (heap[p][0] <= heap[c][0]) break; [heap[p], heap[c]] = [heap[c], heap[p]]; c = p; } };
    const pop = () => { const top = heap[0], last = heap.pop(); if (heap.length) { heap[0] = last; let c = 0; for (;;) { const l = 2 * c + 1, r = l + 1; let m = c; if (l < heap.length && heap[l][0] < heap[m][0]) m = l; if (r < heap.length && heap[r][0] < heap[m][0]) m = r; if (m === c) break; [heap[m], heap[c]] = [heap[c], heap[m]]; c = m; } } return top; };
    const moves = [[0, 1, 1], [0, -1, 1], [1, 0, 1], [-1, 0, 1], [1, 1, Math.SQRT2], [1, -1, Math.SQRT2], [-1, 1, Math.SQRT2], [-1, -1, Math.SQRT2]];
    while (heap.length) {
      const [, cur] = pop();
      if (cur === T) break;
      const ci = Math.floor(cur / nx), cj = cur % nx;
      for (const [di, dj, w] of moves) {
        const ni = ci + di, nj = cj + dj;
        if (ni < 0 || nj < 0 || ni >= ny || nj >= nx || g[ni * nx + nj]) continue;
        if (di && dj && (g[(ci + di) * nx + cj] || g[ci * nx + cj + dj])) continue;
        const k = ni * nx + nj, nc = cost[cur] + w;
        if (nc < cost[k]) { cost[k] = nc; came[k] = cur; push([nc + Math.hypot(ni - t[0], nj - t[1]), k]); }
      }
    }
    if (S !== T && came[T] < 0) return null;
    const cells = [];
    for (let c = T; c !== -1; c = came[c]) { cells.push(c); if (c === S) break; }
    cells.reverse();
    const pts = cells.map((c) => [(c % nx + 0.5) * res, (Math.floor(c / nx) + 0.5) * res]);
    // simplify with line-of-sight
    const free = (a, b) => { const d = Math.hypot(b[0] - a[0], b[1] - a[1]); const n = Math.max(2, Math.floor(d / (res * 0.5))); for (let q = 0; q <= n; q++) { const f = q / n; if (map.blocked(a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]))) return false; } return true; };
    const out = [pts[0]]; let k = 0;
    while (k < pts.length - 1) { let nxt = k + 1; for (let m = pts.length - 1; m > k; m--) if (free(pts[k], pts[m])) { nxt = m; break; } out.push(pts[nxt]); k = nxt; }
    return out;
  }
  const pathLength = (p) => { let L = 0; for (let i = 1; i < (p || []).length; i++) L += Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]); return L; };

  class SignalProcessor {
    constructor(sensor, mode, window = 0.6) { Object.assign(this, { s: sensor, mode, window }); this.buf = []; this.value = 0; }
    update(reading, dt) {
      const k = Math.max(2, Math.round(this.window / dt));
      this.buf.push(reading); if (this.buf.length > 2 * k) this.buf.shift();
      const mean = (a) => a.reduce((p, q) => p + q, 0) / a.length;
      const y1 = mean(this.buf.slice(-k));
      if (this.mode === "deconv" && this.buf.length === 2 * k) {
        const y0 = mean(this.buf.slice(0, k));
        const slope = (y1 - y0) / (k * dt);
        const tau = slope > 0 ? this.s.tauRise : this.s.tauDecay;
        this.value = Math.max(y1 + slope * 0.5 * k * dt + tau * slope, 0);
      } else this.value = this.mode === "deconv" ? y1 : reading;
      return this.value > this.s.threshold;
    }
  }

  class WindFilter {
    constructor(tau) { this.tau = tau; this.u = null; }
    update(o) { const z = [o.windU, o.windV]; if (!this.u) this.u = z; else { const a = 1 - Math.exp(-o.dt / this.tau); this.u = [this.u[0] + a * (z[0] - this.u[0]), this.u[1] + a * (z[1] - this.u[1])]; } }
    get downwind() { return Math.atan2(this.u[1], this.u[0]); }
  }

  class Strategy {
    constructor(map, sensor, limits, rng, opts) {
      Object.assign(this, { map, sensor, limits, rng, opts: opts || {} });
      this.signal = new SignalProcessor(sensor, this.opts.sensorAware ? "deconv" : "raw");
      this.best = -Infinity; this.bestPos = null; this.mode = "start";
    }
    reset(o) { this.bestPos = [o.x, o.y]; }
    step(o) {
      const hit = this.signal.update(o.reading, o.dt);
      if (o.reading > this.best) { this.best = o.reading; this.bestPos = [o.x, o.y]; }
      const [h, v] = this.decide(o, hit);
      return this.steer(o, h, v);
    }
    estimate() { return this.bestPos; }
    steer(o, desired, speed) {
      const look = 0.4 + 1.0 * speed;
      let chosen = null;
      for (const off of [0, 20, -20, 40, -40, 60, -60, 80, -80, 100, -100, 130, -130, 160, -160, 180]) {
        const h = desired + off * DEG;
        if (this.map.rayFree(o.x, o.y, h, look)) { chosen = h; break; }
      }
      this.avoiding = chosen !== null && chosen !== desired;
      if (chosen === null) return { v: 0, w: this.limits.maxTurn };
      const err = wrap(chosen - o.heading);
      return { v: Math.min(speed * Math.max(0, Math.cos(err)) ** 2, this.limits.maxSpeed), w: clamp(3 * err, -this.limits.maxTurn, this.limits.maxTurn) };
    }
  }

  class RandomWalk extends Strategy {
    reset(o) { super.reset(o); this.target = o.heading; this.tNext = 0; }
    decide(o) {
      if (o.t >= this.tNext || (this.avoiding && this.rng.random() < 0.05)) { this.target = this.rng.uniform(-Math.PI, Math.PI); this.tNext = o.t + this.rng.exponential(6); }
      this.mode = "random"; return [this.target, this.limits.maxSpeed];
    }
  }

  class GradientAscent extends Strategy {
    reset(o) { super.reset(o); this.target = o.heading; this.prev = null; this.tNext = 0; this.tHit = -Infinity; this.rwNext = 0; }
    decide(o, hit) {
      if (hit) this.tHit = o.t;
      if (o.t - this.tHit > 10) {
        this.mode = "random";
        if (o.t >= this.rwNext) { this.target = this.rng.uniform(-Math.PI, Math.PI); this.rwNext = o.t + this.rng.exponential(6); }
        this.prev = null; return [this.target, this.limits.maxSpeed];
      }
      this.mode = "climb";
      if (o.t >= this.tNext) {
        const val = this.signal.value;
        if (this.prev !== null && val <= this.prev + 0.01) this.target = wrap(o.heading + this.rng.uniform(60 * DEG, Math.PI) * this.rng.sign());
        this.prev = val; this.tNext = o.t + 1.0;
      }
      return [this.target, this.limits.maxSpeed];
    }
  }

  class MothSurgeCast extends Strategy {
    reset(o) {
      super.reset(o); this.wind = new WindFilter(2.0); this.tHit = -Infinity; this.castSide = 1; this.castLeg = 1.5;
      this.tSwitch = 0; this.searchSide = this.rng.sign(); this.searchNext = 0; this.searchAlong = 1;
      this.wall = new Uint8Array(this.map.nx * this.map.ny);
    }
    decide(o, hit) {
      this.wind.update(o);
      const dw = this.wind.downwind, up = wrap(dw + Math.PI), v = this.limits.maxSpeed;
      if (hit) { if (o.t - this.tHit > 2.0) this.castLeg = 1.5; this.tHit = o.t; }
      const since = o.t - this.tHit;
      if (since <= 2.0) { this.mode = "surge"; return [up, v]; }
      if (since <= 25.0) {
        this.mode = "cast";
        if (o.t >= this.tSwitch) { this.castSide *= -1; this.tSwitch = o.t + this.castLeg; this.castLeg *= 1.4; }
        return [wrap(up + this.castSide * 75 * DEG), v];
      }
      return this.search(o, v);
    }
    search(o, v) {
      this.mode = "search";
      const dw = this.wind.downwind;
      let cross = dw + this.searchSide * Math.PI / 2;
      if (o.t >= this.searchNext || !this.map.rayFree(o.x, o.y, cross, 1.2)) {
        this.searchSide *= -1; this.searchNext = o.t + this.rng.uniform(20, 40); cross = dw + this.searchSide * Math.PI / 2;
      }
      let along = this.searchAlong > 0 ? dw : dw + Math.PI;
      if (this.map.blocked(o.x + 2.5 * Math.cos(along), o.y + 2.5 * Math.sin(along), this.wall)) { this.searchAlong *= -1; along += Math.PI; }
      return [Math.atan2(Math.sin(cross) + 0.5 * Math.sin(along), Math.cos(cross) + 0.5 * Math.cos(along)), v];
    }
  }


  // Rat stereo sniffing: two gas sensors (left/right "nostrils") + anemometer ("whiskers").
  // Track: head upwind, turned toward the stronger nostril by an angle proportional to the
  // left/right contrast. Lost: head scan, first toward the side that smelled stronger.
  // Lost for long: the moth's crosswind lawnmower search.
  class RatStereoSniff extends MothSurgeCast {
    reset(o) {
      super.reset(o);
      const mode = this.opts.sensorAware ? "deconv" : "raw";
      this.sigL = new SignalProcessor(this.sensor, mode, 0.4); this.sigR = new SignalProcessor(this.sensor, mode, 0.4);
      this.contrast = 0; this.lastSide = this.rng.sign(); this.vals = [0, 0];
    }
    step(o) {
      const rl = o.readingLeft ?? o.reading, rr = o.readingRight ?? o.reading;
      const hl = this.sigL.update(rl, o.dt), hr = this.sigR.update(rr, o.dt);
      this.signal.update(0.5 * (rl + rr), o.dt);
      const k = Math.max(2, Math.round(0.4 / o.dt)), mean = (a) => a.reduce((p, q) => p + q, 0) / a.length;
      const vl = mean(this.sigL.buf.slice(-k)), vr = mean(this.sigR.buf.slice(-k));
      this.vals = [vl, vr];
      const m = Math.max(rl, rr);
      if (m > this.best) { this.best = m; this.bestPos = [o.x, o.y]; }
      const c = (vl - vr) / (vl + vr + 0.5 * this.sensor.threshold);
      this.contrast += (1 - Math.exp(-o.dt / 0.6)) * (c - this.contrast);
      const [h, v] = this.decide(o, hl || hr);
      return this.steer(o, h, v);
    }
    decide(o, hit) {
      this.wind.update(o);
      const up = wrap(this.wind.downwind + Math.PI), v = this.limits.maxSpeed;
      if (hit) {
        if (o.t - this.tHit > 2.5) this.castLeg = 1.0;
        this.tHit = o.t;
        if (Math.abs(this.contrast) > 0.08) this.lastSide = this.contrast > 0 ? 1 : -1;
      }
      const since = o.t - this.tHit;
      if (since <= 2.5) {
        this.mode = "stereo track";
        return [wrap(up + clamp(1.5 * this.contrast, -1, 1) * 70 * DEG), v];
      }
      if (since <= 25) {
        if (this.mode !== "head scan") { this.castSide = this.lastSide; this.tSwitch = o.t + this.castLeg; this.castLeg *= 1.3; }
        this.mode = "head scan";
        if (o.t >= this.tSwitch) { this.castSide *= -1; this.tSwitch = o.t + this.castLeg; this.castLeg *= 1.3; }
        return [wrap(up + this.castSide * 70 * DEG), v];
      }
      return this.search(o, v);
    }
  }

  class Infotaxis extends Strategy {
    constructor(...a) {
      super(...a);
      this.bres = 0.5; this.bnx = Math.round(this.map.width / this.bres); this.bny = Math.round(this.map.height / this.bres);
      const n = this.bnx * this.bny;
      this.bx = new Float64Array(n); this.by = new Float64Array(n); this.prior = new Float64Array(n);
      let s = 0;
      for (let i = 0; i < this.bny; i++) for (let j = 0; j < this.bnx; j++) {
        const k = i * this.bnx + j, x = (j + 0.5) * this.bres, y = (i + 0.5) * this.bres;
        this.bx[k] = x; this.by[k] = y;
        const [ci, cj] = this.map.cell(x, y);
        this.prior[k] = this.map.occ[ci * this.map.nx + cj] ? 0 : 1; s += this.prior[k];
      }
      for (let k = 0; k < n; k++) this.prior[k] /= s;
      this.L = { p0: 0.6, sigma0: 0.6, spread: 0.3, length: 25, pfa: 0.01, pmax: 0.95 };
      this.successRadius = this.opts.successRadius || 1.0;
    }
    reset(o) {
      super.reset(o); this.b = Float64Array.from(this.prior); this.wind = new WindFilter(10.0); this.wind.update(o);
      this.waypoint = null; this.tDecide = -Infinity; this.path = null; this.goal = null; this.tPlan = -Infinity; this.hist = [];
      this.tConverged = null;
    }
    lik(rx, ry, out) {
      const dw = this.wind.downwind, cw = Math.cos(dw), sw = Math.sin(dw), L = this.L;
      for (let k = 0; k < this.b.length; k++) {
        const dx = rx - this.bx[k], dy = ry - this.by[k];
        const d = dx * cw + dy * sw, c = -dx * sw + dy * cw, dp = Math.max(d, 0), dn = Math.min(d, 0);
        const sig = L.sigma0 + L.spread * dp;
        out[k] = clamp(L.p0 * Math.exp(-c * c / (2 * sig * sig) - dp / L.length - dn * dn / (2 * L.sigma0 * L.sigma0)), L.pfa, L.pmax);
      }
      return out;
    }
    entropy(b, norm) { let s = 0; for (let k = 0; k < b.length; k++) { const p = b[k] / norm; if (p > 0) s -= p * Math.log(p); } return s; }
    decide(o, hit) {
      this.wind.update(o);
      this.hist.push([o.t, o.x, o.y]); if (this.hist.length > 200) this.hist.shift();
      let ox = o.x, oy = o.y;
      if (this.opts.sensorAware) for (let q = this.hist.length - 1; q >= 0; q--) if (o.t - this.hist[q][0] >= 0.5 * this.signal.window) { ox = this.hist[q][1]; oy = this.hist[q][2]; break; }
      const n = this.b.length, p = this.lik(ox, oy, this.tmp || (this.tmp = new Float64Array(n)));
      const alpha = o.dt / 1.0, R2 = this.successRadius ** 2;
      let s = 0;
      for (let k = 0; k < n; k++) {
        this.b[k] *= Math.pow(hit ? p[k] : 1 - p[k], alpha);
        if ((this.bx[k] - o.x) ** 2 + (this.by[k] - o.y) ** 2 < R2) this.b[k] = 0;
        s += this.b[k];
      }
      if (s > 0) for (let k = 0; k < n; k++) this.b[k] /= s; else this.b = Float64Array.from(this.prior);
      // concentrated belief -> plan with A*
      let km = 0; for (let k = 1; k < n; k++) if (this.b[k] > this.b[km]) km = k;
      const mx = this.bx[km], my = this.by[km];
      let conf = 0; for (let k = 0; k < n; k++) if ((this.bx[k] - mx) ** 2 + (this.by[k] - my) ** 2 < 2.25) conf += this.b[k];
      this.confidence = conf;
      if (conf >= 0.5) {
        if (this.tConverged === null) this.tConverged = o.t;
        if (!this.goal || Math.hypot(this.goal[0] - mx, this.goal[1] - my) > 1.5 || o.t - this.tPlan > 10) {
          const path = astar(this.map, [o.x, o.y], [mx, my]);
          this.path = path ? path.slice(1) : null; this.goal = [mx, my]; this.tPlan = o.t;
        }
        if (this.path) {
          while (this.path.length && Math.hypot(this.path[0][0] - o.x, this.path[0][1] - o.y) < 0.35) this.path.shift();
          if (this.path.length) { this.mode = "approach (A*)"; return [Math.atan2(this.path[0][1] - o.y, this.path[0][0] - o.x), this.limits.maxSpeed]; }
        }
      }
      this.goal = null; this.path = null;
      this.mode = "infotaxis";
      const v = this.limits.maxSpeed, Ls = 1.0;
      if (!this.waypoint || Math.hypot(this.waypoint[0] - o.x, this.waypoint[1] - o.y) < 0.3 || o.t - this.tDecide > 2.5 * Ls / Math.max(v, 0.05)) {
        this.waypoint = this.chooseMove(o, Ls); this.tDecide = o.t;
      }
      if (!this.waypoint) return [this.rng.uniform(-Math.PI, Math.PI), v];
      return [Math.atan2(this.waypoint[1] - o.y, this.waypoint[0] - o.x), v];
    }
    chooseMove(o, Ls) {
      const n = this.b.length, p = this.tmp2 || (this.tmp2 = new Float64Array(n)), bh = new Float64Array(n), bm = new Float64Array(n);
      let best = null, bestVal = Infinity;
      for (let q = 0; q < 8; q++) {
        const h = -Math.PI + q * Math.PI / 4;
        if (!this.map.rayFree(o.x, o.y, h, Ls + 0.3)) continue;
        const rx = o.x + Ls * Math.cos(h), ry = o.y + Ls * Math.sin(h);
        this.lik(rx, ry, p);
        let pf = 0, ph = 0, pm = 0;
        for (let k = 0; k < n; k++) {
          let b = this.b[k];
          if ((this.bx[k] - rx) ** 2 + (this.by[k] - ry) ** 2 < this.successRadius ** 2) { pf += b; b = 0; }
          bh[k] = b * p[k]; bm[k] = b * (1 - p[k]); ph += bh[k]; pm += bm[k];
        }
        const sh = ph > 0 ? this.entropy(bh, ph) : 0, sm = pm > 0 ? this.entropy(bm, pm) : 0;
        const val = (1 - pf) * (ph / (ph + pm) * sh + pm / (ph + pm) * sm);
        if (val < bestVal - 1e-9 || (Math.abs(val - bestVal) < 1e-9 && this.rng.random() < 0.5)) { bestVal = val; best = [rx, ry]; }
      }
      return best;
    }
    estimate() { let km = 0; for (let k = 1; k < this.b.length; k++) if (this.b[k] > this.b[km]) km = k; return [this.bx[km], this.by[km]]; }
  }

  const STRATEGIES = { random: RandomWalk, gradient: GradientAscent, moth: MothSurgeCast, rat: RatStereoSniff, infotaxis: Infotaxis };

  // ================================================================== simulation
  let worldCache = null;
  function world() {
    if (!worldCache) { const fm = new FactoryMap(DEFAULT_MAP); worldCache = { fm, flows: solveUnitFlows(fm) }; }
    return worldCache;
  }

  const DEFAULTS = {
    strategy: "infotaxis", sensorAware: false, seed: 1,
    windSpeed: 0.8, windDir: 0, driftStdDeg: 15, turbulence: 0.02,
    tauRise: 1.0, decayRatio: 3.0, beta: 0.6, noise: 0.02, thresholdPpm: 0.4,
    robotSpeed: 0.5, maxTurn: 1.5, radius: 0.25, stereoBaseline: 0.6, stereoForward: 0.2,
    dt: 0.2, maxTime: 300, successRadius: 1.0, source: null, start: null,
  };

  class Simulation {
    constructor(opts) {
      const o = this.o = Object.assign({}, DEFAULTS, opts);
      const { fm, flows } = world();
      this.fm = fm;
      this.rng = new RNG(o.seed * 7919 + 17);
      const scen = new RNG(o.seed);
      this.source = o.source || fm.randomFree(scen, 0.6);
      let start = o.start;
      if (!start) for (let t = 0; t < 1000; t++) { start = fm.randomFree(scen, o.radius + 0.3); if (Math.hypot(start[0] - this.source[0], start[1] - this.source[1]) >= 8) break; }
      this.start = start;
      this.wind = new Wind(fm, flows, { speed: o.windSpeed, direction: o.windDir * DEG, driftStd: o.driftStdDeg * DEG, driftTime: 30, speedStd: 0.1, turbulence: o.turbulence, wake: 2.0 }, this.rng);
      this.plume = new Plume(this.source, this.wind, fm, this.rng, { releaseRate: 2.5, strength: 1.5, r0: 0.1, growth: 0.006, meander: 0.2, maxAge: 90 });
      for (let t = 0; t < 60; t += 0.5) { this.wind.step(0.5); this.plume.step(0.5); }
      this.sensor = new MOXSensor({ a: 1, beta: o.beta, tauRise: o.tauRise, tauDecay: o.tauRise * o.decayRatio, noise: o.noise, thresholdPpm: o.thresholdPpm }, this.rng);
      // Stereo pair (left/right "nostrils"): own noise stream so single-sensor runs are unchanged.
      const srng = new RNG(o.seed * 104729 + 3);
      const sp = { a: 1, beta: o.beta, tauRise: o.tauRise, tauDecay: o.tauRise * o.decayRatio, noise: o.noise, thresholdPpm: o.thresholdPpm };
      this.sensorL = new MOXSensor(sp, srng); this.sensorR = new MOXSensor(sp, srng);
      this.readingL = 0; this.readingR = 0; this.concL = 0; this.concR = 0;
      this.robot = new Robot(fm, start, scen.uniform(-Math.PI, Math.PI), { speed: o.robotSpeed, maxTurn: o.maxTurn, radius: o.radius });
      const map = new MapInfo(fm, o.radius + 0.15);
      const limits = { maxSpeed: o.robotSpeed, maxTurn: o.maxTurn, radius: o.radius };
      const sinfo = { threshold: this.sensor.threshold, tauRise: o.tauRise, tauDecay: o.tauRise * o.decayRatio };
      this.strategy = new STRATEGIES[o.strategy](map, sinfo, limits, new RNG(o.seed + 7919), { sensorAware: o.sensorAware, successRadius: o.successRadius });
      this.shortest = pathLength(astar(map, this.start, this.source));
      this.t = 0; this.done = false; this.success = false; this.trail = [[start[0], start[1]]];
      this.trace = []; this.firstDetection = null;
      this.conc = this.plume.conc(start[0], start[1]);
      this.reading = this.sensor.step(this.conc, o.dt);
      this.stepStereo();
      this.strategy.reset(this.observe());
    }
    nostrils() {
      const h = this.robot.heading, f = this.o.stereoForward, b = 0.5 * this.o.stereoBaseline;
      const cx = this.robot.x + f * Math.cos(h), cy = this.robot.y + f * Math.sin(h), lx = -Math.sin(h), ly = Math.cos(h);
      return [[cx + b * lx, cy + b * ly], [cx - b * lx, cy - b * ly]];
    }
    stepStereo() {
      const [L, R] = this.nostrils();
      this.concL = this.plume.conc(L[0], L[1]); this.concR = this.plume.conc(R[0], R[1]);
      this.readingL = this.sensorL.step(this.concL, this.o.dt); this.readingR = this.sensorR.step(this.concR, this.o.dt);
    }
    observe() {
      const [u, v] = this.wind.at(this.robot.x, this.robot.y);
      return { t: this.t, x: this.robot.x, y: this.robot.y, heading: this.robot.heading, reading: this.reading, windU: u + 0.05 * this.rng.normal(), windV: v + 0.05 * this.rng.normal(), dt: this.o.dt, readingLeft: this.readingL, readingRight: this.readingR };
    }
    step() {
      if (this.done) return;
      const dt = this.o.dt;
      this.wind.step(dt); this.plume.step(dt);
      this.conc = this.plume.conc(this.robot.x, this.robot.y);
      this.reading = this.sensor.step(this.conc, dt);
      this.stepStereo();
      const cmd = this.strategy.step(this.observe());
      this.robot.step(cmd.v, cmd.w, dt);
      this.t += dt;
      if (this.firstDetection === null && this.reading > this.sensor.threshold) this.firstDetection = this.t;
      this.trail.push([this.robot.x, this.robot.y]);
      this.trace.push({ t: this.t, reading: this.reading, conc: this.conc, proc: this.strategy.signal.value, left: this.readingL, right: this.readingR });
      if (this.trace.length > 2000) this.trace.shift();
      if (Math.hypot(this.robot.x - this.source[0], this.robot.y - this.source[1]) <= this.o.successRadius) { this.done = true; this.success = true; }
      else if (this.t >= this.o.maxTime) this.done = true;
    }
    metrics() {
      const est = this.strategy.estimate();
      return {
        time: this.t, success: this.success, pathLength: this.robot.pathLength, shortest: this.shortest,
        efficiency: this.success ? this.shortest / Math.max(this.robot.pathLength, 1e-6) : null,
        estimateError: est ? Math.hypot(est[0] - this.source[0], est[1] - this.source[1]) : null,
        collisions: this.robot.collisions, firstDetection: this.firstDetection,
      };
    }
  }

  window.LeakSim = { Simulation, DEFAULTS, world, RNG };
})();
