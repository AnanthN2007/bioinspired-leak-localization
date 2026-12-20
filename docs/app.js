// UI for the Scent Trail Lab. Depends on sim.js (window.LeakSim).
{
  "use strict";
  const { Simulation, DEFAULTS } = window.LeakSim;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const world = $("world"), wctx = world.getContext("2d");
  const trace = $("trace"), tctx = trace.getContext("2d");
  const M = 40; // px per metre on the 1200x800 canvas

  // ---------------------------------------------------------------- content
  // Benchmark numbers from results/benchmark_summary.md (Python, 100 trials each).
  const ANIMALS = [
    { id: "rat", icon: "rat", name: "Rat stereo sniffing", short: "Two nostrils: steer toward the stronger side while heading upwind.",
      organism: "Brown rat (Rattus norvegicus)", senses: "Two nostrils compared at once, plus whiskers that feel the airflow.",
      behaviour: "Rats smell in stereo: they turn toward the nostril that gets more odour, and scan their head side to side when they lose the trail.",
      robot: "Two gas sensors 0.6 m apart on arms, plus the anemometer. Track: go upwind, turned toward the stronger sensor. Lost: head-scan, first toward the side that smelled stronger.",
      score: 63, time: 120, isNew: true },
    { id: "moth", icon: "moth", name: "Moth surge-and-cast", short: "Surge upwind on a whiff, zig-zag crosswind when it is lost.",
      organism: "Male silk moth (Bombyx mori)", senses: "Antennae for pheromone, wind direction felt by the antennae and seen as optic flow.",
      behaviour: "Each whiff triggers a short surge upwind. Without odour the moth casts crosswind in widening zig-zags.",
      robot: "One gas sensor and the anemometer. Surge upwind for 2 s after a hit, cast in widening zig-zags, then sweep the hall crosswind.",
      score: 56, time: 137 },
    { id: "infotaxis", icon: "infotaxis", name: "Infotaxis + A*", short: "Keep a map of where the leak could be and move to learn the most.",
      organism: "Insect search, modelled (Vergassola et al., 2007)", senses: "One sensor and the wind; misses count as information too.",
      behaviour: "A model of how a moth could search when odour hits are rare: move where the uncertainty about the source drops most.",
      robot: "A probability map updated with every hit and miss. Once the map is confident, an A* path drives to the most likely spot.",
      score: 98, time: 79 },
    { id: "gradient", icon: "gradient", name: "Gradient ascent", short: "Run while the reading rises, tumble when it falls.",
      organism: "Bacterium (Escherichia coli)", senses: "One receptor patch, compared over time.",
      behaviour: "Run-and-tumble chemotaxis: keep swimming while things improve, tumble to a random new heading when they don't.",
      robot: "Compare the reading with one second ago: keep going if it rose, turn randomly if not.",
      score: 20, time: 147 },
    { id: "random", icon: "random", name: "Random walk", short: "Straight runs in random directions. The baseline.",
      organism: "Blind forager (null model)", senses: "Ignores the gas until it bumps into the leak.",
      behaviour: "Correlated random walk, the yardstick every real strategy has to beat.",
      robot: "Drive straight for a random time, then pick a new random heading.",
      score: 25, time: 128 },
  ];
  const MAPPING = [
    ["Two nostrils (rat)", "Compared at the same instant: stereo smell", "Two MOX sensors on arms", "0.6 m apart, same type as the main sensor"],
    ["Antennae (moth), receptor patch (bacterium)", "One odour signal, compared over time", "Single MOX gas sensor", "Power-law response with a slow rise and slower recovery"],
    ["Whiskers and antennae feeling the airflow", "Tells which way is upwind", "Anemometer", "Measures the local wind with noise"],
    ["Receptor adaptation and recovery time", "Animals sense with a delay too", "Sensor time constant τ", "The lag that limits safe speed (v·τ rule)"],
    ["Sniffing and head scanning", "Sample the air on purpose when the trail is lost", "Head-scan and cast phases", "Crosswind sweeps that start on the stronger side"],
    ["Brain: what to do with each whiff", "Reactive reflexes or an internal map", "Controller", "Reactive rules (moth, rat) or a belief map (infotaxis)"],
  ];
  const BIG = [["Infotaxis + A*", 98], ["Rat stereo sniffing", 63, true], ["Rat stereo, sensor-aware", 63, true], ["Moth surge-and-cast", 56], ["Moth, sensor-aware", 55], ["Random walk", 25], ["Gradient ascent", 20]];
  const FINDINGS = [
    ["Stereo beats the moth", "On the same 100 scenes the rat found the leak in 63% of trials against the moth's 56%, 17 s faster in the median, and its final guess of the leak position was 3 m closer."],
    ["Smell gradients alone fail", "The bacterium's run-and-tumble (20%) is no better than a random walk (25%): in a patchy plume the reading rises and falls as puffs pass, not as the leak gets closer."],
    ["Stereo shrugs off a slow sensor", "With an 8 s sensor the rat still succeeds in 54% of runs, level with infotaxis (53%), which drops from 92%. Both nostrils lag equally, so left versus right keeps its sign. Lag correction, by contrast, breaks the rat at slow sensors (14%)."],
    ["A map beats reflexes", "Infotaxis reaches the leak in 98% of trials because it also learns from misses. The rat and the moth share the same weak point: finding the plume in the first place."],
  ];

  // ---------------------------------------------------------------- state
  const state = { ...DEFAULTS, strategy: "rat", simSpeed: 6, source: [5.2, 12.4], start: [24.5, 2.5] };
  let sim = null, playing = true, lastFrame = 0, acc = 0;
  try { const saved = JSON.parse(localStorage.getItem("scentTrailTab") || "null"); if (saved) setTimeout(() => selectTab(saved), 0); } catch (e) { /* storage unavailable */ }

  // ---------------------------------------------------------------- render static content
  $("animalList").innerHTML = ANIMALS.map((a) => `
    <div class="animal"><input type="radio" name="strategy" id="st-${a.id}" value="${a.id}"${a.id === state.strategy ? " checked" : ""}>
      <label for="st-${a.id}"><svg aria-hidden="true"><use href="#i-${a.icon}"/></svg><span><b>${esc(a.name)}</b><small>${esc(a.short)}</small></span></label></div>`).join("");
  $("playbook").innerHTML = ANIMALS.map((a) => `
    <article class="beast${a.isNew ? " new" : ""}">
      <svg aria-hidden="true"><use href="#i-${a.icon}"/></svg>
      <h3>${esc(a.name)}</h3>
      <dl><dt>Organism</dt><dd>${esc(a.organism)}</dd><dt>Senses</dt><dd>${esc(a.senses)}</dd><dt>What it does</dt><dd>${esc(a.behaviour)}</dd><dt>On the robot</dt><dd>${esc(a.robot)}</dd></dl>
      <div class="score"><b>${a.score}%</b><span>reached the leak · median ${a.time} s</span></div>
    </article>`).join("");
  $("mapping").innerHTML = MAPPING.map(([b, bs, r, rs]) => `
    <div class="maprow"><div><b>${esc(b)}</b><small>${esc(bs)}</small></div><div class="arrow" aria-hidden="true">→</div><div><b>${esc(r)}</b><small>${esc(rs)}</small></div></div>`).join("");
  $("bigbars").innerHTML = BIG.map(([n, v, hl]) => `<div class="bigrow${hl ? " hl" : ""}"><span>${esc(n)}</span><div class="bar"><i style="width:${v}%"></i></div><b>${v}%</b></div>`).join("");
  $("findings").innerHTML = FINDINGS.map(([h, p]) => `<div class="finding"><b>${esc(h)}</b><p>${esc(p)}</p></div>`).join("");

  // ---------------------------------------------------------------- tabs
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  function selectTab(id) {
    if (!$(id)) return;
    for (const t of tabs) { const on = t.id === id; t.setAttribute("aria-selected", on); t.tabIndex = on ? 0 : -1; $(t.getAttribute("aria-controls")).hidden = !on; }
    try { localStorage.setItem("scentTrailTab", JSON.stringify(id)); } catch (e) { /* ignore */ }
  }
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => selectTab(t.id));
    t.addEventListener("keydown", (e) => {
      const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (d) { const n = tabs[(i + d + tabs.length) % tabs.length]; selectTab(n.id); n.focus(); e.preventDefault(); }
    });
  });
  selectTab("tab-animal");

  // ---------------------------------------------------------------- controls
  const sliders = {
    tauRise: { get: (v) => Math.pow(10, v), set: (x) => Math.log10(x), fmt: (x) => x.toFixed(x < 1 ? 2 : 1) + " s" },
    decayRatio: { fmt: (x) => "× " + x.toFixed(1) },
    noise: { fmt: (x) => x.toFixed(2) },
    stereoBaseline: { fmt: (x) => x.toFixed(2) + " m" },
    robotSpeed: { fmt: (x) => x.toFixed(2) + " m/s" },
    windSpeed: { fmt: (x) => x.toFixed(2) + " m/s" },
    windDir: { fmt: (x) => x.toFixed(0) + "°" },
    driftStdDeg: { fmt: (x) => "± " + x.toFixed(0) + "°" },
    simSpeed: { fmt: (x) => x.toFixed(0) + "×" },
  };
  const restartKeys = new Set(["tauRise", "decayRatio", "noise", "stereoBaseline", "robotSpeed", "windSpeed", "windDir", "driftStdDeg"]);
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
    $("vtau").textContent = `The robot travels ${vt.toFixed(2)} m during one sensor time constant (v·τ). Above about 3 m a robot that ignores the lag starts to miss the plume.`;
  }
  document.querySelectorAll('input[name="strategy"]').forEach((r) => r.addEventListener("change", (e) => { state.strategy = e.target.value; restart(); }));
  $("sensorAware").addEventListener("change", (e) => { state.sensorAware = e.target.checked; restart(); });
  $("seed").value = state.seed;
  $("seed").addEventListener("change", (e) => { state.seed = Math.max(1, Math.floor(+e.target.value || 1)); state.source = null; state.start = null; restart(); });
  $("play").addEventListener("click", () => { playing = !playing; $("play").textContent = playing ? "Pause" : "Play"; });
  $("reset").addEventListener("click", () => restart());
  $("newscen").addEventListener("click", () => { state.seed = Math.floor(Math.random() * 100000) + 1; $("seed").value = state.seed; state.source = null; state.start = null; restart(); });
  for (const id of ["showBelief", "showWind", "showSource"]) $(id).addEventListener("change", draw);
  $("controls").addEventListener("submit", (e) => e.preventDefault());

  world.addEventListener("click", (e) => {
    const r = world.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width * 30, y = (1 - (e.clientY - r.top) / r.height) * 20;
    if (sim.fm.clearance(x, y) < 0.4) return;
    if (document.querySelector('input[name="place"]:checked').value === "leak") state.source = [x, y];
    else state.start = [x, y];
    restart();
  });

  function restart() {
    sim = new Simulation({ ...state });
    state.source = sim.source; state.start = sim.start;
    acc = 0;
    if (!playing) { playing = true; $("play").textContent = "Pause"; }
    draw();
  }

  // ---------------------------------------------------------------- drawing
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const X = (x) => x * M, Y = (y) => (20 - y) * M;
  let col = {};
  const readColors = () => { col = Object.fromEntries(["floor", "equip", "rule", "gas", "robot", "bad", "good", "ink", "ink-2", "belief", "left", "right", "panel", "bg"].map((k) => [k, css("--" + k)])); };

  function draw() {
    if (!sim) return;
    const c = wctx;
    c.fillStyle = col.floor; c.fillRect(0, 0, 1200, 800);
    // floor tiles: 1 m grid, 5 m bays
    c.strokeStyle = col.rule;
    for (let i = 0; i <= 30; i++) { c.globalAlpha = i % 5 ? 0.3 : 0.9; c.beginPath(); c.moveTo(X(i), 0); c.lineTo(X(i), 800); c.stroke(); }
    for (let j = 0; j <= 20; j++) { c.globalAlpha = j % 5 ? 0.3 : 0.9; c.beginPath(); c.moveTo(0, Y(j)); c.lineTo(1200, Y(j)); c.stroke(); }
    c.globalAlpha = 1;
    const st = sim.strategy;
    if ($("showBelief").checked && st.b) {
      let mx = 0; for (let k = 0; k < st.b.length; k++) if (st.b[k] > mx) mx = st.b[k];
      const s = st.bres * M;
      c.fillStyle = col.belief;
      for (let k = 0; k < st.b.length; k++) {
        const a = st.b[k] / (mx || 1);
        if (a < 0.05) continue;
        c.globalAlpha = 0.6 * a;
        c.fillRect(X(st.bx[k]) - s / 2, Y(st.by[k]) - s / 2, s, s);
      }
      c.globalAlpha = 1;
    }
    // gas puffs
    c.fillStyle = col.gas;
    for (const f of sim.plume.f) {
      const r = Math.sqrt(f.r2), peak = sim.plume.Q / (2 * Math.PI * f.r2);
      c.globalAlpha = Math.min(0.55, 0.08 + peak / 8);
      c.beginPath(); c.arc(X(f.x), Y(f.y), Math.max(2, 1.6 * r * M), 0, 2 * Math.PI); c.fill();
    }
    c.globalAlpha = 1;
    if ($("showWind").checked) {
      c.strokeStyle = col["ink-2"]; c.globalAlpha = 0.5; c.lineWidth = 1.5;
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
      else c.roundRect ? c.roundRect(X(o.x0), Y(o.y1), (o.x1 - o.x0) * M, (o.y1 - o.y0) * M, 4) : c.rect(X(o.x0), Y(o.y1), (o.x1 - o.x0) * M, (o.y1 - o.y0) * M);
      c.fill();
    }
    if (st.path && st.path.length) {
      c.strokeStyle = col.good; c.setLineDash([8, 6]); c.lineWidth = 2;
      c.beginPath(); c.moveTo(X(sim.robot.x), Y(sim.robot.y)); for (const p of st.path) c.lineTo(X(p[0]), Y(p[1])); c.stroke();
      c.setLineDash([]); c.lineWidth = 1;
    }
    // trail
    c.strokeStyle = col.robot; c.lineWidth = 2.5; c.globalAlpha = 0.8; c.beginPath();
    sim.trail.forEach((p, i) => (i ? c.lineTo(X(p[0]), Y(p[1])) : c.moveTo(X(p[0]), Y(p[1])))); c.stroke();
    c.globalAlpha = 1; c.lineWidth = 1;
    c.strokeStyle = col.robot; c.lineWidth = 2; c.strokeRect(X(sim.start[0]) - 7, Y(sim.start[1]) - 7, 14, 14); c.lineWidth = 1;
    if ($("showSource").checked) {
      const sx = X(sim.source[0]), sy = Y(sim.source[1]);
      c.strokeStyle = col.bad; c.lineWidth = 2; c.globalAlpha = 0.5;
      c.beginPath(); c.arc(sx, sy, sim.o.successRadius * M, 0, 2 * Math.PI); c.stroke();
      c.globalAlpha = 1; c.fillStyle = col.bad;
      c.beginPath(); for (let i = 0; i < 10; i++) { const r = i % 2 ? 6 : 14, a = -Math.PI / 2 + i * Math.PI / 5; c.lineTo(sx + r * Math.cos(a), sy + r * Math.sin(a)); } c.closePath(); c.fill();
      c.font = "600 18px Figtree, sans-serif"; c.fillText("leak", sx + 16, sy - 10);
      c.lineWidth = 1;
    }
    const est = st.estimate();
    if (est) { const ex = X(est[0]), ey = Y(est[1]); c.strokeStyle = col.good; c.lineWidth = 4; c.beginPath(); c.moveTo(ex - 9, ey - 9); c.lineTo(ex + 9, ey + 9); c.moveTo(ex + 9, ey - 9); c.lineTo(ex - 9, ey + 9); c.stroke(); c.lineWidth = 1; c.fillStyle = col.good; c.font = "600 16px Figtree, sans-serif"; c.fillText("guess", ex + 12, ey + 18); }
    // robot, with the organs it uses
    const rx = X(sim.robot.x), ry = Y(sim.robot.y), h = sim.robot.heading;
    if (sim.o.strategy === "rat") {
      const nos = sim.nostrils(), vals = [sim.readingL, sim.readingR], thr = sim.sensor.threshold;
      nos.forEach(([nx, ny], i) => {
        c.strokeStyle = col["ink-2"]; c.lineWidth = 2; c.beginPath(); c.moveTo(rx, ry); c.lineTo(X(nx), Y(ny)); c.stroke();
        c.fillStyle = i ? col.right : col.left; c.globalAlpha = 0.35 + 0.65 * Math.min(1, Math.max(0, vals[i]) / (2 * thr));
        c.beginPath(); c.arc(X(nx), Y(ny), 7, 0, 2 * Math.PI); c.fill(); c.globalAlpha = 1;
      });
      c.lineWidth = 1;
    } else if (sim.o.strategy === "moth" || sim.o.strategy === "infotaxis") {
      c.strokeStyle = col.robot; c.lineWidth = 2;
      for (const s of [-1, 1]) { const a = h + s * 0.45; c.beginPath(); c.moveTo(rx + 8 * Math.cos(h), ry - 8 * Math.sin(h)); c.quadraticCurveTo(rx + 18 * Math.cos(h), ry - 18 * Math.sin(h), rx + 22 * Math.cos(a), ry - 22 * Math.sin(a)); c.stroke(); }
      c.lineWidth = 1;
    }
    c.fillStyle = col.robot; c.beginPath(); c.arc(rx, ry, sim.robot.radius * M, 0, 2 * Math.PI); c.fill();
    c.strokeStyle = col.floor; c.lineWidth = 3; c.beginPath(); c.moveTo(rx, ry); c.lineTo(rx + 13 * Math.cos(h), ry - 13 * Math.sin(h)); c.stroke(); c.lineWidth = 1;
    c.fillStyle = col["ink-2"]; c.font = "600 18px Figtree, sans-serif";
    c.fillRect(20, 780, 5 * M, 3); c.fillText("5 m", 20, 772);
    drawTrace();
    drawOrgans();
    drawStats();
  }

  function drawTrace() {
    const c = tctx, W = 1200, H = 260, pad = 40;
    c.fillStyle = col.bg; c.fillRect(0, 0, W, H);
    const tr = sim.trace; if (!tr.length) return;
    const rat = sim.o.strategy === "rat";
    const t1 = Math.max(60, sim.t), t0 = t1 - 60;
    const thr = sim.sensor.threshold, beta = sim.sensor.beta;
    let ymax = 2 * thr;
    for (const p of tr) if (p.t >= t0) ymax = Math.max(ymax, p.reading, Math.pow(p.conc, beta), rat ? Math.max(p.left, p.right) : 0);
    ymax = Math.min(ymax * 1.1, 12);
    const px = (t) => pad + (t - t0) / 60 * (W - pad - 10), py = (y) => H - 28 - Math.min(y, ymax) / ymax * (H - 44);
    c.strokeStyle = col.rule; c.fillStyle = col["ink-2"]; c.font = "17px Figtree, sans-serif";
    for (let s = Math.ceil(t0 / 10) * 10; s <= t1; s += 10) { c.beginPath(); c.moveTo(px(s), 8); c.lineTo(px(s), H - 28); c.stroke(); c.fillText(s.toFixed(0) + " s", px(s) - 14, H - 6); }
    const line = (key, color, w, f) => { c.strokeStyle = color; c.lineWidth = w; c.beginPath(); let first = true; for (const p of tr) { if (p.t < t0) continue; const y = py(f ? f(p[key]) : p[key]); if (first) { c.moveTo(px(p.t), y); first = false; } else c.lineTo(px(p.t), y); } c.stroke(); c.lineWidth = 1; };
    line("conc", col.gas, 1.5, (v) => Math.pow(Math.max(v, 0), beta));
    if (rat) { line("left", col.left, 2); line("right", col.right, 2); }
    else line("reading", col.robot, 2.5);
    if (sim.o.sensorAware) line("proc", col.good, 1.5);
    c.strokeStyle = col["ink-2"]; c.setLineDash([6, 6]); c.beginPath(); c.moveTo(pad, py(thr)); c.lineTo(W - 10, py(thr)); c.stroke(); c.setLineDash([]);
  }

  // Live "organ" readout: nostrils (rat) or the single sensor, plus the whisker wind sense.
  let organKind = null;
  function drawOrgans() {
    const thr = sim.sensor.threshold, rat = sim.o.strategy === "rat";
    const kind = rat ? "rat" : "one";
    if (kind !== organKind) {
      organKind = kind;
      $("noseTitle").textContent = rat ? "Nostrils: left vs right" : "Nose: one gas sensor";
      $("nose").innerHTML = (rat ? [["left", "Left", "var(--left)"], ["right", "Right", "var(--right)"]] : [["one", "Sensor", "var(--robot)"]])
        .map(([id, n, c]) => `<div class="nostril"><span>${n}</span><div class="meter"><i id="m-${id}" style="background:${c}"></i><div class="thr" style="left:50%"></div></div><span class="num" id="v-${id}">0.00</span></div>`).join("");
      $("gaugeRow").hidden = !rat;
      $("noseNote").textContent = rat ? "The needle shows the left/right contrast the rat steers by. The tick marks the detection threshold." : "This animal compares one reading over time. The tick marks the detection threshold.";
      for (const k of ["traceKey"]) $(k).querySelectorAll("span").forEach((s, i) => { s.hidden = rat ? i === 1 : (i === 3 || i === 4); });
    }
    const set = (id, v) => { const el = $("m-" + id); if (!el) return; el.style.width = Math.min(100, Math.max(0, v) / (2 * thr) * 100) + "%"; $("v-" + id).textContent = v.toFixed(2); };
    if (rat) {
      set("left", sim.readingL); set("right", sim.readingR);
      const ct = sim.strategy.contrast || 0;
      $("needle").style.left = (50 - Math.max(-1, Math.min(1, 1.5 * ct)) * 50) + "%";
    } else set("one", sim.reading);
    const [u, v] = sim.wind.at(sim.robot.x, sim.robot.y), sp = Math.hypot(u, v), deg = Math.atan2(v, u) * 180 / Math.PI;
    $("windArrow").setAttribute("transform", `rotate(${(90 - deg).toFixed(1)} 32 32)`);
    $("windNote").textContent = `Wind ${sp.toFixed(2)} m/s. The animals with whiskers or antennae head into it (upwind) when they smell gas.`;
  }

  function drawStats() {
    const m = sim.metrics();
    const status = sim.done ? (sim.success ? ["ok", "Leak found"] : ["fail", "Time out"]) : ["run", "Searching"];
    const name = ANIMALS.find((a) => a.id === sim.o.strategy).name + (sim.o.sensorAware ? ", sensor-aware" : "");
    $("hud").innerHTML = `<span class="chip ${status[0]}">${status[1]}</span><span class="chip">${esc(name)}</span><span class="chip">${esc(sim.strategy.mode)}</span><span class="chip num">${m.time.toFixed(1)} s</span>`;
    const cells = [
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
    ["Moth surge-and-cast", "moth", false], ["Moth, sensor-aware", "moth", true],
    ["Rat stereo sniffing", "rat", false], ["Rat stereo, sensor-aware", "rat", true],
    ["Infotaxis + A*", "infotaxis", false], ["Infotaxis + A*, sensor-aware", "infotaxis", true],
  ];
  const median = (a) => { if (!a.length) return null; const s = [...a].sort((p, q) => p - q), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
  let batchRunning = false;
  const head = $("batchTable").innerHTML;
  $("runBatch").addEventListener("click", async () => {
    if (batchRunning) return; batchRunning = true; $("runBatch").disabled = true;
    const N = 10, rows = [];
    const total = N * BATCH.length; let done = 0;
    for (const [label, strat, aware] of BATCH) {
      const res = [];
      for (let i = 0; i < N; i++) {
        const s = new Simulation({ ...state, strategy: strat, sensorAware: aware, seed: 1000 + i, source: null, start: null });
        while (!s.done) s.step();
        res.push(s.metrics()); done++;
        $("batchProgress").textContent = `${done} of ${total} trials`;
        await new Promise((r) => setTimeout(r, 0));
      }
      const ok = res.filter((r) => r.success), pct = Math.round(100 * ok.length / N);
      rows.push(`<div class="cmprow"><span class="lab" style="text-align:left">${esc(label)}</span><div class="bar"><i style="width:${pct}%"></i><span class="pct">${pct}%</span></div>
        <span data-l="Median time">${ok.length ? median(ok.map((r) => r.time)).toFixed(0) + " s" : "–"}</span>
        <span data-l="Path efficiency">${ok.length ? (ok.reduce((a, r) => a + r.efficiency, 0) / ok.length).toFixed(2) : "–"}</span>
        <span data-l="Estimate error">${median(res.map((r) => r.estimateError)).toFixed(1)} m</span>
        <span data-l="Collisions">${(res.reduce((a, r) => a + r.collisions, 0) / N).toFixed(2)}</span></div>`);
      $("batchTable").innerHTML = head + rows.join("");
    }
    $("batchProgress").textContent = `Done: ${N} trials per strategy at τ = ${state.tauRise.toFixed(2)} s, speed ${state.robotSpeed.toFixed(2)} m/s, nostrils ${state.stereoBaseline.toFixed(2)} m apart.`;
    batchRunning = false; $("runBatch").disabled = false;
  });

  const recolor = () => { readColors(); organKind = null; draw(); };
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", recolor);
  new MutationObserver(recolor).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  readColors();
  restart();
  requestAnimationFrame(loop);
}
