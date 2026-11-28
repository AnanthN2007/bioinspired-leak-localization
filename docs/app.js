// UI for the Leak Localization Lab. Depends on sim.js (window.LeakSim).
(function () {
  "use strict";
  const { Simulation, DEFAULTS } = window.LeakSim;
  const $ = (id) => document.getElementById(id);
  const world = $("world"), wctx = world.getContext("2d");
  const trace = $("trace"), tctx = trace.getContext("2d");
  const M = 40; // px per metre on the 1200x800 canvas

  // Opening demo: leak beside the left tank, robot starts in the far corner.
  const state = { ...DEFAULTS, simSpeed: 6, source: [5.2, 12.4], start: [24.5, 2.5] };
  let sim = null, playing = true, lastFrame = 0, acc = 0;

  // ---------------------------------------------------------------- controls
  const sliders = {
    tauRise: { get: (v) => Math.pow(10, v), set: (x) => Math.log10(x), fmt: (x) => x.toFixed(x < 1 ? 2 : 1) + " s" },
    decayRatio: { fmt: (x) => "× " + x.toFixed(1) },
    noise: { fmt: (x) => x.toFixed(2) },
    robotSpeed: { fmt: (x) => x.toFixed(2) + " m/s" },
    windSpeed: { fmt: (x) => x.toFixed(2) + " m/s" },
    windDir: { fmt: (x) => x.toFixed(0) + "°" },
    driftStdDeg: { fmt: (x) => "± " + x.toFixed(0) + "°" },
    simSpeed: { fmt: (x) => x.toFixed(0) + "×" },
  };
  const restartKeys = new Set(["tauRise", "decayRatio", "noise", "robotSpeed", "windSpeed", "windDir", "driftStdDeg"]);
  for (const [k, s] of Object.entries(sliders)) {
    const el = $(k);
    el.value = s.set ? s.set(state[k]) : state[k];
    const show = () => { $(k + "Out").textContent = s.fmt(state[k]); updateHint(); };
    el.addEventListener("input", () => { state[k] = s.get ? s.get(+el.value) : +el.value; show(); });
    el.addEventListener("change", () => { if (restartKeys.has(k)) restart(); });
    show();
  }
  function updateHint() {
    const vt = state.robotSpeed * state.tauRise;
    $("vtau").textContent = `The robot travels ${vt.toFixed(2)} m during one sensor time constant (v·τ).`;
  }
  $("strategy").value = state.strategy;
  $("strategy").addEventListener("change", (e) => { state.strategy = e.target.value; restart(); });
  $("sensorAware").addEventListener("change", (e) => { state.sensorAware = e.target.checked; restart(); });
  $("seed").value = state.seed;
  $("seed").addEventListener("change", (e) => { state.seed = Math.max(1, Math.floor(+e.target.value || 1)); state.source = null; state.start = null; restart(); });
  $("play").addEventListener("click", () => { playing = !playing; $("play").textContent = playing ? "Pause" : "Play"; });
  $("reset").addEventListener("click", () => restart());
  $("newscen").addEventListener("click", () => { state.seed = Math.floor(Math.random() * 100000) + 1; $("seed").value = state.seed; state.source = null; state.start = null; restart(); });
  for (const id of ["showBelief", "showWind", "showSource"]) $(id).addEventListener("change", draw);

  world.addEventListener("click", (e) => {
    const r = world.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width * 30, y = (1 - (e.clientY - r.top) / r.height) * 20;
    if (sim.fm.clearance(x, y) < 0.4) return;
    if (document.querySelector('input[name="place"]:checked').value === "leak") state.source = [x, y];
    else state.start = [x, y];
    restart();
  });

  function restart() {
    const o = { ...state };
    sim = new Simulation(o);
    state.source = sim.source; state.start = sim.start;
    acc = 0;
    if (!playing) { playing = true; $("play").textContent = "Pause"; }
    draw();
  }

  // ---------------------------------------------------------------- drawing
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const X = (x) => x * M, Y = (y) => (20 - y) * M;

  function draw() {
    if (!sim) return;
    const c = wctx, col = { floor: css("--floor"), equip: css("--equip"), rule: css("--rule"), accent: css("--accent"), robot: css("--robot"), bad: css("--bad"), good: css("--good"), ink2: css("--ink-2") };
    c.fillStyle = col.floor; c.fillRect(0, 0, 1200, 800);
    // 1 m floor grid, 5 m major lines
    for (let i = 0; i <= 30; i++) { c.strokeStyle = col.rule; c.globalAlpha = i % 5 ? 0.35 : 0.9; c.beginPath(); c.moveTo(X(i), 0); c.lineTo(X(i), 800); c.stroke(); }
    for (let j = 0; j <= 20; j++) { c.globalAlpha = j % 5 ? 0.35 : 0.9; c.beginPath(); c.moveTo(0, Y(j)); c.lineTo(1200, Y(j)); c.stroke(); }
    c.globalAlpha = 1;
    // belief
    const st = sim.strategy;
    if ($("showBelief").checked && st.b) {
      let mx = 0; for (let k = 0; k < st.b.length; k++) if (st.b[k] > mx) mx = st.b[k];
      const s = st.bres * M;
      for (let k = 0; k < st.b.length; k++) {
        const a = st.b[k] / (mx || 1);
        if (a < 0.05) continue;
        c.fillStyle = `rgba(123,79,214,${(0.6 * a).toFixed(3)})`;
        c.fillRect(X(st.bx[k]) - s / 2, Y(st.by[k]) - s / 2, s, s);
      }
    }
    // filaments
    c.fillStyle = col.accent;
    for (const f of sim.plume.f) {
      const r = Math.sqrt(f.r2), peak = sim.plume.Q / (2 * Math.PI * f.r2);
      c.globalAlpha = Math.min(0.55, 0.08 + peak / 8);
      c.beginPath(); c.arc(X(f.x), Y(f.y), Math.max(2, 1.6 * r * M), 0, 2 * Math.PI); c.fill();
    }
    c.globalAlpha = 1;
    // wind arrows
    if ($("showWind").checked) {
      c.strokeStyle = col.ink2; c.globalAlpha = 0.55; c.lineWidth = 1.5;
      for (let x = 1; x < 30; x += 2) for (let y = 1; y < 20; y += 2) {
        if (sim.fm.isObstacle(x, y)) continue;
        const [u, v] = sim.wind.at(x, y), L = 18 * Math.min(Math.hypot(u, v), 2);
        const a = Math.atan2(v, u), x0 = X(x), y0 = Y(y), x1 = x0 + L * Math.cos(a), y1 = y0 - L * Math.sin(a);
        c.beginPath(); c.moveTo(x0, y0); c.lineTo(x1, y1);
        c.lineTo(x1 - 5 * Math.cos(a - 0.5), y1 + 5 * Math.sin(a - 0.5)); c.moveTo(x1, y1);
        c.lineTo(x1 - 5 * Math.cos(a + 0.5), y1 + 5 * Math.sin(a + 0.5)); c.stroke();
      }
      c.globalAlpha = 1; c.lineWidth = 1;
    }
    // equipment
    c.fillStyle = col.equip;
    for (const o of sim.fm.obstacles) {
      c.beginPath();
      if (o.type === "circle") c.arc(X(o.x), Y(o.y), o.r * M, 0, 2 * Math.PI);
      else c.rect(X(o.x0), Y(o.y1), (o.x1 - o.x0) * M, (o.y1 - o.y0) * M);
      c.fill();
    }
    // A* path
    if (st.path && st.path.length) {
      c.strokeStyle = col.good; c.setLineDash([8, 6]); c.lineWidth = 2;
      c.beginPath(); c.moveTo(X(sim.robot.x), Y(sim.robot.y)); for (const p of st.path) c.lineTo(X(p[0]), Y(p[1])); c.stroke();
      c.setLineDash([]); c.lineWidth = 1;
    }
    // trail
    c.strokeStyle = col.robot; c.lineWidth = 2.5; c.globalAlpha = 0.85; c.beginPath();
    sim.trail.forEach((p, i) => (i ? c.lineTo(X(p[0]), Y(p[1])) : c.moveTo(X(p[0]), Y(p[1])))); c.stroke();
    c.globalAlpha = 1; c.lineWidth = 1;
    // start
    c.strokeStyle = col.robot; c.lineWidth = 2; c.strokeRect(X(sim.start[0]) - 7, Y(sim.start[1]) - 7, 14, 14); c.lineWidth = 1;
    // true leak
    if ($("showSource").checked) {
      const sx = X(sim.source[0]), sy = Y(sim.source[1]);
      c.strokeStyle = col.bad; c.lineWidth = 2; c.globalAlpha = 0.5;
      c.beginPath(); c.arc(sx, sy, sim.o.successRadius * M, 0, 2 * Math.PI); c.stroke();
      c.globalAlpha = 1; c.fillStyle = col.bad;
      c.beginPath(); for (let i = 0; i < 10; i++) { const r = i % 2 ? 6 : 14, a = -Math.PI / 2 + i * Math.PI / 5; c.lineTo(sx + r * Math.cos(a), sy + r * Math.sin(a)); } c.closePath(); c.fill();
      c.lineWidth = 1;
    }
    // estimate
    const est = st.estimate();
    if (est) { const ex = X(est[0]), ey = Y(est[1]); c.strokeStyle = col.good; c.lineWidth = 4; c.beginPath(); c.moveTo(ex - 9, ey - 9); c.lineTo(ex + 9, ey + 9); c.moveTo(ex + 9, ey - 9); c.lineTo(ex - 9, ey + 9); c.stroke(); c.lineWidth = 1; }
    // robot
    const rx = X(sim.robot.x), ry = Y(sim.robot.y), h = sim.robot.heading;
    c.fillStyle = col.robot; c.beginPath(); c.arc(rx, ry, sim.robot.radius * M, 0, 2 * Math.PI); c.fill();
    c.strokeStyle = col.floor; c.lineWidth = 3; c.beginPath(); c.moveTo(rx, ry); c.lineTo(rx + 13 * Math.cos(h), ry - 13 * Math.sin(h)); c.stroke(); c.lineWidth = 1;
    // scale bar
    c.fillStyle = col.ink2; c.font = "500 18px 'IBM Plex Mono', monospace";
    c.fillRect(20, 780, 5 * M, 3); c.fillText("5 m", 20, 772);
    drawTrace(col);
    drawStats();
  }

  function drawTrace(col) {
    const c = tctx, W = 1200, H = 260, pad = 36;
    c.fillStyle = css("--panel"); c.fillRect(0, 0, W, H);
    const tr = sim.trace; if (!tr.length) return;
    const t1 = Math.max(60, sim.t), t0 = t1 - 60;
    const thr = sim.sensor.threshold, beta = sim.sensor.beta;
    let ymax = 2 * thr; for (const p of tr) if (p.t >= t0) ymax = Math.max(ymax, p.reading, Math.pow(p.conc, beta));
    ymax = Math.min(ymax * 1.1, 12);
    const px = (t) => pad + (t - t0) / 60 * (W - pad - 10), py = (y) => H - 26 - Math.min(y, ymax) / ymax * (H - 40);
    c.strokeStyle = col.rule; c.fillStyle = col.ink2; c.font = "16px 'IBM Plex Mono', monospace";
    for (let s = Math.ceil(t0 / 10) * 10; s <= t1; s += 10) { c.beginPath(); c.moveTo(px(s), 8); c.lineTo(px(s), H - 26); c.stroke(); c.fillText(s.toFixed(0) + " s", px(s) - 14, H - 6); }
    const line = (key, color, w, f) => { c.strokeStyle = color; c.lineWidth = w; c.beginPath(); let first = true; for (const p of tr) { if (p.t < t0) continue; const y = py(f ? f(p[key]) : p[key]); if (first) { c.moveTo(px(p.t), y); first = false; } else c.lineTo(px(p.t), y); } c.stroke(); c.lineWidth = 1; };
    line("conc", col.accent, 1.5, (v) => Math.pow(Math.max(v, 0), beta));
    if (sim.o.sensorAware) line("proc", col.good, 1.5);
    line("reading", col.robot, 2.5);
    c.strokeStyle = col.ink2; c.setLineDash([6, 6]); c.beginPath(); c.moveTo(pad, py(thr)); c.lineTo(W - 10, py(thr)); c.stroke(); c.setLineDash([]);
  }

  function drawStats() {
    const m = sim.metrics();
    const status = sim.done ? (sim.success ? '<span class="pill ok">Leak found</span>' : '<span class="pill fail">Time out</span>') : '<span class="pill run">Searching</span>';
    const cells = [
      ["Status", status], ["Time", `${m.time.toFixed(1)} s`], ["Mode", sim.strategy.mode],
      ["Distance", `${m.pathLength.toFixed(1)} m`],
      ["Path efficiency", m.efficiency != null ? m.efficiency.toFixed(2) : "–"],
      ["Estimate error", m.estimateError != null ? `${m.estimateError.toFixed(1)} m` : "–"],
      ["First detection", m.firstDetection != null ? `${m.firstDetection.toFixed(1)} s` : "–"],
      ["Collisions", m.collisions],
    ];
    $("stats").innerHTML = cells.map(([k, v]) => `<div class="stat"><span>${k}</span><b>${v}</b></div>`).join("");
  }

  function loop(ts) {
    const dt = Math.min(0.1, (ts - lastFrame) / 1000 || 0); lastFrame = ts;
    if (playing && sim && !sim.done) {
      acc += dt * state.simSpeed;
      let n = 0;
      while (acc >= sim.o.dt && n < 200) { sim.step(); acc -= sim.o.dt; n++; if (sim.done) break; }
      draw();
    }
    requestAnimationFrame(loop);
  }

  // ---------------------------------------------------------------- batch comparison
  const BATCH = [
    ["Random walk", "random", false], ["Gradient ascent", "gradient", false],
    ["Moth surge-and-cast", "moth", false], ["Moth (sensor-aware)", "moth", true],
    ["Infotaxis + A*", "infotaxis", false], ["Infotaxis + A* (sensor-aware)", "infotaxis", true],
  ];
  const median = (a) => { if (!a.length) return null; const s = [...a].sort((p, q) => p - q), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
  let batchRunning = false;
  $("runBatch").addEventListener("click", async () => {
    if (batchRunning) return; batchRunning = true; $("runBatch").disabled = true;
    const N = 10, rows = [], body = $("batchTable").tBodies[0];
    const total = N * BATCH.length; let done = 0;
    for (const [label, strat, aware] of BATCH) {
      const res = [];
      for (let i = 0; i < N; i++) {
        const s = new Simulation({ ...state, strategy: strat, sensorAware: aware, seed: 1000 + i, source: null, start: null });
        while (!s.done) s.step();
        res.push(s.metrics()); done++;
        $("batchProgress").textContent = `${done} / ${total} trials`;
        await new Promise((r) => setTimeout(r, 0));
      }
      const ok = res.filter((r) => r.success);
      rows.push(`<tr><td>${label}</td><td>${Math.round(100 * ok.length / N)}%</td><td>${ok.length ? median(ok.map((r) => r.time)).toFixed(0) : "–"}</td><td>${ok.length ? (ok.reduce((a, r) => a + r.efficiency, 0) / ok.length).toFixed(2) : "–"}</td><td>${median(res.map((r) => r.estimateError)).toFixed(1)}</td><td>${(res.reduce((a, r) => a + r.collisions, 0) / N).toFixed(2)}</td></tr>`);
      body.innerHTML = rows.join("");
    }
    $("batchProgress").textContent = `Done: ${N} trials per strategy at τ = ${state.tauRise.toFixed(2)} s, speed ${state.robotSpeed.toFixed(2)} m/s.`;
    batchRunning = false; $("runBatch").disabled = false;
  });

  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
  restart();
  requestAnimationFrame(loop);
})();
