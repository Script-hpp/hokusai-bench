// Darwin: the models on this PC compete, and the best one stays. The core (darwin.py) measures, this file shows it as a sea.
"use strict";
window.darwin = (() => {
  const { invoke } = window.__TAURI__.core;
  const root = document.getElementById("page-darwin"), $ = id => document.getElementById(id);
  const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  root.innerHTML = `<canvas id="dw-c" aria-hidden="true"></canvas>
    <section class="dw-scene" id="dw-start"><h1>Which AI fits your <i></i>?</h1><p>Darwin lets the models on your <i></i> compete, keeps the one that suits it best and finds its best settings.</p>
      <div class="dw-wish" role="radiogroup" aria-label="What matters most"></div><div class="dw-row"><button class="main" id="dw-go">Let them compete</button></div></section>
    <section class="dw-scene" id="dw-probe" aria-live="polite"><b></b><p></p><em></em></section>
    <section class="dw-scene" id="dw-sea"><header><div><h1></h1><p></p></div><button id="dw-stop">Stop</button></header><div id="dw-tags"></div>
      <div id="dw-split" hidden><div class="dw-mem" id="dw-card"><b>Graphics card</b><span></span><output></output></div><div class="dw-mem" id="dw-ram"><b>Main memory</b><span></span><output></output></div></div><p id="dw-say" aria-live="polite"></p></section>
    <section class="dw-scene" id="dw-end"><h1></h1><div class="dw-facts"></div><p id="dw-why"></p><div class="dw-row"><button class="main" id="dw-use">Use it in Volta</button><button id="dw-see" hidden>See the difference</button><button id="dw-again" class="bare">Start over</button></div><p id="dw-more" hidden></p></section>
    <section class="dw-scene" id="dw-feel"><h1>Fast is only half of it</h1><p></p><div class="dw-pair"></div><div class="dw-row"><button class="main" id="dw-replay">Play again</button><button id="dw-back">Back</button></div></section>`;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches, TAU = Math.PI * 2, c = $("dw-c"), x = c.getContext("2d");
  let W = 0, H = 0, run = 0, rows = [], pc = { laptop: true, cores: 16, ram: 32, card: 0 };
  const s = { tanks: 0, card: 0, ram: 0, over: 0, dive: 0, fill: 0, chip: 0, cores: 0, claw: 0, live: 0, gauge: 0, pool: 0, m0: 0, m1: 0, m2: 0 }, goal = { ...s }; // what is drawn, and where it is going
  const mix = (a, b, k) => a + (b - a) * k, ease = k => k < .5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2;
  const rgb = (a, b, k) => `rgb(${a.map((v, i) => Math.round(mix(v, b[i], k)))})`;
  const DEEP = [13, 38, 60], BLUE = [38, 104, 152], NIGHT = [10, 19, 28], FOAM = [238, 245, 248];

/** The same wave with fewer bits: rounded to a few heights, as the numbers in the file are. */
function coarse(P, o) {
  const steps = Math.max(2, Math.round(2 ** (o.bits - 1))), size = (o.a + 4) * 1.02 / steps, wide = Math.max(1, Math.round(22 / 2 ** (o.bits - 1.7)));
  if (size < 1.2) return P;
  const out = [];
  for (let i = 0; i < P.length; i += wide) { const y = o.y - Math.round((o.y - P[i][1]) / size) * size, end = P[Math.min(P.length - 1, i + wide)][0]; out.push([P[i][0], y, P[i][2]], [end, y, P[i][2]]); }
  return out;
}

/** One line of water: points run in circles, so crests turn sharp. Never below base. */
function ridge(x0, x1, base, high, len, T, k) {
  const P = [], K = TAU / len, e = high / 2;
  for (let u = x0 - len; u <= x1 + len; u += 5) {
    const f = u * K - T + k * 2.1, g = .7 + .3 * Math.sin(u * K * .31 + T * .4 + k * 1.7);
    P.push([u + Math.sin(f) * Math.min(.82 / K, e * 1.25), base - e * g * (1 - Math.cos(f)), -Math.cos(f)]);
  }
  return P;
}
function water(P, bottom, fill, foam, wide) {
  x.beginPath(); x.moveTo(P[0][0], bottom); for (const p of P) x.lineTo(p[0], p[1]); x.lineTo(P.at(-1)[0], bottom); x.closePath();
  x.fillStyle = fill; x.fill();
  if (!foam) return;
  x.globalAlpha = foam; x.strokeStyle = `rgb(${FOAM})`; x.lineWidth = wide; x.lineJoin = "round"; x.beginPath(); P.forEach((p, i) => i ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1])); x.stroke(); x.globalAlpha = 1;
}
/** Foam on the crests and streaks below them, as cut into the woodblock. */
function carve(P, high, T, a) {
  if (high < 7 || a < .02) return;
  x.save(); x.globalAlpha *= a; x.lineCap = "round";
  for (const [k, off] of [[.5, .2], [.28, .4], [.14, .62]]) { x.strokeStyle = `rgba(150,200,232,${k})`; x.lineWidth = 1.3; x.beginPath(); let on = false; for (const p of P) { if (p[2] > .1 - off * .5) { const q = [p[0], p[1] + high * off]; on ? x.lineTo(...q) : x.moveTo(...q); on = true; } else on = false; } x.stroke(); }
  x.fillStyle = `rgb(${FOAM})`;
  // small claws of foam that run down the front of each crest
  P.forEach((p, i) => {
    if (p[2] < .35) return;
    const front = i + 3 < P.length && P[i + 3][1] > p[1], w = (p[2] - .35) / .65, b = Math.min(3.6, high * .055) * w * (front ? 1 : .35) * (.6 + .4 * Math.sin(i * 2.7 + T * 2));
    if (b > .35) { x.beginPath(); x.arc(p[0] + (front ? b * .6 : 0), p[1] + b * .2, b, 0, TAU); x.fill(); }
    if (front && w > .45 && i % 3 === 0) { const l = high * .13 * w; x.beginPath(); x.moveTo(p[0], p[1] - l * .3); x.quadraticCurveTo(p[0] + l * 1.5, p[1] - l * .5, p[0] + l * 1.5, p[1] + l * .9); x.quadraticCurveTo(p[0] + l * .8, p[1] + l * .1, p[0] - l * .2, p[1] + l * .5); x.fill(); }
  });
  x.restore();
}
/** A rowing boat as in the print. It sits on the water line P at u and tilts with it. */
function boat(P, u, g, lit, a, dir = 1) {
  let i = P.findIndex(p => p[0] >= u); if (i < 6 || i > P.length - 7) return;
  const A = P[i - 5], B = P[i + 5], y = (P[i][1] * 2 + A[1] + B[1]) / 4, tilt = Math.atan2(B[1] - A[1], B[0] - A[0]) * .6;
  x.save(); x.globalAlpha *= a; x.translate(u, y + 2 * g); x.rotate(tilt); x.scale(g * dir, g);
  for (let k = 0; k < 5; k++) { const px = -13 + k * 6; x.fillStyle = "#3f7fae"; x.beginPath(); x.ellipse(px, -6.5, 2.7, 4.2, .35, 0, TAU); x.fill(); x.fillStyle = "#f0e3cc"; x.beginPath(); x.arc(px + 1.8, -11, 1.9, 0, TAU); x.fill(); }
  x.beginPath(); x.moveTo(-30, -8); x.quadraticCurveTo(-18, -2, 0, -2.5); x.quadraticCurveTo(20, -3, 36, -13); x.quadraticCurveTo(25, 4, 6, 5); x.quadraticCurveTo(-20, 6, -30, -8); x.closePath(); x.fillStyle = rgb([128, 112, 92], [226, 190, 138], lit); x.fill(); x.strokeStyle = "#0c1d2b"; x.lineWidth = 1; x.stroke();
  x.beginPath(); x.moveTo(-26, -3.5); x.quadraticCurveTo(0, 3, 29, -6); x.strokeStyle = "rgba(70,45,25,.55)"; x.stroke();
  x.restore();
}
/** Night sky: moon, a few stars, and bands of mist that drift. */
const STARS = Array.from({ length: 46 }, (_, i) => [(i * .6180339) % 1, ((i * .7548777) % 1) ** 1.4 * .5, .5 + (i * 37 % 10) / 12]);
function heaven(X, Y, w, h, T, moon, a) {
  const g = Math.min(w, h) / 100;
  x.save(); x.globalAlpha *= a; x.fillStyle = "#dcebf4";
  for (const [u, v, b] of STARS) { x.save(); x.globalAlpha *= .5 * (calm ? 1 : .65 + .35 * Math.sin(T * 1.3 + u * 40)); x.beginPath(); x.arc(X + u * w, Y + v * h, Math.max(.5, b * g * .16), 0, TAU); x.fill(); x.restore(); }
  const mx = X + moon[0] * w, my = Y + moon[1] * h, R = moon[2] * g, glow = x.createRadialGradient(mx, my, R * .8, mx, my, R * 5); glow.addColorStop(0, "rgba(214,218,200,.17)"); glow.addColorStop(1, "rgba(238,226,196,0)");
  x.fillStyle = glow; x.fillRect(mx - R * 5, my - R * 5, R * 10, R * 10); x.fillStyle = "#efe3c6"; x.beginPath(); x.arc(mx, my, R, 0, TAU); x.fill();
  for (let i = 0; i < 4; i++) { // mist
    const lw = w * (.26 + i * .07), lh = g * (1.5 + i * .3), px = X + ((i * .31 + T * .004 * (1 + i * .4)) % 1.4 - .3) * w, py = Y + h * (.2 + i * .105);
    x.fillStyle = `rgba(158,190,212,${.1 - i * .012})`; for (let k = 0; k < 3; k++) { x.beginPath(); x.roundRect(px + k * lw * .16, py + k * lh * .92, lw * (1 - k * .24), lh, lh / 2); x.fill(); }
  }
  x.restore();
}
/** Fine grain, like paper under the ink. */
const paper = document.createElement("canvas"); paper.width = paper.height = 180;
{ const p = paper.getContext("2d"), d = p.createImageData(180, 180); for (let i = 0; i < d.data.length; i += 4) { const n = Math.random(); d.data[i] = d.data[i + 1] = d.data[i + 2] = n > .5 ? 255 : 0; d.data[i + 3] = Math.abs(n - .5) * 20; } p.putImageData(d, 0, 0); }
function fuji(cx, base, h) {
  const w = h * 2.5, side = (d, k) => [cx + d * (w * .055 + (w - w * .055) * k ** 1.55), base - h * (1 - k)];
  const edge = d => Array.from({ length: 21 }, (_, i) => side(d, i / 20));
  x.beginPath(); for (const p of [...edge(-1).reverse(), ...edge(1)]) x.lineTo(...p); x.closePath(); const rock = x.createLinearGradient(0, base - h, 0, base); rock.addColorStop(0, "#35597a"); rock.addColorStop(1, "#1a364c"); x.fillStyle = rock; x.fill();
  x.beginPath(); for (const p of edge(-1).slice(0, 7).reverse()) x.lineTo(...p); for (const p of edge(1).slice(0, 7)) x.lineTo(...p);
  const [r, y] = side(1, .3), l = side(-1, .3)[0]; for (let i = 1; i < 8; i++) x.lineTo(mix(r, l, i / 8), y + (i % 2 ? h * .11 : -h * .07)); x.closePath(); x.fillStyle = "#cfdfe8"; x.fill();
}
/** The great wave: rises from the lower right and leans to the left, over the mountain. In a box 100 wide, 100 high. */
function great(k, T) {
  if (k < .01) return;
  const size = Math.min(H * .96, W * .56), g = size / 100, up = ease(k), sway = calm ? 0 : Math.sin(T * .5) * 1.1;
  const X = u => W - (118 - u) * g + (1 - up) * 30 * g, Y = v => H + 4 - v * g * up;
  const tip = (u, v) => [X(u + sway * v / 60), Y(v)];
  const B = (...p) => x.bezierCurveTo(...tip(p[0], p[1]), ...tip(p[2], p[3]), ...tip(p[4], p[5]));
  const shape = () => { x.beginPath(); x.moveTo(...tip(4, -6)); B(34, 2, 56, 20, 50, 46); B(47, 60, 34, 66, 19, 60); B(22, 80, 48, 96, 74, 86); B(96, 78, 108, 52, 126, 44); x.lineTo(...tip(126, -6)); x.closePath(); };
  shape(); const grad = x.createLinearGradient(0, Y(92), 0, H); grad.addColorStop(0, "#2f7db3"); grad.addColorStop(.55, "#1d5784"); grad.addColorStop(1, "#103552"); x.fillStyle = grad; x.fill();
  x.save(); shape(); x.clip(); x.lineCap = "round"; // bands inside, as cut into the woodblock
  for (let i = 0; i < 11; i++) {
    const q = i / 10; x.strokeStyle = i % 3 === 0 ? "rgba(222,238,246,.82)" : i % 3 === 1 ? "rgba(125,184,232,.6)" : "rgba(10,34,54,.62)"; x.lineWidth = g * mix(1.5, .8, q) * (i % 3 === 0 ? .8 : 1.3);
    x.beginPath(); x.moveTo(...tip(16 + i * 10, -6)); B(48 + i * 7.5, 8 + i * 1.5, 63 + i * 6, 28 + i * 1.2, 57 + i * 5.2, 52 + i * 1.6); B(57 + i * 5.2 - (6 + i * .8) * .5, 52 + i * 1.6 + (24 + i * .4) * .5, 45 + i * 3.4, 75 + i * .9, 33 + i * 3.1, 72 + i * 1.25); x.stroke();
  }
  x.restore();
  // foam: claws along the lip, each one splits into smaller ones
  const at = t => { const seg = t < .5 ? [[50, 46], [47, 60], [34, 66], [19, 60]] : [[19, 60], [22, 80], [48, 96], [74, 86]], q = t < .5 ? t * 2 : t * 2 - 1, r = 1 - q; return [0, 1].map(i => r ** 3 * seg[0][i] + 3 * r * r * q * seg[1][i] + 3 * r * q * q * seg[2][i] + q ** 3 * seg[3][i]); };
  // one finger: a tapered hook that curls towards the water
  const hook = (u, v, a, l, bend) => {
    const n = 7, left = [], right = []; let p = [u, v], b = a;
    for (let i = 0; i <= n; i++) { const w = l * .19 * (1 - i / n) ** .8, sx = Math.sin(b) * w, cy = Math.cos(b) * w; left.push([p[0] + sx, p[1] - cy]); right.unshift([p[0] - sx, p[1] + cy]); p = [p[0] + Math.cos(b) * l / n, p[1] + Math.sin(b) * l / n]; b += bend / n; }
    x.beginPath(); [...left, ...right].forEach((q, i) => i ? x.lineTo(...tip(...q)) : x.moveTo(...tip(...q))); x.closePath();
  };
  const fingers = [], balls = [];
  for (let i = 0; i <= 40; i++) { const t = .13 + i / 40 * .87, [u, v] = at(t), big = Math.sin(Math.min(1, (t - .1) / .9) * Math.PI) ** .6; balls.push([u, v, (1.1 + (i * 7 % 5) * .28) * big + .25]); }
  for (let i = 0; i < 19; i++) {
    const q = i / 18, [u, v] = at(.2 + q * .62), a = mix(-1.75, -4.1, q) + Math.sin(i * 2.3) * .16 + (calm ? 0 : Math.sin(T * 1.1 + i * .8) * .05), l = (6 + (i * 5 % 4) * 1.1) * Math.sin(mix(.5, 2.7, q));
    fingers.push([u, v, a, l, 1.5]); fingers.push([u + Math.cos(a) * l * .32, v + Math.sin(a) * l * .32, a - .75, l * .6, 1.7]); fingers.push([u + Math.cos(a) * l * .3, v + Math.sin(a) * l * .3, a + .8, l * .5, 1.5]);
  }
  x.fillStyle = `rgb(${FOAM})`; x.strokeStyle = "#1d5784"; x.lineWidth = g * .55; x.lineJoin = "round";
  for (const fill of [false, true]) { // outline first, so that the foam is one white shape with a dark edge
    for (const [u, v, b] of balls) { x.beginPath(); x.arc(...tip(u, v), g * b, 0, TAU); fill ? x.fill() : x.stroke(); }
    for (const f of fingers) { hook(...f); fill ? x.fill() : x.stroke(); }
  }
  for (let i = 0; i < 46; i++) { const a = i * 2.399, d = calm ? .4 : (T * .09 + i * .137) % 1, u = 10 + (i * 37 % 60) * .85 - d * 14, v = 52 + (i * 23 % 44) * .95 - d * d * 34; x.globalAlpha = Math.min(1, (1 - d) * 2) * k; x.beginPath(); x.arc(...tip(u, v), g * (.22 + (i * 13 % 7) * .08), 0, TAU); x.fill(); } x.globalAlpha = 1;
}
function draw(T, dt) {
  const r = Math.min(devicePixelRatio || 1, 2), w = root.clientWidth, h = root.clientHeight; if (!w || !h) return;
  if (c.width !== (w * r | 0) || c.height !== (h * r | 0)) { c.width = w * r; c.height = h * r; } W = w; H = h;
  const q = calm ? 1 : Math.min(1, dt * 2.6);
  for (const k in s) s[k] += (goal[k] - s[k]) * (k === "claw" ? q * .55 : q);
  for (const o of rows) { o.a += (o.to - o.a) * q; o.y += (o.at - o.y) * q; o.l += (o.lit - o.l) * q; o.f += (o.fade - o.f) * q; o.go += ((o.out ? .12 : 1) - o.go) * q; }
  x.setTransform(r, 0, 0, r, 0, 0); x.fillStyle = "#0a131c"; x.fillRect(0, 0, W, H);
  // the laptop, and then through its screen into the sea
  const d = ease(Math.min(1, s.dive)), lw = Math.min(W * (!pc.laptop ? .6 : .7), H * .62, 620), lh = lw * .6, desk = !pc.laptop, lx = (W - lw * (desk ? 1.34 : 1)) / 2, ly = H * .075;
  const S = { x: mix(lx, 0, d), y: mix(ly, 0, d), w: mix(lw, W, d), h: mix(lh, H, d) }, z = S.w / lw;
  if (d < .98) { const m = [S.x + S.w / 2, S.y + S.h * .6], l = x.createRadialGradient(...m, S.w * .2, ...m, S.w * 1.05); l.addColorStop(0, `rgba(58,128,178,${.3 * (1 - d)})`); l.addColorStop(1, "rgba(58,128,178,0)"); x.fillStyle = l; x.fillRect(0, 0, W, H); }
  x.save(); x.beginPath(); x.roundRect(S.x, S.y, S.w, S.h, mix(12, 0, d)); x.clip();
  const sky = x.createLinearGradient(0, S.y, 0, S.y + S.h); sky.addColorStop(0, "#0b1824"); sky.addColorStop(.6, "#17324a"); sky.addColorStop(1, "#1c4059"); x.fillStyle = sky; x.fillRect(S.x, S.y, S.w, S.h);
  if (d < .98) {
    x.globalAlpha = 1 - d; const u = S.h / 100; heaven(S.x, S.y, S.w, S.h, T, [.26, .27, 6], 1);
    fuji(S.x + S.w * .64, S.y + S.h * .8, u * 24);
    for (let i = 0; i < 4; i++) { const base = S.y + S.h * (1 - mix(.13, .5, s.fill) * (1 - i * .2)) + i * u * 3; const P = ridge(S.x, S.x + S.w, base, u * (6 + i * 2.5), u * (34 + i * 8), T * (.8 + i * .22), i); if (i === 2) boat(P, S.x + S.w * (.3 + (calm ? 0 : T * .012) % .5), u * .26, 1, 1); water(P, S.y + S.h, rgb(BLUE, DEEP, i / 3), .75, 1.6 + i * .3); carve(P, u * (7 + i * 2.5), T, .8); }
    x.globalAlpha = 1;
  }
  if (d > .02) {
    x.globalAlpha = d; heaven(0, 0, W, H, T, [mix(.565, .43, s.claw), mix(.105, .13, s.claw), mix(3.4, 5, s.claw)], 1); x.globalAlpha = d;
    if (s.claw > .02) { x.globalAlpha = s.claw; fuji(W * .5, H * .87, H * .13); x.globalAlpha = 1; great(s.claw, T); }
    rows.forEach((o, i) => { if (o.f < .01) return; x.globalAlpha = o.f * d; const busy = o.wait && !calm ? gap() * .16 * (1 + Math.sin(T * 3.2)) : 0; let P = ridge(0, W, o.y, 4 + o.a + busy, 150 + i * 14, T * (.9 + o.v / 40) + i, i); if (o.bits) P = coarse(P, o); o.u = (o.u ?? W * (.3 + i * .09)) + (calm ? 0 : dt * W * o.v / 40 * .085 * o.go); if (o.u > W + 60) o.u = -60; if (!o.bits) boat(P, o.u, Math.min(1.25, gap() / 74), o.l, o.f * (.45 + .55 * o.go)); water(P, H, rgb(rgbOf(i), BLUE, o.l * .75), 0); if (!o.bits || o.bits > 5) carve(P, o.a, T, .35 + o.l * .65); x.globalAlpha = 1; x.save(); x.globalAlpha = o.f * d; line(P, .28 + o.l * .72, 1.4 + o.l * 1.8); x.restore(); });
    if (s.claw > .02) for (let i = 0; i < 3; i++) { x.globalAlpha = s.claw; const P = ridge(0, W, H * (.9 + i * .045), H * (.035 + i * .008), 210 + i * 50, T * (.7 + i * .2), i + 5); if (i === 1) { boat(P, W * .3 + (calm ? 0 : Math.sin(T * .16) * W * .035), Math.min(1.7, H / 480), 1, 1); } water(P, H, ["#215f8d", "#184a70", "#0f3450"][i], 0); carve(P, H * (.035 + i * .008), T, .9); line(P, .85 * s.claw, 2 + i * .5); }
    x.globalAlpha = 1; tanks(T); pool(T); gauge(T);
  }
  x.restore();
  if (d < .98) { // frame, keyboard and the parts that light up
    x.globalAlpha = 1 - d; x.strokeStyle = "#5e7486"; x.lineWidth = 2; x.beginPath(); x.roundRect(S.x - 9 * z, S.y - 9 * z, S.w + 18 * z, S.h + 18 * z, 18 * z); x.stroke();
    const by = S.y + S.h + 9 * z, bh = lw * .17 * z, over = lw * .1 * z, gs = z * lw / 560, lit = k => rgb([38, 54, 68], [125, 184, 232], k);
    const chip = (px, py, pw, ph) => { x.fillStyle = lit(s.chip); x.beginPath(); x.roundRect(px, py, pw, ph, 6 * gs); x.fill(); if (s.chip > .05) { x.save(); x.clip(); water(ridge(px, px + pw, py + ph * .8, ph * .47 * s.chip, 44 * gs, T * 4, 1), py + ph, "#1d5784", .9, 1.5); x.restore(); } };
    const cores = (px, py, per) => { for (let i = 0; i < Math.min(16, pc.cores); i++) { const on = Math.max(0, Math.min(1, s.cores * 17 - i)), a = calm ? 1 : .82 + .18 * Math.sin(T * 5 + i); x.fillStyle = lit(on * a); x.beginPath(); x.roundRect(px + i % per * 22 * gs, py + Math.floor(i / per) * 18 * gs, 16 * gs, 12 * gs, 3 * gs); x.fill(); } };
    if (!pc.laptop) { // monitor on a stand, and the tower beside it
      const mid = S.x + S.w / 2, foot = by + 62 * gs;
      x.fillStyle = "#0e1a25"; x.beginPath(); x.moveTo(mid - 24 * gs, by); x.lineTo(mid - 32 * gs, foot); x.lineTo(mid + 32 * gs, foot); x.lineTo(mid + 24 * gs, by); x.fill(); x.stroke(); x.beginPath(); x.roundRect(mid - 92 * gs, foot, 184 * gs, 9 * gs, 4 * gs); x.fill(); x.stroke();
      const tx = S.x + S.w + 40 * gs, ty = S.y + 8 * gs, tw = 152 * gs, th = foot + 9 * gs - ty, in_ = tx + 24 * gs;
      x.beginPath(); x.roundRect(tx, ty, tw, th, 12 * gs); x.fill(); x.stroke();
      x.lineWidth = 1.2; x.beginPath(); x.roundRect(tx + 12 * gs, ty + 12 * gs, tw - 24 * gs, th - 62 * gs, 7 * gs); x.stroke(); x.lineWidth = 2;
      cores(in_, ty + 36 * gs, 4);
      for (let i = 0; i < 4; i++) { x.fillStyle = lit(Math.max(0, Math.min(1, s.fill * 4.4 - i))); x.beginPath(); x.roundRect(in_ + i * 28 * gs, ty + 130 * gs, 18 * gs, 62 * gs, 3 * gs); x.fill(); }
      chip(in_ - 4 * gs, ty + 216 * gs, 112 * gs, 44 * gs);
      x.fillStyle = "#5e7486"; x.beginPath(); x.arc(tx + tw / 2, ty + th - 25 * gs, 5 * gs, 0, TAU); x.fill();
    } else {
      x.beginPath(); x.moveTo(S.x - 6 * z, by); x.lineTo(S.x + S.w + 6 * z, by); x.lineTo(S.x + S.w + over, by + bh); x.quadraticCurveTo(S.x + S.w + over, by + bh + 9 * z, S.x + S.w + over - 12 * z, by + bh + 9 * z); x.lineTo(S.x - over + 12 * z, by + bh + 9 * z); x.quadraticCurveTo(S.x - over, by + bh + 9 * z, S.x - over, by + bh); x.closePath(); x.fillStyle = "#0e1a25"; x.fill(); x.stroke();
      const cx = W / 2, my = by + bh * .5;
      cores(cx + 28 * gs, my - 15 * gs, 8); chip(cx - 206 * gs, my - 15 * gs, 176 * gs, 30 * gs);
    }
    x.globalAlpha = 1;
  }
  x.fillStyle = x.createPattern(paper, "repeat"); x.fillRect(0, 0, W, H);
  const edge = x.createRadialGradient(W / 2, H * .46, Math.min(W, H) * .45, W / 2, H * .46, Math.hypot(W, H) * .62); edge.addColorStop(0, "rgba(5,11,17,0)"); edge.addColorStop(1, "rgba(5,11,17,.5)"); x.fillStyle = edge; x.fillRect(0, 0, W, H);
  $("dw-tags").childNodes.forEach((t, i) => { if (rows[i]) t.style.top = rows[i].y + gap() * .24 + "px"; });
}
/** Two memories, one model: the water shows how many GB of it lie in which one. */
const tank = i => { const h = H * .46, w = Math.min(W * .3, 330), hh = h * (i ? 1 : .62); return { x: W / 2 + (i ? 34 : -34 - w), y: H * .8 - hh, w, h: hh, gb: i ? pc.ram : pc.card }; };
function tanks(T) {
  if (s.tanks < .01) return;
  [s.card, s.ram].forEach((gb, i) => {
    const t = tank(i), full = Math.min(1, gb / t.gb), top = t.y + t.h * (1 - full);
    x.save(); x.globalAlpha = s.tanks; x.beginPath(); x.roundRect(t.x, t.y, t.w, t.h, 16); x.fillStyle = "rgba(7,15,23,.62)"; x.fill();
    x.save(); x.clip();
    if (gb > .1) for (let k = 0; k < 3; k++) { const P = ridge(t.x, t.x + t.w, top + 14 + k * 20, 13 + k * 3, 74 + k * 18, T * (i ? .7 : 1.9) + k, k + i * 3); water(P, t.y + t.h + 20, rgb(i ? [34, 84, 120] : [52, 132, 190], DEEP, k / 3), .85, 1.8); carve(P, 13 + k * 3, T, .7); }
    x.restore();
    x.lineWidth = 2; x.strokeStyle = i ? "#5e7486" : rgb([94, 116, 134], [240, 147, 124], s.over); x.beginPath(); x.roundRect(t.x, t.y, t.w, t.h, 16); x.stroke(); x.restore();
    if (!i && s.over > .05) { x.save(); x.globalAlpha = s.tanks * s.over; x.fillStyle = `rgb(${FOAM})`; for (let k = 0; k < 26; k++) { const q = calm ? .3 : (T * .7 + k * .137) % 1, side = k % 2 ? 1 : -1; x.beginPath(); x.arc(t.x + (side > 0 ? t.w : 0) + side * q * (14 + k % 5 * 6), t.y + 4 - Math.sin(q * 3) * 26 + q * q * 120, 1.4 + k % 3, 0, TAU); x.fill(); } x.restore(); }
  });
  [["dw-card", 0, s.card], ["dw-ram", 1, s.ram]].forEach(([id, i, gb]) => { const t = tank(i), e = $(id); e.style.left = t.x + "px"; e.style.width = t.w + "px"; e.style.top = t.y - 58 + "px"; e.querySelector("output").textContent = `${gb.toFixed(1)} GB`; });
}

/** Main memory as one big tank: other programs, the model and the chat lie on top of each other. */
let plan = null, live = null, cores = [];
function pool(T) {
  if (s.pool < .01 || !plan) return;
  const w = Math.min(W * .46, 520), h = H * .5, X = Math.max(W * .05, W * .5 - w * .72), Y = H * .27, px = h / plan.total, parts = [["Other programs", s.m0, [44, 66, 84]], [plan.name, s.m1, [46, 122, 176]], ["Your chat", s.m2, [132, 184, 216]]];
  x.save(); x.globalAlpha = s.pool; x.beginPath(); x.roundRect(X, Y, w, h, 18); x.fillStyle = "rgba(7,15,23,.62)"; x.fill();
  x.save(); x.clip();
  let sum = parts.reduce((a, p) => a + p[1], 0); const top = Y + h - sum * px;
  for (let i = parts.length - 1; i >= 0; i--) { // from the top down, so that every layer covers the one above its own surface
    const [, gb, col] = parts[i], y = Y + h - sum * px, big = i === 1 ? 12 : 6; sum -= gb;
    if (gb < .05) continue;
    const P = ridge(X, X + w, y + big * .7, big, 88 + i * 26, T * (i === 1 ? 1.5 : .8) + i * 2, i + 2);
    water(P, Y + h + 20, rgb(col, DEEP, .12), .9, 1.8); if (i === 1) carve(P, 12, T, .8);
  }
  x.restore(); x.lineWidth = 2; x.strokeStyle = "#5e7486"; x.beginPath(); x.roundRect(X, Y, w, h, 18); x.stroke();
  // names beside the tank, never closer than two lines of text
  const font = getComputedStyle(root).fontFamily, free = plan.total - s.m0 - s.m1 - s.m2, rows = []; let y = Y + h;
  for (const [n, gb] of parts) { rows.push([n, gb, y - gb * px / 2]); y -= gb * px; }
  rows.push(["Free", free, (Y + y) / 2]); for (let i = 1; i < rows.length; i++) rows[i][3] = 0;
  const step = 46; let low = Y + h + step - 14; for (const r of rows) { r[3] = Math.min(r[2], low - step); low = r[3]; }
  const lack = Y + 12 - low; if (lack > 0) for (const r of rows) r[3] += lack * (rows.indexOf(r) / (rows.length - 1));
  for (const [n, gb, mid, at] of rows) {
    if (gb < .05) continue;
    const a = Math.min(1, gb * 2); x.globalAlpha = s.pool * a; x.strokeStyle = "rgba(190,215,235,.35)"; x.lineWidth = 1; x.beginPath(); x.moveTo(X + w + 6, mid); x.lineTo(X + w + 20, mid); x.lineTo(X + w + 32, at); x.lineTo(X + w + 40, at); x.stroke();
    x.textBaseline = "alphabetic"; x.fillStyle = "#edf3f7"; x.font = `600 19px ${font}`; x.fillText(`${gb.toFixed(1)} GB`, X + w + 48, at + 1); x.fillStyle = "#b9c7d2"; x.font = `13.5px ${font}`; x.fillText(n, X + w + 48, at + 19);
  }
  x.restore();
}
/** Small glass beside the Stop button: how full the memory is right now. */
function gauge(T) {
  if (s.gauge < .01 || !live || W < 640) return;
  const w = 132, h = 42, stop = $("dw-stop"), X = W * .95 - stop.offsetWidth - w - 14, Y = stop.offsetTop + H * .055 - (stop.offsetParent === root ? H * .055 : 0), k = Math.min(1, s.live / live.total), full = k > .93, font = getComputedStyle(root).fontFamily;
  x.save(); x.globalAlpha = s.gauge; x.beginPath(); x.roundRect(X, Y, w, h, h / 2); x.fillStyle = "rgba(10,19,28,.72)"; x.fill(); x.save(); x.clip();
  const P = ridge(X, X + w, Y + h * (1 - k) + 5, 6, 46, T * 1.7, 1); water(P, Y + h + 6, full ? "#8a4a3a" : "#1f5f8e", .3, 1.2); x.restore();
  x.strokeStyle = full ? "#f0937c" : "rgba(190,215,235,.3)"; x.lineWidth = 1; x.beginPath(); x.roundRect(X, Y, w, h, h / 2); x.stroke();
  const say = (t, u, v) => { x.fillStyle = "#b9c7d2"; x.font = `12px ${font}`; x.textAlign = "center"; x.fillText(t, u, v); };
  x.textAlign = "center"; x.textBaseline = "middle"; x.fillStyle = "#edf3f7"; x.font = `600 13.5px ${font}`; x.fillText(`${s.live.toFixed(1)} of ${live.total.toFixed(0)} GB`, X + w / 2, Y + h / 2 + 1); say("Memory now", X + w / 2, Y + h + 14);
  const n = live.cpu.length; if (n && W > 860) { // one bar per core, each as high as the core is busy
    const cw = 18 + n * 6, cx = X - cw - 12; cores = live.cpu.map((v, i) => { const was = cores[i] ?? 0; return was + (v - was) * .08; });
    x.beginPath(); x.roundRect(cx, Y, cw, h, 14); x.fillStyle = "rgba(10,19,28,.72)"; x.fill(); x.strokeStyle = "rgba(190,215,235,.3)"; x.stroke();
    cores.forEach((v, i) => { const b = Math.max(3, v * (h - 14)); x.fillStyle = rgb([58, 84, 104], [150, 208, 244], Math.min(1, v * 1.2)); x.beginPath(); x.roundRect(cx + 10 + i * 6, Y + h - 7 - b, 4, b, 2); x.fill(); });
    say("Processor now", cx + cw / 2, Y + h + 14);
  }
  x.restore();
}
const rgbOf = i => { const k = i / Math.max(1, rows.length - 1); return [0, 1, 2].map(j => mix([24, 58, 84][j], NIGHT[j] + 3, k)); };
const line = (P, a, w) => { x.globalAlpha *= a; x.strokeStyle = `rgb(${FOAM})`; x.lineWidth = w; x.lineJoin = "round"; x.beginPath(); P.forEach((p, i) => i ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1])); x.stroke(); };
const gap = () => root.clientHeight * .7 / Math.max(4, rows.length);
let last = 0, clock = 3, alive = false;
function loop(t) {
  if (!root.classList.contains("active")) { alive = false; return; }
  const dt = Math.min(.05, (t - last) / 1000); last = t; if (!calm) clock += dt; draw(clock, dt); requestAnimationFrame(loop);
}

  // -- scenes ---------------------------------------------------------------------------------
  const scenes = [...root.querySelectorAll(".dw-scene")], q = (sel, el = root) => el.querySelector(sel);
  let on = "";
  const show = id => { on = id; scenes.forEach(e => { e.classList.toggle("on", e.id === "dw-" + id); e.inert = e.id !== "dw-" + id; }); };
  const words = () => root.querySelectorAll("h1 i, p i").forEach(e => { e.textContent = pc.laptop ? "laptop" : "PC"; });
  const wait = ms => new Promise((ok, no) => { const me = run; setTimeout(() => me === run ? ok() : no("stopped"), window.darwinFast ? ms / window.darwinFast : ms); });
  const WISH = [["fast", "Fast answers"], ["balanced", "Balanced"], ["strong", "Best answers"]];
  let wish = localStorage.getItem("darwin wish") || "balanced";
  const wishes = () => q(".dw-wish").replaceChildren(...WISH.map(([v, t]) => { const b = make("button", { type: "button", textContent: t, className: v === wish ? "on" : "", onclick: () => { wish = v; localStorage.setItem("darwin wish", v); wishes(); q(".dw-wish .on").focus(); } }); b.setAttribute("role", "radio"); b.setAttribute("aria-checked", v === wish); return b; }));
  const label = m => { const n = window.modelName(m.name ?? m); return n.name; };
  const size = b => `${(b / 1e9).toFixed(1)} GB`, day = d => { const t = new Date(d + "T12:00"); return isNaN(t) ? "" : t.toLocaleDateString("en", { day: "numeric", month: "short" }); };
  const head = (t, p) => { told++; q("#dw-sea header p").classList.remove("swap"); q("#dw-sea h1").textContent = t; q("#dw-sea header p").textContent = p; };
  const say = t => { $("dw-say").textContent = t; };
  const place = () => rows.forEach((o, i) => { o.at = root.clientHeight * .3 + gap() * i + gap() * .1; });

  function cast(list) {
    $("dw-tags").replaceChildren(...list.map(m => make("div", { className: "dw-tag" }, make("b", { textContent: m.title }), make("span", { textContent: m.note }), make("output"))));
    rows = list.map(m => ({ a: 0, to: 0, l: 0, lit: 0, f: 0, fade: 0, go: 1, v: 20, y: 0, at: 0, bits: m.bits }));
    place(); rows.forEach(o => { o.y = o.at; });
    say("");
  }
  const tag = i => $("dw-tags").children[i], note = (i, t) => { q("span", tag(i)).textContent = t; };
  const enter = i => { rows[i].fade = 1; rows[i].lit = 1; tag(i).classList.add("in"); };
  const rise = async (i, v, top, digits) => {
    const o = rows[i], out = q("output", tag(i)), high = u => gap() * .62 * Math.max(.12, Math.min(1, (u - top[0]) / (top[1] - top[0])));
    o.wait = false; o.v = v;
    for (let k = 1; k <= 14; k++) { const u = v * (1 - (1 - k / 14) ** 3); o.to = high(u); out.replaceChildren(u.toFixed(k === 14 ? digits : 0), make("small", { textContent: " tok/s" })); await wait(70); }
  };
  const calmDown = (i, why) => { Object.assign(rows[i], { to: 0, lit: 0, out: true, wait: false }); tag(i).classList.add("out"); if (why) note(i, why); };
  const leave = async () => { show(""); rows.forEach(o => { o.fade = 0; }); await wait(700); };

  // -- the events of the core, shown one after the other: a scene may take longer than the measurement ----
  let queue = [], more = null, result = null, speeds = {};
  const next = async () => { while (!queue.length) await new Promise((ok, no) => { const me = run; more = () => (me === run ? ok() : no("stopped")); }); const e = queue.shift(); if (e.event === "error") throw new Error(e.message); return e; };
  const until = async (name, each) => { for (;;) { const e = await next(); if (e.event === name) return e; if (each) await each(e); } };

  // A friendly word about the hardware: [from this size on, words]. Every line has to be true for the smallest PC it is said to.
  const CARD = [[22, "Wow, what a card! Big models fit in here completely."], [15, "That's a strong card! Most models run right on it."], [11, "Nice card! That takes you a long way."], [7, "A good start. Small models fly on it."], [0, "Small, but every bit of it helps."]];
  const RAM = [[96, "That's huge! Almost nothing is too big for you."], [64, "That's a lot of memory! Even very big models fit."], [32, "Nice, that's plenty of room! 35B models fit in here."], [16, "Solid. There are good models for this size."], [0, "Not much, but small models have become really good."]];
  const CORES = [[24, "Now that's a lot of compute!"], [16, "That's a lot of compute!"], [8, "Good company for the graphics chip."], [0, "Small crew, but it does its job."]];
  const praise = (list, n) => (list.find(([from]) => n >= from) ?? [0, ""])[1];
  /** Memory as it is sold: a PC with 32 GB reports 31, because a part is reserved. */
  const bought = gb => [4, 6, 8, 12, 16, 18, 24, 32, 36, 48, 64, 96, 128, 192, 256].find(n => gb <= n && gb > n * .9) ?? Math.round(gb);

  // Shown while a model is measured. Sources: DEC's PDP-1 manual (4096 words of 18 bits), Intel's page about the 4004.
  const CHIPS = [[/ultra x?\d 3\d\d/i, "Intel calls the process of your processor 18A, for 18 ångström, that is 1.8"], [/i[3579]-1[01]\d00/i, "Intel makes your processor in a process called 14"], [/gtx 16\d\d/i, "Your graphics chip comes from a process called 12"], [/rtx 40\d\d/i, "Your graphics chip comes from a process called 4N, a 5"]];
  const big = n => (n >= 1e9 ? `${+(n / 1e9).toFixed(1)} billion` : n >= 1e6 ? `${+(n / 1e6).toFixed(1)} million` : n.toLocaleString("en"));
  function facts(p) {
    const chip = CHIPS.find(([re]) => re.test(`${p.cpu ?? ""} ${p.gpu ?? ""}`)), ram = pc.ram * 2 ** 30;
    return [
      `In 1960, the PDP-1 came out, the first computer of the company DEC. It had about 9 KB of memory. You have ${big(ram / 9216)} times as much.`,
      chip ? `${chip[1]} nanometers. Intel's first microprocessor from 1971 had lines of 10,000 nanometers.` : "Intel's first microprocessor from 1971 had lines 10,000 nanometers wide.",
      "That first microprocessor, the 4004, had 2,300 transistors. A chip of today has billions.",
      pc.card ? `Your graphics card alone has ${big(pc.card * 2 ** 30 / 9216)} times the memory of a computer from 1960.` : `A model with 35 billion numbers would have filled about ${big(17.5e9 / 9216)} computers from 1960.`];
  }
  let told = 0;
  /** One fact after the other in the line below the title, as long as the scene is the same. */
  function tellFacts(p) {
    const el = q("#dw-sea header p"), me = run, all = facts(p), mine = ++told, tick = () => { if (me !== run || mine !== told) return; el.classList.add("swap"); setTimeout(() => { if (mine !== told) return; el.replaceChildren(make("b", { textContent: "Fun fact " }), all[(tick.n = (tick.n ?? -1) + 1) % all.length]); el.classList.remove("swap"); }, 400); setTimeout(tick, 11000); };
    setTimeout(tick, 5000);
  }

  async function play() {
    const cheer = q("#dw-probe em"), tell = (b, p, wow = "") => { q("#dw-probe b").textContent = b; q("#dw-probe p").textContent = p; cheer.classList.remove("in"); cheer.textContent = wow; if (wow) setTimeout(() => cheer.classList.add("in"), 450); };
    show("probe"); tell("Looking at your hardware", "");
    const p = await until("probe");
    pc = { laptop: p.laptop, cores: p.cores || 8, ram: (p.ram_mb || 0) / 1024, card: (p.vram_mb || 0) / 1024 }; words();
    const vram = Math.round(pc.card), ram = bought(pc.ram);
    if (p.vram_mb) { tell(`${vram} GB on the graphics card`, "Whatever fits in here runs fast", praise(CARD, vram)); goal.chip = 1; await wait(3200); }
    if (ram) { tell(`${ram} GB of memory`, p.vram_mb ? "Bigger, but slower. The rest goes here" : "Shared by the processor and the graphics chip", praise(RAM, ram)); goal.fill = 1; await wait(3200); }
    if (!p.vram_mb && p.gpu) { tell(p.gpu.replace(/\((R|tm)\)/gi, "").replace(/ \(.*/, "").replace(/\s+/g, " "), "This is where the models will run"); goal.chip = 1; await wait(2300); }
    tell(`${pc.cores} processor ${p.fast_cores ? "cores" : "threads"}`, p.fast_cores ? `${p.fast_cores} of them are fast ones` : "They help when the graphics chip is full", praise(CORES, pc.cores)); goal.cores = 1; await wait(3000);
    if (!queue.length) tell("Choosing who may compete", "One version of each model that fits into your memory");
    const field = (await until("models")).list;
    show(""); goal.dive = 1; await wait(1100);
    await race(field, p);
    goal.gauge = 0; await leave();
    const seen = await until("versions"); compared = !!seen.list?.some(v => v.quant === seen.have); await builds(seen);
    const t = await until("tuning");
    p.vram_mb && t.size / 2 ** 30 * 1.05 + 1.5 > pc.card ? await share(t) : (await room(t), await settings(t));
    result ??= await until("result");
    await leave(); Object.assign(goal, { claw: 1, tanks: 0, over: 0 }); $("dw-split").hidden = true; await wait(900);
    finish();
  }

  async function race(field, p) {
    const n = field.length, NUM = ["No", "One", "Two", "Three", "Four", "Five", "Six"][n] ?? n;
    head(`${NUM} model${n === 1 ? "" : "s"}, one ${pc.laptop ? "laptop" : "PC"}`, "Higher wave, faster boat: that model writes faster.");
    cast(field.map(m => ({ title: label(m), note: size(m.size) }))); show("sea"); goal.gauge = 1; tellFacts(p); await wait(600);
    const top = [0, 45], first = {};
    const at = name => field.findIndex(m => m.name === name);
    const w = await until("winner", async e => {
      const i = at(e.name);
      if (e.event === "measure") { enter(i); rows[i].wait = true; q("output", tag(i)).replaceChildren(make("small", { textContent: "measuring" })); await wait(350); }
      if (e.event === "measured") {
        if (e.tps) { speeds[e.name] = e.tps; if (e.on) note(i, `${size(field[i].size)}, measured ${day(e.on)}`); if (e.tps > top[1]) { for (const j in first) rows[j].to *= top[1] / e.tps; top[1] = e.tps; } first[i] = 1; await rise(i, e.tps, top, 0); rows[i].lit = .35; }
        else { q("output", tag(i)).textContent = ""; calmDown(i, e.error); }
        await wait(300);
      }
    });
    await wait(700);
    for (const [i, m] of field.entries()) if (m.name !== w.name && w.reasons[m.name]) { calmDown(i, w.reasons[m.name]); await wait(800); }
    const i = at(w.name); rows[i].lit = 1; tag(i).classList.add("win"); note(i, w.reasons[w.name]); await wait(2400);
  }

  /** One memory for everything: does the model leave room for the rest? */
  async function room(t) {
    const m = t.memory, g = 1024; if (!m?.total_mb) return;
    plan = { total: m.total_mb / g, name: label(t) }; const free = (m.total_mb - m.others_mb - m.model_mb - m.chat_mb) / g;
    head("Does it fit your memory?", `Your ${pc.laptop ? "laptop" : "PC"} has ${bought(plan.total)} GB for everything: programs, the model and your chat.`);
    rows = []; $("dw-tags").replaceChildren(); Object.assign(s, { m0: 0, m1: 0, m2: 0 }); Object.assign(goal, { pool: 1, gauge: 0, m0: 0, m1: 0, m2: 0 }); show("sea"); await wait(700);
    goal.m0 = m.others_mb / g; say("Your other programs are already in there."); await wait(2300);
    goal.m1 = m.model_mb / g; say(m.disk_mb > 100 ? `Now the model. Another ${(m.disk_mb / g).toFixed(0)} GB of it stay on the disk and are read only when needed.` : "Now the model."); await wait(3000);
    goal.m2 = m.chat_mb / g; say(`And room for your chat and the files it reads${m.measured ? "" : ", estimated"}.`); await wait(2300);
    say(free > 4 ? `${free.toFixed(0)} GB stay free. You can keep working beside it.` : free > 0 ? "It fits, but it gets tight. Close large programs before you use it." : "Not right now: other programs take too much. Close some before you use it."); await wait(3600);
    goal.pool = 0; await leave(); say("");
  }

  const LOSS = { none: "as good as the original", small: "loses very little", clear: "loses quality you can notice", heavy: "loses a lot" };
  /** Same model, other precision. Five are enough to understand it: yours, the better one, and their neighbours. */
  async function builds(e) {
    if (e.error || e.list.length < 2) { if (e.error) window.toast?.(e.error); return; }
    const all = [...e.list].sort((a, b) => a.size - b.size), best = e.better ?? e.have, k = all.findIndex(v => v.quant === best);
    const big = all.find((v, i) => i > k && !v.fits), low = all.filter((v, i) => i < k);
    const some = new Set([low[0], low[Math.floor(low.length / 2)], all.find(v => v.quant === e.have), all[k], big].filter(Boolean)), list = all.filter(v => some.has(v));
    head("How precise should it be?", "The same model comes in many sizes. Fewer bits save memory, but the wave gets coarse.");
    cast(list.map(v => ({ title: v.quant.replace(/^UD-/, ""), note: `${size(v.size)}, ${LOSS[v.grade]}`, bits: v.bits }))); show("sea"); await wait(600);
    for (const [i, v] of list.entries()) { enter(i); rows[i].to = gap() * .6; q("output", tag(i)).replaceChildren(v.bits.toFixed(1), make("small", { textContent: " bits" })); await wait(650); rows[i].lit = .4; }
    await wait(1500);
    for (const [i, v] of list.entries()) if (v.quant !== best) { calmDown(i, v.fits ? "" : `${size(v.size)}, too big for your memory`); await wait(450); }
    const i = list.findIndex(v => v.quant === best); rows[i].lit = 1; tag(i).classList.add("win"); note(i, `${size(list[i].size)}, ${e.better ? "worth a download" : "you already have it"}`);
    head("How precise should it be?", e.why); await wait(4200); await leave();
  }

  const trialName = (t, first) => t === first ? ["As it comes", "llama.cpp decides"] : t.threads ? [`${t.threads} processor threads`, "for the part in main memory"] : t.kv !== "f16" ? ["Smaller short-term memory", "room for longer chats"]
    : t.load_mode !== first.load_mode ? [t.load_mode === "none" ? "Model fully in memory" : "Model read from disk", t.load_mode === "none" ? "nothing is read from disk" : "loads parts when needed"]
    : t.ncmoe ? [`${t.ncmoe} layer${t.ncmoe > 1 ? "s" : ""} on the processor`, "saves graphics memory"] : [`Graphics limit ${t.heap_percent} %`, "more memory for the graphics chip"];
  const readTrials = async each => { const got = []; result = await until("result", async e => { if (e.event !== "trial") return; if (e.done) got.push(e); await each?.(e, got); }); return got; };

  async function settings(t) {
    head("Now its best settings", t.on ? `Measured on ${day(t.on)}. The time is for one step of real work: reading a few files and answering.` : "Same model, other settings. This is measured now and takes a minute or two.");
    cast([]); $("dw-tags").replaceChildren(); show("sea"); say(t.on ? "" : "Measuring the first one");
    const got = (await readTrials(async (e, all) => { if (!e.done) say(`Measuring setting ${all.length + 1}`); })).filter(v => v.ok && v.turn_s);
    if (!got.length) return leave();
    const first = got[0], best = got.reduce((a, b) => (b.turn_s < a.turn_s ? b : a)), list = [...new Set([first, best, ...got])].slice(0, 5).sort((a, b) => got.indexOf(a) - got.indexOf(b));
    cast(list.map(v => { const [title, n] = trialName(v, first); return { title, note: n }; }));
    const lo = Math.min(...list.map(v => v.turn_s)), hi = Math.max(...list.map(v => v.turn_s));
    for (const [i, v] of list.entries()) { enter(i); rows[i].v = v.tg_tps || 20; rows[i].to = gap() * .62 * (hi - lo < .01 ? .8 : mix(.25, 1, (hi - v.turn_s) / (hi - lo))); q("output", tag(i)).replaceChildren(v.turn_s.toFixed(1), make("small", { textContent: " s" })); await wait(650); rows[i].lit = .35; }
    await wait(900);
    for (const [i, v] of list.entries()) if (v !== best) { calmDown(i); await wait(400); }
    const i = list.indexOf(best); rows[i].lit = 1; tag(i).classList.add("win");
    const gain = first.turn_s / best.turn_s - 1; say(gain < .02 ? "Your settings were already as good as it gets." : `${Math.round(gain * 100)} percent faster than before.${hi / lo < 1.15 ? " The differences are small, so the waves are magnified." : ""}`);
    await wait(3200);
  }

  /** Graphics card with its own memory: the part of the model on the card decides the speed. */
  async function share(t) {
    const all = t.size / 1e9; pc = { ...pc, card: pc.card * 1.0737, ram: pc.ram * 1.0737 }; // same unit as the file sizes
    head("Where should the model live?", `${label(t)} has ${all.toFixed(1)} GB. The graphics card is fast but small, the main memory is big but slower.`);
    q("#dw-card span").textContent = `${(pc.card / 1.0737).toFixed(0)} GB, fast`; q("#dw-ram span").textContent = `${(pc.ram / 1.0737).toFixed(0)} GB, slower`;
    rows = []; $("dw-tags").replaceChildren(); $("dw-split").hidden = false; show("sea"); Object.assign(goal, { tanks: 1, card: all, ram: 0, over: 1 }); say("All on the card? It does not fit."); await wait(3000);
    goal.over = 0;
    let shown = 0;
    const got = (await readTrials(async (e, list) => {
      if (e.card == null) return;
      goal.card = e.card / 1e9; goal.ram = e.rest / 1e9;
      if (!e.done) return say(`Trying setting ${list.length + 1}`);
      shown++; say(e.ok ? `Split ${shown}: ${e.tg_tps.toFixed(1)} tokens per second, reads files at ${Math.round(e.pp_tps)}.` : `Split ${shown} did not fit.`); await wait(t.on ? 1100 : 700);
    })).filter(v => v.ok && v.turn_s);
    if (!got.length) return;
    const best = got.reduce((a, b) => (b.turn_s < a.turn_s ? b : a)); goal.card = best.card / 1e9; goal.ram = best.rest / 1e9;
    const gain = Math.round((got[0].turn_s / best.turn_s - 1) * 100);
    say(`About ${goal.card.toFixed(1)} GB on the card, the rest in main memory.${gain > 1 ? ` ${gain} percent faster than without Darwin.` : ""} Your chat still has room.`); await wait(4500);
  }

  // -- the end ----------------------------------------------------------------------------------
  const fact = (b, t) => make("div", {}, make("b", { textContent: b }), make("span", { textContent: t }));
  const build = v => v.quant.replace(/^UD-/, "");
  let compared = false; // the other versions of the winner could be looked up
  function finish() {
    const r = result, gain = r.first_turn && r.turn ? Math.round((r.first_turn / r.turn - 1) * 100) : 0;
    q("#dw-end h1").textContent = `${label(r)} fits your ${pc.laptop ? "laptop" : "PC"} best`;
    q(".dw-facts").replaceChildren(fact(`${Math.round(r.tps)} tok/s`, r.tps > 12 ? "faster than you can read" : "about as fast as you read"), r.card ? fact(size(r.card), "on the graphics card") : fact(r.uses_mb ? `${(r.uses_mb / 1024).toFixed(1)} GB` : size(r.size), "of memory"));
    const b = r.better;
    if (r.quant) q(".dw-facts").prepend(fact(build(r), b ? "the version you have now" : compared ? "the right version for this PC" : "the version you have"));
    $("dw-why").replaceChildren(b ? `The best version for this PC is ${build(b)}, ${size(b.size)}. ${b.size > r.size ? "It keeps more of the original quality." : "It takes less memory."}` : `${gain > 1 ? `Its new settings make it ${gain} percent faster. ` : ""}Speed and memory are measured on this device, the order of strength comes from our own tests.`);
    if (b) $("dw-why").append(" ", make("button", { type: "button", className: "text", textContent: "Download it", onclick: e => { e.target.disabled = true; window.pullModel(b, r.repo); } }));
    const o = r.other; $("dw-more").hidden = !o; $("dw-see").hidden = !rival();
    if (o) $("dw-more").textContent = `Need the memory for other things? ${label(o)} takes ${size(o.size)} and runs at ${Math.round(o.tps)} tok/s, but it can do less.`;
    show("end"); $("dw-use").focus({ preventScroll: true });
  }
  /** The model whose speed differs most from the winner. */
  const rival = () => Object.entries(speeds).filter(([n]) => n !== result.name).map(([name, tps]) => ({ name, tps, d: Math.abs(Math.log(tps / result.tps)) })).filter(m => m.d > .15).sort((a, b) => b.d - a.d)[0];
  // Words as plain blocks: the models would not write the same answer, so this part shows the speed only.
  const WORDS = Array.from({ length: 78 }, (_, i) => 2 + (i * 7 + (i * i) % 5) % 8);
  /** How good both are: tasks that both had to solve, else their place in the 3D test. Never a guess. */
  function proof(names) {
    const [a, b] = names.map(n => result.quality?.[n] ?? {}), both = Object.keys(a.tasks ?? {}).filter(k => k in (b.tasks ?? {}));
    if (both.length >= 8) return { what: `Tasks solved in our tests, the same ${both.length} for both`, rows: [a, b].map(m => { const n = both.filter(k => m.tasks[k]).length; return { share: n / both.length, dots: both.length, on: n, text: `${n} of ${both.length}` }; }) };
    if (a.place && b.place) return { what: "Rank in our 3D building test", rows: [a, b].map(m => ({ share: 1 - (m.place - 1) / m.of, dots: m.of, on: m.of - m.place + 1, text: `${nth(m.place)} of ${m.of} models` })) };
    return null;
  }
  const nth = n => n + (n % 100 > 10 && n % 100 < 14 ? "th" : ["th", "st", "nd", "rd"][n % 10] ?? "th");
  let feeling = 0;
  function feel() {
    show("feel"); const me = ++feeling, t0 = performance.now(), pair = [rival(), result], good = proof(pair.map(m => m.name));
    const total = WORDS.reduce((a, n) => a + n, 0) / 4; // about four letters are one token
    const panes = pair.map((m, i) => {
      const words = WORDS.map(n => { const w = make("i"); w.style.width = `${n * 7}px`; return w; }), side = make("span"), score = make("div", { className: "dw-score" });
      const g = good?.rows[i];
      score.append(make("small", { textContent: good ? good.what : "How good it is: not tested by us with the same tasks" }));
      if (g) score.append(make("div", { className: "dw-dots" }, ...Array.from({ length: g.dots }, (_, k) => { const d = make("i", { className: k < g.on ? "on" : "" }); d.style.transitionDelay = `${k * 35}ms`; return d; })), make("b", { textContent: g.text }));
      const p = make("div", { className: "dw-pane" + (m === result ? " pick" : "") }, make("header", {}, make("b", { textContent: label(m) }), ...(m === result ? [make("em", { textContent: "Darwin's choice" })] : []), side), make("div", { className: "dw-words" }, ...words), score);
      return { p, words, side, score, v: m.tps };
    });
    q(".dw-pair").replaceChildren(...panes.map(a => a.p));
    const better = good && good.rows[1].share > good.rows[0].share, faster = pair[0].tps > pair[1].tps;
    q("#dw-feel > p").textContent = faster && better ? `${label(pair[0])} writes faster. ${label(pair[1])} gets more right, so you ask again less often.` : faster ? "Faster does not mean better: the blocks show the speed, not the answer." : `${label(pair[1])} is faster${better ? " and gets more right" : ""}.`;
    (function go() {
      if (me !== feeling || on !== "feel") return;
      const sec = (performance.now() - t0) / 1000; let open = false;
      for (const a of panes) {
        let left = sec * a.v * 4, n = 0; while (n < WORDS.length && left >= WORDS[n]) left -= WORDS[n++];
        for (let k = a.shown ?? 0; k < n; k++) a.words[k].className = "on"; a.shown = n;
        const end = n >= WORDS.length; a.side.textContent = end ? `${(total / a.v).toFixed(1)} s` : `${Math.round(a.v)} tok/s`; open ||= !end;
      }
      if (open) requestAnimationFrame(go); else setTimeout(() => { if (me === feeling) panes.forEach(a => a.score.classList.add("in")); }, 350);
    })();
  }

  // -- start and stop -----------------------------------------------------------------------------
  function reset() {
    run++; more?.(); more = null; feeling++; rows.forEach(o => { o.fade = 0; }); $("dw-split").hidden = true; $("dw-tags").replaceChildren(); say("");
    Object.assign(goal, { dive: 0, fill: 0, chip: 0, cores: 0, claw: 0, tanks: 0, over: 0, gauge: 0, pool: 0 }); show("start");
  }
  const stop = () => { invoke("bench_cancel", { job: "darwin" }).catch(() => {}); reset(); };
  async function go() {
    run++; queue = []; result = null; speeds = {}; const me = run;
    const push = e => { if (me !== run) return; queue.push(e); more?.(); };
    const started = await window.measureJob("darwin", "Darwin", ["darwin", "--json", "--wish", wish], ({ json }) => { if (json?.event === "memory") { if (me === run) { live = { total: json.total_mb / 1024, cpu: json.cpu?.length === 1 ? Array(Math.min(32, pc.cores)).fill(json.cpu[0]) : (json.cpu ?? []).slice(0, 32) }; goal.live = json.used_mb / 1024; if (!s.gauge) s.live = goal.live; } } else if (json) { push(json); window.jobText("darwin", json); } },
      ({ code, cancelled }) => { if (!cancelled && code) push({ event: "error", message: "Darwin stopped unexpectedly. Try it again." }); });
    if (!started || me !== run) return;
    try { await play(); } catch (e) { if (e !== "stopped") { reset(); window.toast?.(e.message, true); } }
  }
  $("dw-go").onclick = go; $("dw-stop").onclick = stop; $("dw-again").onclick = reset; $("dw-see").onclick = feel; $("dw-replay").onclick = feel; $("dw-back").onclick = () => { feeling++; show("end"); };
  $("dw-use").onclick = async () => {
    try { await invoke("bench_json", { args: ["darwin", "--json", "--use", result.name] }); window.volta.prefer(result.name); window.show("volta"); window.toast?.(`Volta now uses ${label(result)}.`); }
    catch (e) { window.toast?.(String(e), true); }
  };
  new ResizeObserver(place).observe(root);
  wishes(); words(); show("start");
  return { enter(kind) { if (kind != null && on === "start") { pc.laptop = kind; words(); } if (!alive) { alive = true; last = performance.now(); requestAnimationFrame(loop); } } };
})();
