// Hokusai app UI. Every action calls the `bench` CLI through the Rust shell.
"use strict";

const T = window.__TAURI__;
const invoke = T.core.invoke;
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

const TIERS = {
  XS: "Runs on any PC",
  S: "For PCs with 8–16 GB RAM",
  M: "For PCs with 16 GB RAM",
  L: "For PCs with 32 GB RAM",
  XL: "For 64 GB RAM or a large GPU",
  work: "The strongest one in our tests, for Volta and Euler (not part of the PC score)",
  jury: "Picture jury: rates drawings after a run (an estimate, not part of the PC score)",
};
const FIT = { ok: "Yes", tight: "Tight", too_big: "Too big", unknown: "Unknown" };

const state = { score: undefined, profile: null, reference: null, token: null, jobs: {}, hfResults: [], hfQuery: "", hfRepo: null, hfLoaded: false };

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const mb = bytes => Math.round(bytes / 2 ** 20);
const gb = bytes => (bytes / 2 ** 30).toFixed(1) + " GB";
const mbs = bytes => (bytes / 2 ** 20).toFixed(1) + " MB/s";
const badge = (cls, text, title = "") => `<span class="badge ${esc(cls)}" ${title ? `title="${esc(title)}"` : ""}>${esc(text)}</span>`;

function fitBadge(fit) {
  const need = (fit.need_mb / 1024).toFixed(0), have = fit.ram_mb ? (fit.ram_mb / 1024).toFixed(0) : "?";
  const tip = {
    ok: `Needs about ${need} GB RAM, you have ${have} GB.`,
    tight: `Needs about ${need} GB RAM, you have ${have} GB. It may run, but slowly.`,
    too_big: `Needs about ${need} GB RAM, you have ${have} GB.`,
    unknown: "Could not read the RAM size of this PC.",
  }[fit.level];
  return badge(fit.level, FIT[fit.level], tip);
}

let toastTimer;
function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (err ? " err" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), err ? 7000 : 3500);
}

window.toast = toast;
window.show = show;
// What the memory keeper of the core (keeper.py) has to say, for Volta and Euler.
window.lowMemory = e => `Memory is nearly full (${(e.free_mb / 1024).toFixed(1)} GB free), so everything gets slow.` + (e.apps?.length ? ` Largest programs: ${e.apps.map(a => `${a.name} ${(a.mb / 1024).toFixed(1)} GB`).join(", ")}.` : "");
window.leftMemory = why => (why === "low" ? "Other programs needed the memory, so the model was unloaded." : "The model was not used for a while and was unloaded.") + " Your next order loads it again.";
const bench = args => invoke("bench_json", { args });

// -- Navigation ----------------------------------------------------------------------------
function show(page) {
  $$(".nav").forEach(b => b.classList.toggle("active", b.dataset.page === page));
  $$(".page").forEach(p => p.classList.toggle("active", p.id === "page-" + page));
  if (page === "models" && !state.reference) loadReference();
  if (page === "gallery" || page === "ranking") loadGallery();
  if (page === "run") renderRunModels();
  if (page === "euler") window.euler.enter();
  if (page === "volta") window.volta.enter();
  if (page === "plugins") window.plugins.enter();
  if (page === "darwin") window.darwin.enter(state.profile ? !!state.profile.power?.battery : null);
}
$$(".nav").forEach(b => b.addEventListener("click", () => show(b.dataset.page)));
document.addEventListener("click", e => {
  const a = e.target.closest("[data-goto]");
  if (a) { e.preventDefault(); show(a.dataset.goto); }
});
$$("#page-models .tab").forEach(b => b.addEventListener("click", () => {
  $$("#page-models .tab").forEach(x => x.classList.toggle("active", x === b));
  $$(".tabpage").forEach(p => p.classList.toggle("active", p.id === "tab-" + b.dataset.tab));
  if (b.dataset.tab === "hf" && !state.hfLoaded) searchHF("");
}));

// -- Memory (RAM / VRAM) -------------------------------------------------------------------
const gbm = mb => (mb == null ? "?" : (mb / 1024).toFixed(1) + " GB");

// -- Waiting: progress bar with quotes ----------------------------------------------------------
// Only quotes with a known source (book, essay, letter, show). Translations from German/Japanese.
const QUOTES = [
  ["We can only see a short distance ahead, but we can see plenty there that needs to be done.", "Alan Turing, 1950"],
  ["Machines take me by surprise with great frequency.", "Alan Turing, 1950"],
  ["Instead of trying to produce a programme to simulate the adult mind, why not rather try to produce one which simulates the child's?", "Alan Turing, 1950"],
  ["The Analytical Engine has no pretensions whatever to originate anything. It can do whatever we know how to order it to perform.", "Ada Lovelace, 1843"],
  ["The question of whether a computer can think is no more interesting than the question of whether a submarine can swim.", "Edsger W. Dijkstra, 1984"],
  ["The best way to predict the future is to invent it.", "Alan Kay, 1971"],
  ["From the age of six I had a mania for drawing the shapes of things.", "Katsushika Hokusai, 1834"],
  ["Until the age of seventy, nothing I drew was worthy of notice.", "Katsushika Hokusai, 1834"],
  ["Art does not reproduce the visible; rather, it makes visible.", "Paul Klee, 1920"],
  ["I am always doing what I can't do yet, in order to learn how to do it.", "Vincent van Gogh, 1885"],
  ["We don't make mistakes, just happy accidents.", "Bob Ross, The Joy of Painting"],
];
const TIPS = [
  "Only one model is loaded at a time, so even big models get the whole memory.",
  "Every finished task is saved right away. If you stop, you lose nothing.",
  "The picture jury runs last, after all models are unloaded.",
  "Plugged in and nothing else running: that gives the fairest numbers.",
];
let quoteIx = Math.floor(Math.random() * QUOTES.length);
function quoteHTML() {
  const [q, who] = QUOTES[quoteIx % QUOTES.length];
  return `<blockquote class="quote"><p>“${esc(q)}”</p><cite>${esc(who)}</cite></blockquote>`;
}
setInterval(() => {
  quoteIx++;
  for (const el of $$(".wait .quote")) el.outerHTML = quoteHTML();
}, 14000);

/** Big progress box. pct: 0–100 or null (unknown, animated). */
function waitHTML(title, pct, detail, extra = "") {
  const bar = pct == null ? `<div class="bar big busy"><i></i></div>`
    : `<div class="bar big"><i style="width:${Math.max(2, Math.min(100, pct)).toFixed(1)}%"></i></div>`;
  return `<div class="wait">
    <div class="wait-head"><strong>${title}</strong>${pct != null ? `<span class="pct">${Math.round(pct)} %</span>` : ""}</div>
    ${bar}<div class="muted small">${detail || ""}</div>${extra}
    ${quoteHTML()}
    <div class="tip muted small">Tip: ${esc(TIPS[quoteIx % TIPS.length])}</div></div>`;
}
const fmtTime = s => s < 60 ? `${Math.max(1, Math.round(s))} s` : `${Math.round(s / 60)} min`;
/** Time left, only as exact as an estimate can be. */
const fmtLeft = s => { const m = s / 60; return m < 1.5 ? "about a minute left" : m < 10 ? `about ${Math.round(m)} min left` : m < 90 ? `about ${Math.round(m / 5) * 5} min left` : `about ${(Math.round(m / 30) / 2).toString()} hours left`; };

/** Loading looks like what is coming. */
const skeleton = n => `<div class="cards">${`<div class="mcard"><i class="sk mtile"></i><div><i class="sk w80"></i><i class="sk w40"></i></div></div>`.repeat(n)}</div>`;

// Every model family keeps its colour, taken from woodblock pigments. The tile says how large the model is.
const FAMILY = [[/qwen/i, "#1f5f8b"], [/gemma/i, "#b8452f"], [/gpt/i, "#3d6b4f"], [/lfm/i, "#8a5a1c"], [/nemotron/i, "#567a1f"], [/glm/i, "#5a5f8f"], [/phi/i, "#95405f"], [/granite/i, "#4e6470"], [/llama/i, "#7a5138"], [/mistral|ministral/i, "#a8621a"]];
const EYE = `<svg class="eye" viewBox="0 0 24 24" role="img" aria-label="Sees images"><title>Sees images</title><path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12Z"/><circle cx="12" cy="12" r="2.8"/></svg>`;
// Who made the model. Only names that are certain: "dolphin" is not Phi, "tinyllama" is not from Meta.
const MAKER = [[/deepseek/i, "deepseek-ai", "DeepSeek"], [/nemotron/i, "nvidia", "NVIDIA"], [/qwen/i, "Qwen", "Qwen"], [/gemma/i, "google", "Google"], [/gpt-?oss/i, "openai", "OpenAI"], [/(^|[-_/])lfm/i, "LiquidAI", "Liquid AI"], [/(^|[-_/])glm/i, "zai-org", "Z.ai"], [/(^|[-_/])phi/i, "microsoft", "Microsoft"], [/(^|[-_/])granite/i, "ibm-granite", "IBM"], [/(^|[-_/])(meta-)?llama/i, "meta-llama", "Meta"], [/(^|[-_/])(mistral|ministral|magistral|devstral)/i, "mistralai", "Mistral AI"]];
let logos = {}, logosAsked = false;
/** Pictures already on this PC, or with fetch the missing ones from Hugging Face. Only where HF is used anyway. */
async function loadLogos(fetch = false) {
  if (fetch && logosAsked) return;
  logosAsked ||= fetch;
  try {
    const [res] = await bench(["models", "--json", "logos", ...(fetch ? ["--fetch"] : [])]);
    if (!res?.logos || Object.keys(res.logos).length <= Object.keys(logos).length) return;
    logos = res.logos;
    renderFits();
    if (state.reference) rerenderModels();
    if (state.runs) renderBoard();
  } catch { /* the coloured tiles stay */ }
}
function logoOf(id) {
  const maker = MAKER.find(x => x[0].test(id));
  return maker && logos[maker[1]] ? `<img src="${logos[maker[1]]}" alt="${maker[2]}" title="${maker[2]}">` : "";
}
const familyColor = id => FAMILY.find(f => f[0].test(id))?.[1] || "#66707a";
function modelTile(m) {
  const b = +(m.id.match(/(\d+(?:\.\d+)?)b(?![a-z])/i)?.[1] || (m.params || 0) / 1e9);
  const size = b ? `${b >= 10 ? Math.round(b) : +b.toFixed(1)}<small>B</small>` : "", logo = logoOf(m.id);
  return logo ? `<span class="mtile logo">${logo}${size ? `<i>${size}</i>` : ""}</span>` : `<span class="mtile" style="--c:${familyColor(m.id)}">${size || "?"}</span>`;
}
/** m: {id, size, params, quant, sees, tps}. foot: buttons or progress. */
function modelCard(m, { foot = "", dim = false, title = "" } = {}) {
  const name = m.id.replace(/^jury-/, "").replace(/[-_](it|ud|instruct)(?=[-_]|$)/gi, "").replace(/[-_](i?q\d\w*|\d+gb)$/i, "");
  const quant = m.quant || (m.id.match(/i?q\d\w*$/i)?.[0] || "").toUpperCase();
  return `<div class="mcard${dim ? " dim" : ""}" title="${esc(title || m.id)}">${modelTile(m)}
    <div><b>${esc(name)}${m.sees ? EYE : ""}</b><span>${gb(m.size)}${quant ? " · " + esc(quant) : ""}${m.tps ? ` · <em>${Math.round(m.tps)} tok/s</em>` : ""}</span></div>
    ${foot ? `<div class="foot">${foot}</div>` : ""}</div>`;
}
const localCard = m => ({ id: m.name, size: m.file_size, params: m.params, quant: m.quant, sees: !!m.mmproj, tps: state.score?.models?.[m.name]?.answer_tps });

// -- My PC ---------------------------------------------------------------------------------
async function loadProfile() {
  $("#pc-hero").innerHTML = `<div class="hero-pc"><div><i class="sk w60 tall"></i><i class="sk w80"></i><i class="sk w40 huge"></i></div><div class="sea sk"></div></div>`;
  $("#pc-models").innerHTML = skeleton(6);
  $("#score-body").innerHTML = `<i class="sk w40 huge"></i>`;
  try {
    const [res] = await bench(["detect", "--json", "-"]);
    state.profile = res.profile;
    renderProfile();
    renderRunModels();
    if (state.score === undefined) loadScore();
  } catch (e) {
    $("#pc-hero").innerHTML = `<div class="muted">${esc(e)}</div>`;
  }
}

/** "Intel(R) Core(TM) Ultra 7 255U" → "Core Ultra 7 255U": the brand marks say nothing. */
const plain = s => String(s || "").replace(/\((R|TM|C)\)/gi, "").replace(/^(Intel|AMD|NVIDIA)\s+(?=\S+\s)/i, "").replace(/\s*\([A-Z]{2,5}\)$/, "")
  .replace(/\s+(CPU )?@.*$|\s+with .*Graphics$/i, "").replace(/\s+/g, " ").trim();

function renderProfile() {
  const p = state.profile, hw = p.hardware, pw = p.power, ll = p.llama_cpp, mem = memoryOf(p);
  const gpu = ll?.devices?.[0]?.name || p.memory?.gpus?.[0]?.name || osGpu(hw);
  const line = [plain(hw.cpu), plain(gpu), mem.own ? `${gbm(mem.ram)} RAM, ${gbm(mem.total)} VRAM` : `${gbm(mem.ram)} RAM`].filter(Boolean);
  // Only what needs a hand is shown. Everything fine: no pills, no text.
  const todo = [];
  if (!ll || state.jobs.llama) todo.push(`<div class="todo"><b>${ll ? "AI engine" : "AI engine missing"}</b>${llamaAction(ll)}</div>`);
  if (pw.on_ac_power === false) todo.push(`<div class="todo"><b>On battery</b><span>Plug in before you measure.</span></div>`);
  $("#pc-hero").innerHTML = `<div class="hero-pc"><div><h1>${esc(hw.device_model || plain(hw.cpu) || "My PC")}</h1>
      <p class="lead" title="${esc(ll ? `llama.cpp ${ll.version || ""} · ${ll.backend}${ll.managed ? "" : " · your own build"}` : "")}">${line.map(esc).join("<br>")}</p>
      ${mem.room ? `<div class="free"><b>${(mem.room / 1024).toFixed(0)}<small>GB</small></b><span${mem.own ? ` title="Graphics card and main memory together. What does not fit on the card runs from main memory, more slowly."` : ""}>free for models</span></div>` : ""}
      <button id="pc-refresh" class="link small">Scan again</button></div>
    <canvas class="sea" role="img" aria-label="${mem.free ? Math.round(100 - 100 * mem.free / mem.total) + " percent of the memory is in use" : "Sea"}" title="The water shows how much memory is in use"></canvas></div>${todo.join("")}`;
  window.sea($("#pc-hero canvas"), mem.free ? 1 - mem.free / mem.total : .3);
  renderFits();
}

/** The memory that decides which model fits: graphics memory if the card has its own, else RAM. */
function memoryOf(p) {
  const m = p.memory || {}, g = m.gpus?.[0], own = !m.unified && g?.vram_total_mb;
  return { own, ram: m.ram_total_mb, total: own ? g.vram_total_mb : m.ram_total_mb, free: own ? g.vram_free_mb : m.ram_available_mb,
    room: own ? (g.vram_free_mb ?? g.vram_total_mb) + (m.ram_available_mb || 0) : m.ram_available_mb }; // a model too big for the card runs from both
}

/** The six largest models that run right now, then those that need more free memory. */
function renderFits() {
  const p = state.profile, box = $("#pc-models");
  if (!p) return;
  const mem = memoryOf(p), all = p.models || [], fits = m => !mem.room || m.file_size / 2 ** 20 < mem.room;
  renderFirst();
  $("#pc-all").textContent = all.length > 6 ? `All ${all.length}` : "";
  if (!all.length) { box.innerHTML = `<div class="empty"><b>No models yet</b><button class="primary" data-goto="models">Get models</button></div>`; return; }
  const list = [...all].sort((a, b) => fits(b) - fits(a) || b.file_size - a.file_size).slice(0, 6);
  box.innerHTML = `<div class="cards">${list.map(m => modelCard(localCard(m), { dim: !fits(m), title: fits(m) ? m.name : `${m.name}: close other apps first` })).join("")}</div>`;
}

function osGpu(hw) {
  const g = (hw.gpus_sysfs || []).find(x => x.name || x.vendor);
  return g ? (g.name || `${g.vendor} graphics`) : "";
}

function llamaAction(ll) {
  const job = state.jobs["llama"];
  if (job) return progressCell(job);
  return ll ? "" : llamaButton(ll);
}
function llamaButton(ll) {
  const why = ll ? "Same engine as every other PC, so results compare fairly."
    : "Needed to run models. About 40 MB, uses your graphics card through Vulkan (Metal on Mac).";
  return `<button id="llama-install" class="small ${ll ? "" : "primary"}" title="${esc(why)}">${ll ? "Use standard engine" : "Install engine"}</button>`;
}
$("#pc-hero").addEventListener("click", e => {
  if (e.target.closest("#pc-refresh")) return loadProfile();
  if (!e.target.closest("#llama-install")) return;
  installEngine();
});
/** done(ok): what comes after the installation. */
function installEngine(done) {
  if (busy("run") || busy("score")) return toast("Wait until the measurement is done.", true);
  startJob("llama", "AI engine", ["llama", "--json", "install"], ({ json }) => {
    const j = state.jobs.llama;
    if (!json || !j) return;
    if (json.event === "start") { j.total = json.size; j.text = `${mb(json.size)} MB · starting`; }
    if (json.event === "progress") { j.done = json.done; j.total = json.total; j.text = `${mb(json.done)} of ${mb(json.total)} MB`; }
    if (json.event === "unpack") j.text = "unpacking …";
    if (json.event === "error") j.error = (json.source ? json.source + ": " : "") + json.message;
    renderJobs(); renderProfile();
  }, ({ code }, j) => {
    if (code === 0) { if (!done) toast("AI engine installed."); loadProfile(); }
    else { toast(j?.error || "Install failed.", true); renderProfile(); }
    done?.(code === 0);
  });
  renderProfile();
}

// -- First start: no model on this PC yet. One button gets the engine and a model that fits, then Volta is ready.
const first = { models: null, pick: 0, step: "", got: "" };
async function askFirst() {
  first.models = [];
  try { first.models = (await bench(["models", "--json", "starter"])).find(l => l.event === "starter")?.models || []; } catch { /* the list of all models still works */ }
  first.asked = true;
  renderFirst();
}
function renderFirst() {
  const p = state.profile, box = $("#pc-first");
  if (!p) return;
  const none = !(p.models || []).length, on = none || !!first.step;
  box.hidden = !on;
  $("#page-pc").classList.toggle("first", on);
  if (!on) return;
  if (!first.models) askFirst();
  const m = first.models?.[first.pick], job = state.jobs.llama || state.jobs[pullJob("first")];
  let html;
  if (first.step === "done") html = `<h2>${esc(first.got)} is ready</h2><p>Give Volta a folder and say what you want to have done.</p><div class="row"><button class="primary big" data-goto="volta">Open Volta</button><button data-goto="darwin">Find the best settings</button></div>`;
  else if (first.step) html = `<h2>Getting ${esc(m.name)}</h2><p>${first.step === "engine" ? "First the AI engine, a small download." : "This takes a while. If you stop or close Hokusai, the next try goes on from there."}</p>${job ? `<div class="row">${progressCell(job)}${first.step === "model" ? cancelBtn(pullJob("first")) : ""}</div>` : ""}`;
  else if (!first.asked) html = `<i class="sk w40 tall"></i><i class="sk w80"></i>`;
  else if (!m) html = `<h2>Get your first model</h2><p>None of our suggestions fits the free memory and disk space of this PC. Smaller ones are in the list.</p><div class="row"><button class="primary big" data-goto="models">See all models</button></div>`;
  else html = `<h2>Get your first model</h2><p>These fit your PC. The model stays here and works without internet.</p>
    <div class="cards" role="radiogroup" aria-label="Model">${first.models.map((x, i) => `<button type="button" role="radio" aria-checked="${i === first.pick}" data-first="${i}" class="mcard${i === first.pick ? " on" : ""}">${modelTile(x)}<div><b>${esc(x.name)}</b><span>${gb(x.size)} · ${i || first.models.length === 1 ? "Smaller download" : "Strongest on this PC"}</span></div></button>`).join("")}</div>
    <div class="row"><button class="primary big" id="first-go">Download and set up</button><button class="link" data-goto="models">All models</button></div>`;
  if (box.innerHTML !== html) box.innerHTML = html;
}
$("#pc-first").addEventListener("click", e => {
  const card = e.target.closest("[data-first]");
  if (card) { first.pick = +card.dataset.first; renderFirst(); return $(`[data-first="${first.pick}"]`).focus(); }
  if (e.target.closest("[data-goto=volta], [data-goto=darwin]")) { first.step = ""; return renderFirst(); }
  if (!e.target.closest("#first-go")) return;
  const m = first.models[first.pick];
  const model = () => {
    first.step = "model";
    pull("first", m.name, m.args, code => { first.step = code === 0 ? "done" : ""; first.got = m.name; renderFirst(); });
    renderFirst();
  };
  if (state.profile.llama_cpp) return model();
  first.step = "engine";
  installEngine(ok => { if (ok) model(); else { first.step = ""; renderFirst(); } });
  renderFirst();
});

// The core writes device warnings in German (score.json, runs.jsonl); the app shows them in English.
const WARNINGS_EN = [
  [/^Akkubetrieb: Messung nicht vergleichbar$/, () => "On battery: measurement not comparable"],
  [/^Hohe CPU-Last im Hintergrund \((.+) %\)$/, m => `High CPU load in the background (${m[1]} %)`],
  [/^Laufender Download im Hintergrund \((.+) Mbit\/s\)$/, m => `Download running in the background (${m[1]} Mbit/s)`],
  [/^Energieprofil '(.+)':/, m => `Power profile '${m[1]}': speeds may be lower (choose 'performance' for full measurements)`],
];
function warningEn(w) {
  for (const [re, f] of WARNINGS_EN) { const m = String(w).match(re); if (m) return f(m); }
  return w;
}

// -- PC score ------------------------------------------------------------------------------
const TIER_OFF = { too_big: "doesn't fit", not_measured: "not measured", incomplete: "incomplete" };

async function loadScore() {
  try {
    const [s] = await bench(["score", "--last", "--json"]);
    state.score = s.empty ? null : s;
  } catch { state.score = null; }
  renderScore();
}

function renderScore(progress, pct = null) {
  const box = $("#score-body"), s = state.score;
  if (progress) { box.innerHTML = waitHTML("Measuring this PC", pct, progress); return; }
  renderFits();
  if (!s) { box.innerHTML = `<div class="empty"><b>Not measured yet</b>Takes a few minutes.</div>`; return; }
  const tiers = Object.entries(s.tiers).map(([t, v]) => `<li class="${v.score ? "" : "off"}" title="${esc(TIERS[t])}${v.score ? "" : ": " + (TIER_OFF[v.status] || "")}"><b>${v.score ? Math.round(v.score) : "–"}</b>${t}</li>`).join("");
  const why = s.comparable === false ? `<span class="hint-warn" tabindex="0" title="${esc((s.warnings || []).map(warningEn).join("\n"))}">Not comparable</span>` : "";
  box.innerHTML = `<div class="score-line" title="100 points are about 10 tokens per second"><div class="total">${s.overall ? Math.round(s.overall) : "–"}</div><ul>${tiers}</ul></div>
    <p class="muted small">${s.complete ? "" : "Partial. "}Measured ${esc((s.created || "").slice(0, 10))}. ${why}</p>`;
}

$("#score-start").addEventListener("click", () => {
  if (busy("pull:")) return toast("Wait for downloads to finish first: they skew the results.", true);
  preflight("PC score", startScore);
});
function startScore() {
  if (busy("pull:")) return toast("Wait for downloads to finish first: they skew the results.", true);
  const args = ["score", "--json"];
  if ($("#score-scope").value === "quick") args.push("--quick");
  if ($("#score-scope").value === "own") args.push("--own");
  $("#score-start").hidden = true;
  $("#score-stop").hidden = false;
  renderScore("Checking model files …");
  let plan = [];
  startJob("score", "PC score", args, ({ json }) => {
    const j = state.jobs.score;
    if (!json || !j) return;
    if (json.event === "plan") {
      plan = json.models;
      if (!plan.length) renderScore("No benchmark models downloaded yet. Get the quick set under Models first.");
    }
    // 4 measurements per model; each result moves the bar
    const pct = () => j.total ? 100 * j.done / j.total : null;
    if (json.event === "model") {
      j.total = json.count * 4; j.done = json.index * 4; j.text = `${json.id} (${json.index + 1}/${json.count})`;
      j.model = `<strong>${esc(json.id)}</strong> (${json.index + 1} of ${json.count})`;
      renderScore(`Loading ${j.model} …`, pct());
    }
    if (json.event === "result") {
      j.done++;
      renderScore(`${j.model}: ${json.case.startsWith("tg") ? "answers" : "reads"} at <strong>${Math.round(json.tps)} tokens/s</strong>`, pct());
    }
    if (json.event === "cooldown") renderScore(`Short pause so the PC cools down (${json.seconds} s) …`, pct());
    if (json.event === "score") { state.score = json; }
    if (json.event === "error") j.error = (json.source ? json.source + ": " : "") + json.message;
    renderJobs();
  }, ({ code, cancelled }, j) => {
    $("#score-start").hidden = false;
    $("#score-stop").hidden = true;
    if (cancelled) toast("PC score stopped.");
    else if (code !== 0) toast(j?.error || "PC score failed.", true);
    renderScore();
  });
}
$("#score-stop").addEventListener("click", () => invoke("bench_cancel", { job: "score" }));

// -- Before a measurement: plug in, close other apps ---------------------------------------
let skipPreflight = false;

async function preflight(what, start) {
  if (skipPreflight) return start();
  const dlg = $("#prep");
  const pw = state.profile?.power || {};
  $("#prep-title").textContent = `Before the ${what.toLowerCase()} starts`;
  $("#prep-power").innerHTML = pw.on_ac_power === false
    ? `<span class="warn">⚠ On battery.</span> Plug in your charger, laptops slow down on battery.`
    : pw.on_ac_power === true ? `✓ Plugged in.` : `Plug in your charger if this is a laptop.`;
  $("#prep-apps").innerHTML = `<div class="muted small">Looking for open apps …</div>`;
  $("#prep-close").hidden = true;
  dlg.showModal();
  let apps = [];
  try {
    const [res] = await bench(["apps", "--json"]);
    apps = res.apps || [];
    const free = res.memory?.ram_available_mb;
    $("#prep-free").textContent = free ? `${gbm(free)} of memory free right now.` : "";
  } catch { /* the list is optional */ }
  $("#prep-apps").innerHTML = apps.length
    ? `<p class="small">These apps use memory or CPU and can lower your numbers. Tick the ones Hokusai may close for you.
        They close like with their own close button, so they can still ask you to save.</p>
       <div class="prep-list">${apps.map(a => `<label class="prep-app"><input type="checkbox" value="${esc(a.name)}">
         <span class="name">${esc(a.label || a.name)}</span><span class="muted small">${a.rss_mb >= 1024 ? gbm(a.rss_mb) : a.rss_mb + " MB"}</span></label>`).join("")}</div>
       <button type="button" id="prep-all" class="link small">Select all</button>`
    : `<p class="small">✓ No other big apps open.</p>`;
  const sync = () => {
    const n = $$("#prep-apps input:checked").length;
    $("#prep-close").hidden = !n;
    $("#prep-close").textContent = `Close ${n} app${n === 1 ? "" : "s"} and start`;
  };
  $("#prep-apps").onchange = sync;
  $("#prep-apps").onclick = e => { if (e.target.id === "prep-all") { $$("#prep-apps input").forEach(i => i.checked = true); sync(); } };
  $("#prep-start").onclick = () => { skipPreflight = $("#prep-skip").checked; dlg.close(); start(); };
  $("#prep-cancel").onclick = () => dlg.close();
  $("#prep-close").onclick = async () => {
    const names = $$("#prep-apps input:checked").map(i => i.value);
    $("#prep-close").disabled = true;
    $("#prep-close").textContent = "Closing …";
    try {
      const [res] = await bench(["apps", "--json", "--close", ...names]);
      const failed = (res.results || []).filter(r => !r.ok).map(r => r.name);
      if (failed.length) toast(`Could not close: ${failed.join(", ")}`, true);
    } catch (e) { toast(String(e), true); }
    await new Promise(r => setTimeout(r, 3000)); // give the apps a moment to quit and free memory
    $("#prep-close").disabled = false;
    skipPreflight = $("#prep-skip").checked;
    dlg.close();
    start();
  };
}

// -- Background jobs -----------------------------------------------------------------------
const handlers = {};

async function startJob(job, label, args, onLine, onExit) {
  if (state.jobs[job]) return toast(`${label} is already running`);
  // Only one model at a time: Euler and Volta give their memory back before anything is measured.
  if (!job.startsWith("pull:") && !(await window.euler.release())) return toast("Euler is still building. Stop it first.", true);
  if (!job.startsWith("pull:") && !(await window.volta.release())) return toast(window.volta.shares ? "This PC shares a model. Stop that on the Plugins page first." : "Volta is still working. Stop it first.", true);
  state.jobs[job] = { label, done: 0, total: 0, text: "starting …" };
  handlers[job] = { onLine, onExit };
  renderJobs();
  try {
    await invoke("bench_start", { job, args });
    return true;
  } catch (e) {
    delete state.jobs[job];
    renderJobs();
    toast(String(e), true);
  }
}

function renderJobs() {
  $("#jobs").innerHTML = Object.values(state.jobs).map(j => {
    const pct = j.total ? Math.min(100, (100 * j.done) / j.total) : 0;
    return `<div class="job"><div>${esc(j.label)}</div><div class="muted">${esc(j.text)}</div>
      <div class="bar tide${j.total ? "" : " open"}"><i style="width:${j.total ? Math.max(4, pct).toFixed(1) : 100}%"></i></div></div>`;
  }).join("");
  tide();
}
// The bar of a running job is water. Four small steps a second instead of a CSS animation: what is being measured must not share the PC with one.
let tideTimer = 0, tideAt = 0;
function tide() {
  const on = Object.keys(state.jobs).length > 0;
  if (!on || matchMedia("(prefers-reduced-motion: reduce)").matches) { clearInterval(tideTimer); tideTimer = 0; return; }
  tideTimer ||= setInterval(() => { if (!document.hidden) $("#jobs").style.setProperty("--drift", `${tideAt = (tideAt + 3) % 24}px`); }, 250);
}

// Darwin runs as a job like the others, but has its own page.
window.measureJob = (job, label, args, onLine, onExit) => (busy("pull:") ? toast("Wait for downloads to finish first: they skew the results.", true) : startJob(job, label, args, onLine, onExit));
window.jobText = (job, e) => {
  const j = state.jobs[job], text = { measure: () => `Measuring ${window.modelName(e.name).name}`, winner: () => "Looking at other versions", tuning: () => "Looking for the best settings" }[e.event];
  if (j && text) { j.text = text(); renderJobs(); }
};
window.pullModel = (file, repo) => pull(`${repo}|${file.name}`, `${repo.split("/").pop()} ${file.quant}`, [repo, "--file", file.name]);

const busy = prefix => Object.keys(state.jobs).some(k => k.startsWith(prefix));
window.eulerBlockers = () => Object.fromEntries(Object.entries(state.jobs).filter(([k]) => !k.startsWith("pull:")).map(([k, j]) => [k, j.label]));

T.event.listen("bench://line", ({ payload }) => handlers[payload.job]?.onLine?.(payload));
T.event.listen("bench://exit", ({ payload }) => {
  const h = handlers[payload.job];
  const job = state.jobs[payload.job];
  delete state.jobs[payload.job];
  delete handlers[payload.job];
  renderJobs();
  h?.onExit?.(payload, job);
});

// -- Downloads (shared by both tabs) -----------------------------------------------------
const pullJob = key => "pull:" + key;

function progressCell(job) {
  const pct = job.total ? (100 * job.done) / job.total : 0;
  return `<div class="progress"><div class="bar"><i style="width:${pct.toFixed(1)}%"></i></div>
    <small>${esc(job.text)}</small></div>`;
}

function rerenderModels() {
  renderFirst();
  renderReference();
  renderHFResults();
  renderFiles();
}

const QUICK = "quick";

/** Job that shows a reference model's progress: its own download or the quick-set queue. */
function refJob(id) {
  const own = state.jobs[pullJob(id)];
  if (own) return { job: own, key: pullJob(id) };
  const q = state.jobs[pullJob(QUICK)];
  if (!q?.queue?.includes(id)) return null;
  if (q.current === id) return { job: q, key: pullJob(QUICK) };
  return { job: { done: 0, total: 0, text: q.finished?.includes(id) ? "done ✓" : "queued" }, key: pullJob(QUICK) };
}

/** Download a benchmark model (by id) or a Hugging Face repo (optionally one file).
 *  queue: several reference ids in one core process (quick set). */
function pull(key, label, args, onDone, queue) {
  if (busy("run") || busy("score") || busy("darwin")) return toast("Downloads are paused while a measurement runs (they skew the results).", true);
  const job = pullJob(key);
  loadLogos(true);
  startJob(job, label, ["models", "--json", "pull", ...args], ({ json }) => {
    const j = state.jobs[job];
    if (!json || !j) return;
    if (queue && !j.queue) { j.queue = queue; j.finished = []; }
    if (json.event === "item") { j.current = json.source; j.done = 0; j.total = 0; j.text = "starting …"; }
    if (json.event === "result" && j.finished) j.finished.push(json.source);
    if (json.event === "start") {
      j.total = json.size;
      j.text = `${gb(json.size)} · starting`;
    }
    if (json.event === "progress" && json.phase === "download") {
      j.done = json.done; j.total = json.total;
      j.text = `${gb(json.done)} of ${gb(json.total)} · ${mbs(json.rate)}`;
    }
    if (json.event === "progress" && json.phase === "hash") j.text = "checking file …";
    if (json.event === "error") j.error = (json.source ? json.source + ": " : "") + json.message;
    renderJobs();
    rerenderModels();
  }, ({ code, cancelled }, j) => {
    if (cancelled) toast(`${label}: stopped. Downloading again resumes where it stopped.`);
    else if (code === 0) { if (key !== "first") toast(`${label} is on this PC now. You can choose it in Volta.`); loadProfile().then(rerenderModels); window.volta?.refresh(); }
    else toast(`${label}: ${j?.error || "download failed."}`, true);
    loadReference();
    rerenderModels();
    onDone?.(code);
  });
  rerenderModels();
}

document.addEventListener("click", e => {
  const b = e.target.closest("[data-cancel]");
  if (b) invoke("bench_cancel", { job: b.dataset.cancel });
});
const cancelBtn = job => `<button class="small" data-cancel="${esc(job)}" title="Stop (resumes later)">✕</button>`;

// -- Models: benchmark models --------------------------------------------------------------
async function loadReference(verify = false) {
  if (!state.reference) $("#ref-table").innerHTML = skeleton(9);
  $("#ref-note").textContent = verify ? "Checking files, this can take a minute for large models …" : "";
  try {
    const lines = await bench(["models", "--json", verify ? "verify" : "list"]);
    const ref = lines.find(l => l.event === "reference");
    state.reference = ref;
    state.token = ref.token;
    renderReference();
    renderToken();
  } catch (e) {
    toast(String(e), true);
  }
  $("#ref-note").textContent = "";
}

function quickTodo() {
  return (state.reference?.models || []).filter(m => m.quick && m.status !== "ok" && m.fit.level !== "too_big");
}

function renderReference() {
  const ref = state.reference;
  if (!ref) return;
  const todo = quickTodo();
  const qb = $("#ref-quick");
  qb.hidden = !todo.length;
  qb.disabled = !!state.jobs[pullJob(QUICK)];
  qb.textContent = `Get the starter set · ${gb(todo.reduce((s, m) => s + m.size, 0))}`;

  const known = new Set(ref.models.flatMap(m => m.status === "ok" ? [m.id, m.size] : [m.id])); // the same file under another name is one model
  const own = (state.profile?.models || []).filter(m => !known.has(m.name) && !known.has(m.file_size)).map(m => ({ id: m.name, size: m.file_size, own: true }));
  const card = m => {
    const rj = m.own ? null : refJob(m.id), local = (state.profile?.models || []).find(x => x.name === m.id || x.file_size === m.size);
    let foot = "";
    if (local?.blocked) foot = badge("too_big", "Format not supported", local.blocked);
    else if (rj) foot = progressCell(rj.job) + cancelBtn(rj.key);
    else if (!m.own && m.status === "unverified") foot = `<button class="small" data-verify title="Already on your PC. Check it once so it counts toward the PC score.">Check</button>`;
    else if (!m.own && m.status !== "ok") foot = `<button class="small" data-pull="${esc(m.id)}"${m.status === "different" ? ` title="Another version of this file is on your PC."` : ""}>Download</button>`;
    return modelCard(local ? { ...localCard(local), id: m.id } : { id: m.id, size: m.size, sees: !!m.mmproj }, { foot,
      title: m.own ? "Your own model" : `${m.tier === "jury" ? "Rates the pictures" : TIERS[m.tier] || ""} · ${m.license} license` });
  };
  const here = m => m.status === "ok" || m.status === "unverified";
  const bySize = (a, b) => a.size - b.size;
  const ready = [...ref.models.filter(here), ...own].sort(bySize), rest = ref.models.filter(m => !here(m)).sort(bySize);
  const big = rest.filter(m => m.fit.level === "too_big" && !refJob(m.id)), get = rest.filter(m => !big.includes(m));
  const cards = list => `<div class="cards">${list.map(card).join("")}</div>`;
  const group = (title, list) => list.length ? `<div class="part"><div class="part-head"><h2>${title}</h2><span class="muted small">${list.length}</span></div>${cards(list)}</div>` : "";
  const open = $("#ref-table details")?.open ? " open" : "";
  $("#ref-table").innerHTML = group("Get more", get) + group("On this PC", ready)
    + (big.length ? `<details class="part"${open}><summary>${big.length} too big for this PC</summary>${cards(big)}</details>` : "");
}

$("#ref-table").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.pull) {
    const m = state.reference.models.find(x => x.id === b.dataset.pull);
    if (m.fit.level === "too_big" && !confirm(`${m.id} is probably too big for this PC. Download anyway?`)) return;
    pull(m.id, m.id, [m.id]);
  }
  if ("verify" in b.dataset) loadReference(true);
});
$("#ref-check").addEventListener("click", () => {
  if (busy("run") || busy("score")) return toast("Wait until the measurement is done.", true);
  const wait = $("#ref-wait");
  const t0 = Date.now();
  let plan = { files: 0, bytes: 0 }, doneBytes = 0, fileIx = 0, cur = { done: 0, total: 0, file: "" };
  wait.hidden = false;
  wait.innerHTML = waitHTML("Checking files", null, "Looking for benchmark model files …");
  $("#ref-check").disabled = true;
  const show = () => {
    const done = doneBytes + cur.done;
    const pct = plan.bytes ? 100 * done / plan.bytes : null;
    const secs = (Date.now() - t0) / 1000;
    const left = done > 0 && plan.bytes > done ? ` · ${fmtTime(secs / done * (plan.bytes - done))} left` : "";
    wait.innerHTML = waitHTML("Checking files", pct,
      `File ${fileIx} of ${plan.files}: ${esc(cur.file)} · ${gb(done)} of ${gb(plan.bytes)}${left}`);
  };
  startJob("verify", "Checking files", ["models", "--json", "verify", "--all"], ({ json }) => {
    const j = state.jobs.verify;
    if (!json || !j) return;
    if (json.event === "verify_plan") { plan = json; j.total = json.bytes; }
    if (json.event === "hash") { doneBytes += cur.total; cur = { done: 0, total: 0, file: json.file }; fileIx++; }
    if (json.event === "progress" && json.phase === "hash") { cur.done = json.done; cur.total = json.total; }
    if (json.event === "reference") { state.reference = json; renderReference(); }
    j.done = doneBytes + cur.done;
    j.text = plan.files ? `file ${fileIx} of ${plan.files}` : "starting …";
    renderJobs();
    if (json.event !== "reference") show();
  }, ({ code }) => {
    wait.hidden = true;
    $("#ref-check").disabled = false;
    if (code !== 0) return toast("Check failed.", true);
    const rows = state.reference?.models || [];
    const ok = rows.filter(m => m.status === "ok").length, bad = rows.filter(m => m.status === "different").length;
    toast(`Checked: ${ok} file${ok === 1 ? "" : "s"} OK` + (bad ? `, ${bad} other version (measured as your own model)` : "") + ".");
  });
});
$("#ref-quick").addEventListener("click", () => {
  const todo = quickTodo().filter(m => !state.jobs[pullJob(m.id)]);
  if (!todo.length) return;
  // One core process downloads the whole queue, one model after the other (full bandwidth, resumable).
  // The window must not drive the queue: Windows throttles it in the background and the queue stalled.
  const ids = todo.map(m => m.id);
  pull(QUICK, `Quick set (${ids.length})`, ids, null, ids);
});

// -- Hugging Face token (optional) -----------------------------------------------------------
function renderToken() {
  const st = state.token;
  const fromEnv = st?.source === "env";
  $("#token-text").hidden = false;
  $("#token-text").textContent = !st?.set ? "" : fromEnv ? "Hugging Face token active (HF_TOKEN)" : "Hugging Face token active";
  const edit = $("#token-edit");
  edit.hidden = fromEnv;
  edit.textContent = st?.set ? "Remove token" : "Add Hugging Face token";
  edit.dataset.mode = st?.set ? "remove" : "add";
  $("#token-form").hidden = true;
}

$("#token-edit").addEventListener("click", async () => {
  if ($("#token-edit").dataset.mode === "remove") {
    try {
      const [st] = await bench(["models", "--json", "token", "--remove"]);
      state.token = st;
      renderToken();
      toast("Token removed.");
    } catch (e) { toast(String(e), true); }
    return;
  }
  $("#token-form").hidden = false;
  $("#token-edit").hidden = true;
  $("#token-text").hidden = true;
  $("#token-input").focus();
});
$("#token-cancel").addEventListener("click", () => {
  $("#token-input").value = "";
  renderToken();
});
$("#token-form").addEventListener("submit", async e => {
  e.preventDefault();
  const input = $("#token-input");
  if (!input.value.trim()) return;
  try {
    state.token = await invoke("set_hf_token", { token: input.value });
    input.value = "";
    renderToken();
    toast("Token checked and saved.");
  } catch (err) {
    toast(String(err), true);
  }
});

// -- Models: browse Hugging Face -----------------------------------------------------------
let searchSeq = 0;
async function searchHF(q) {
  const seq = ++searchSeq;
  loadLogos(true);
  state.hfLoaded = true;
  $("#hf-results").innerHTML = `<div class="muted">${q ? "Searching …" : "Loading popular models …"}</div>`;
  try {
    const [res] = await bench(["models", "--json", "search", ...q.split(/\s+/).filter(Boolean), "--limit", "30"]);
    if (seq !== searchSeq) return; // a newer search is on its way
    state.hfResults = res.results;
    state.hfQuery = q;
    renderHFResults();
  } catch (err) {
    if (seq === searchSeq) $("#hf-results").innerHTML = `<div class="muted">${esc(err)}</div>`;
  }
}

let searchTimer;
$("#hf-query").addEventListener("input", e => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => searchHF(e.target.value.trim()), 350);
});
$("#hf-form").addEventListener("submit", e => {
  e.preventDefault();
  clearTimeout(searchTimer);
  searchHF($("#hf-query").value.trim());
});

/** Who published it (hub.trust). Says nothing about the quality of the model. */
const sourceText = (repo, t) => !t ? "Unknown publisher, or a changed model" : t.level === "official" ? `Published by ${t.maker}` : `Model by ${t.maker}, converted by ${repo.split("/")[0]}`;
const sourceBadge = (repo, t) => (t ? badge("ref", "✓ Verified", sourceText(repo, t)) : "");

/** The model on this PC that came from this repo (folder name: hub.folder_name), in this version or in any. */
function onThisPC(repo, quant) {
  const base = simName(repo).toLowerCase();
  return (state.profile?.models || []).find(m => quant ? m.name === `${base}-${quant.toLowerCase()}` : m.quant && m.name === `${base}-${m.quant.toLowerCase()}`);
}

function renderHFResults() {
  const box = $("#hf-results");
  if (!state.hfLoaded) return;
  const res = state.hfResults;
  if (!res.length) { box.innerHTML = `<div class="muted">No models found.</div>`; return; }
  const head = `<div class="muted small">${state.hfQuery ? "" : "Most downloaded. "}<b>✓ Verified</b>: from the maker itself, or converted by a publisher we know. No mark: unknown publisher, or a changed model.</div>`;
  box.innerHTML = head + res.map(r => {
    const job = state.jobs[pullJob(r.repo)];
    const locked = r.gated && !state.token?.set;
    const sel = state.hfRepo?.repo === r.repo ? " sel" : "";
    const act = job ? `${progressCell(job)}${cancelBtn(pullJob(r.repo))}`
      : `<button class="small ghost" data-versions="${esc(r.repo)}" title="Does it fit, and how fast would it be? Reads only the start of the files, no download.">Simulate<span class="on-pc"> on my PC</span></button>
      <button class="small" data-get="${esc(r.repo)}" ${locked ? "disabled" : ""}
        title="${locked ? "Needs a Hugging Face token and an accepted license" : "Picks the best version that fits your PC"}">Download</button>`;
    const [owner, name] = r.repo.split("/");
    return `<div class="item${sel}">
      <div><div class="name">${esc(name.replace(/[-_.]?gguf$/i, ""))} <span class="owner">by ${esc(owner)}</span> ${sourceBadge(r.repo, r.trust)}${onThisPC(r.repo) ? " " + badge("ok", "On this PC") : ""}</div>
      <div class="meta" title="${esc(r.license || "license unknown")}">${new Intl.NumberFormat("en", { notation: "compact" }).format(r.downloads)} downloads${r.pipeline === "image-text-to-text" ? " · sees images" : ""}${r.gated ? " · login needed" : ""}</div></div>
      <div class="row-act">${act}</div></div>`;
  }).join("");
}

$("#hf-results").addEventListener("click", async e => {
  const get = e.target.closest("[data-get]");
  if (get) {
    const repo = get.dataset.get;
    pull(repo, repo.split("/").pop(), [repo]);
    return;
  }
  const ver = e.target.closest("[data-versions]");
  if (!ver) return;
  const repo = ver.dataset.versions;
  state.hfRepo = { repo, loading: true };
  renderHFResults();
  renderFiles();
  try {
    const sim = (await bench(["darwin", "--json", repo])).find(l => l.event === "versions");
    if (sim?.blocked) {
      if (state.hfRepo?.repo === repo) { state.hfRepo = { repo, error: sim.blocked }; renderFiles(); }
      return;
    }
    if (sim?.versions.length) {
      if (state.hfRepo?.repo === repo) { state.hfRepo = { ...sim, sim: true, revision: "main" }; renderFiles(); }
      return;
    }
  } catch { /* the files cannot be read this way: show the plain list */ }
  if (state.hfRepo?.repo !== repo) return;
  try {
    const [info] = await bench(["models", "--json", "files", repo]);
    if (state.hfRepo?.repo === repo) state.hfRepo = info;
  } catch (err) {
    if (state.hfRepo?.repo === repo) state.hfRepo = { repo, error: String(err) };
  }
  renderFiles();
});

/** Same choice as `bench models pull` without --file: Q4_K_M if it fits, else the largest that fits. */
function recommended(all) {
  const models = all.filter(f => f.size * 20 >= Math.max(...all.map(m => m.size))); // tiny ones are helper files
  const q4 = models.find(f => (f.quant || "").toUpperCase() === "Q4_K_M" && f.fit.level === "ok");
  if (q4) return q4;
  const sensible = models.filter(f => !["F32", "F16", "BF16"].includes((f.quant || "").toUpperCase()));
  const ok = (sensible.length ? sensible : models).filter(f => f.fit.level === "ok");
  return ok.length ? ok[ok.length - 1] : (sensible[0] || models[0]);
}

const simName = repo => repo.split("/")[1].replace(/[-_.]?gguf$/i, "");
const SIM_LOSS = { none: "As good as the original", small: "Loses very little", clear: "Loses quality you can notice", heavy: "Loses a lot" };
const SIM_FORMAT = { NVFP4: "4-bit format from NVIDIA, also runs on other graphics chips", MXFP4: "Open 4-bit format, runs on all graphics chips" }; // names that are not Q plus bits
/** A model that is not on this PC: does it fit, how fast, how good. Speed is a range unless this version was measured here. */
function simulation(info) {
  const all = info.versions, best = info.best, g = mb => (mb / 1024).toFixed(0), locked = state.hfResults.find(r => r.repo === info.repo)?.gated && !state.token?.set;
  const short = v => v.quant.replace(/^UD-/, "");
  const get = (v, cls) => { const key = info.repo + "|" + v.name, job = state.jobs[pullJob(key)], have = onThisPC(info.repo, v.quant);
    if (have && !job) return `<button class="${cls}" data-use="${esc(have.name)}" title="It is already on this PC">Use in Volta</button>`;
    return job ? progressCell(job) + cancelBtn(pullJob(key)) : `<button class="${cls}" data-file="${esc(v.name)}" ${locked ? `disabled title="Needs a Hugging Face token and an accepted license"` : ""}>Download${cls === "primary" ? ` ${esc(short(v))} · ${gb(v.size)}` : ""}</button>`; };
  const v = best ?? [...all].sort((a, b) => a.need_mb - b.need_mb)[0], share = Math.min(1, v.need_mb / (info.total_mb || v.need_mb));
  const [lo, hi] = v.tps_source === "measured" ? [v.tps, v.tps] : [v.tps * .75, v.tps * 1.25].map(Math.round);
  const pace = !v.tps ? "" : lo > 12 ? "faster than you can read" : hi < 5 ? "slow, you will wait" : "about as fast as you read";
  const row = (name, value, note) => `<div><dt>${name}</dt><dd><b>${value}</b><span>${note}</span></dd></div>`;
  const hit = state.hfResults.find(r => r.repo === info.repo);
  const facts = x => `${gb(x.size)}${x.fits && x.tps ? ` · ~${Math.round(x.tps)} tok/s` : ""}`;
  const line = (x, title, note, rec) => `<div class="sim-v"><div><b>${title}</b>${rec ? " " + badge("ref", "Recommended") : ""}<span>${note}</span></div>${x.fits ? get(x, "small") : badge("too_big", "Too big")}</div>`;
  const picks = best ? ["none", "small", "clear"].filter(level => level !== best.grade).map(level => all.find(x => x.fits && x.grade === level)).filter(Boolean) : []; // the core sends the best ones first
  return `<div class="sim"><h3>${esc(simName(info.repo))}</h3>${hit ? `<p class="muted small">${hit.trust ? "✓ " : ""}${esc(sourceText(info.repo, hit.trust))}</p>` : ""}
    <p class="sim-say ${best ? "yes" : "no"}">${best ? "Fits your PC" : "Too big for your PC"}</p>
    <div class="sim-bar"><i class="${best ? "" : "over"}" style="width:${share * 100}%"></i></div>
    <dl>${row("Memory", `${g(v.need_mb)} of ${g(info.total_mb)} GB`, best ? "with room for the chat" : `even the smallest version, ${esc(short(v))}`)}
    ${best ? row("Speed", !v.tps ? "Not known yet" : lo === hi ? `${Math.round(lo)} tok/s` : `about ${lo} to ${hi} tok/s`, !v.tps ? "Run Optimize once, then this can be estimated" : `${pace}, ${v.tps_source === "measured" ? "measured here" : v.tps_source === "estimate" ? "estimated from another version you have" : `estimated from ${info.pace_from} model${info.pace_from === 1 ? "" : "s"} measured here`}`)
      + row("Quality", esc(short(v)), `${SIM_LOSS[v.grade]}, estimated from the file${SIM_FORMAT[short(v)] ? `<br>${SIM_FORMAT[short(v)]}` : ""}`) : ""}</dl>
    ${best ? `<div class="row">${get(v, "primary")}</div>` : ""}
    ${picks.length ? `<h4>Or another quality</h4>${picks.map(x => line(x, SIM_LOSS[x.grade], `${esc(short(x))} · ${facts(x)}`)).join("")}` : ""}
    <details${info.open ? " open" : ""}><summary>All ${all.length} version${all.length === 1 ? "" : "s"}, largest first</summary>${[...all].sort((a, b) => b.size - a.size).map(x => line(x, esc(short(x)), facts(x), x.name === best?.name)).join("")}</details></div>`;
}

function renderFiles() {
  const box = $("#hf-files");
  const info = state.hfRepo;
  if (!info) {
    box.innerHTML = "";
    return;
  }
  if (info.loading) { box.innerHTML = `<div class="sim"><h3>${esc(simName(info.repo))}</h3><p class="muted">Simulating it on your PC. This takes a few seconds, nothing is downloaded.</p><i class="sk w80"></i><i class="sk w40"></i></div>`; return; }
  if (info.sim) { box.innerHTML = simulation(info); return; }
  if (info.error) { box.innerHTML = `<div class="muted">${esc(info.error)}</div>`; return; }
  const models = info.files.filter(f => f.kind === "model");
  const locked = info.gated && !state.token?.set;
  const rec = recommended(models);
  box.innerHTML = `<div class="muted small">${esc(info.repo)} · ${esc(info.license || "license unknown")}</div>` +
    (models.length ? [rec, ...models.filter(f => f !== rec)].map(f => {
      const key = info.repo + "|" + f.name;
      const job = state.jobs[pullJob(key)];
      const isRec = f === rec;
      return `<div class="item${isRec ? " rec" : ""}"><div><div class="name">${esc(f.quant || f.name.split("/").pop())}${isRec ? " " + badge("ref", "Recommended", "Best balance of quality and speed that fits your PC") : ""}</div>
        <div class="meta">${esc(f.name.split("/").pop())}${f.parts.length > 1 ? ` · ${f.parts.length} parts` : ""}</div></div>
        <div class="row-act">${fitBadge(f.fit)}<span class="num">${gb(f.size)}</span>
        ${job ? progressCell(job) + cancelBtn(pullJob(key))
          : `<button class="small primary" data-file="${esc(f.name)}" ${locked ? "disabled" : ""}>Download</button>`}</div></div>`;
    }).join("") : `<div class="muted">No GGUF model file in this repo.</div>`);
}

$("#hf-files").addEventListener("toggle", e => { if (state.hfRepo?.sim) state.hfRepo.open = e.target.open; }, true); // stays open while a download redraws the panel
$("#hf-files").addEventListener("click", e => {
  const use = e.target.closest("[data-use]");
  if (use) { window.volta.prefer(use.dataset.use, true); return show("volta"); }
  const b = e.target.closest("[data-file]");
  if (!b) return;
  const info = state.hfRepo, file = b.dataset.file;
  pull(info.repo + "|" + file, `${info.repo.split("/").pop()} ${file.split("/").pop()}`,
    [info.repo, "--file", file, "--revision", info.revision]);
});

// -- Benchmark -----------------------------------------------------------------------------
const DEPTHS = [, { id: "quick", n: "Ripple", s: "Quick look, a few tasks", p: 1, min: 15 }, { id: "standard", n: "Wave", s: "Every task once", p: 2, min: 30 },
  { id: "full", n: "The Great Wave", s: "Every task three times, with and without thinking", p: 4, min: 240 }];
const runSky = window.voyage($("#run-sky")), runWave = window.detailWave(() => {}, { id: "rd", levels: DEPTHS });
$("#rd-level").addEventListener("input", () => runSummary());
$("#rd-level").addEventListener("change", () => runSummary());
$("#rd-level").addEventListener("keydown", () => setTimeout(runSummary));

function renderRunModels() {
  const models = (state.profile?.models || []).filter(m => !m.blocked), box = $("#run-models");
  const chosen = new Set($$("input:checked", box).map(i => i.value));
  box.innerHTML = !state.profile ? skeleton(6) : models.length ? models.map(m => `<label><input type="checkbox" value="${esc(m.name)}" ${chosen.has(m.name) ? "checked" : ""}>${modelCard(localCard(m))}</label>`).join("")
    : `<div class="empty"><b>No models yet</b>Download one under <a href="#" data-goto="models">Models</a>.</div>`;
  runSummary();
}
const runModels = () => $$("#run-models input:checked").map(i => i.value);
function runSuites() {
  const areas = $$("#run-areas input:checked").map(i => i.value);
  return [...areas.filter(a => a !== "art"), ...(areas.includes("art") ? $$("#run-art input[value]:checked").map(i => i.value).filter(v => v.length === 1) : [])].sort();
}
const runDepth = () => DEPTHS[runWave.level];
function runTitle(title, line, more = "") {
  const h = $("#run-title");
  if (h.textContent !== title) { h.textContent = title; h.removeAttribute("aria-label"); }
  $("#run-line").textContent = line;
  runSay(more);
}
/** The small line below: the time left, or, during the long speed tests, what is going on, one sentence after the other. */
let sayTimer = 0, saying = "";
function runSay(what) {
  const lines = [what].flat(), key = lines.join("|"), el = $("#run-more");
  if (key === saying) return;
  saying = key;
  clearInterval(sayTimer);
  let i = 0;
  const say = () => { const s = document.createElement("span"); s.textContent = lines[i++ % lines.length]; el.replaceChildren(s); };
  say();
  if (lines.length > 1) sayTimer = setInterval(say, 9000);
}
/** The name of a new model comes in like a wave, letter by letter, once, while it loads. */
function runArrive(name) {
  const h = $("#run-title");
  h.setAttribute("aria-label", name);
  h.replaceChildren(...name.split(/(?<=[-_. ])/).map((word, w, all) => {
    const from = all.slice(0, w).join("").length, box = document.createElement("span");
    box.className = "word"; box.setAttribute("aria-hidden", "true");
    box.append(...[...word].map((c, i) => { const s = document.createElement("span"); s.textContent = c; s.style.setProperty("--i", from + i); return s; }));
    return box;
  }));
}
const MEASURES = {
  "quant.kld": ["Reading a page of Kafka and guessing every next word", "The surer the guesses, the less was lost when the model was made smaller"],
  "speed.llama_bench": ["Timing how fast it reads and answers", "Nobody grades the answers here, only the clock counts"],
  "speed.offload": ["Moving the model layer by layer onto the graphics card", "Without the card it is much slower, so this takes a few minutes", "This shows what a smaller graphics card would do"],
  "speed.stream": ["Asking the usual questions and timing the first word"],
  "speed.context": ["Handing over longer and longer texts", "The longer the text, the longer you wait for the first word"],
  "speed.sustained": ["Telling an endless story for five minutes", "Does it slow down when the PC gets warm?", "The story gets longer too, that costs speed as well", "Most laptops start to sweat about now"],
};
function runSummary() {
  if (busy("run")) return;
  const n = runModels().length, k = runSuites().length, min = n * runDepth().min * (k / 6 * .8 + .2);
  $("#run-summary").textContent = !n ? "Pick at least one model above" : !k ? "Pick something to test"
    : `${n} model${n === 1 ? "" : "s"}, about ${min < 90 ? Math.max(5, Math.round(min / 5) * 5) + " minutes" : (min / 60).toFixed(min < 600 ? 1 : 0).replace(".0", "") + " hours"}`;
  $("#run-start").disabled = !n || !k;
  if (!$("#run-verdict").innerHTML) runTitle("Which model is best on this PC?", "Same tasks for all of them. The sun shows how far they are.");
  const boxes = $$("#run-models input");
  $("#run-all").textContent = boxes.length && boxes.every(b => b.checked) ? "Select none" : "Select all";
}
for (const id of ["#run-models", "#run-areas", "#run-art"]) $(id).addEventListener("change", runSummary);
$("#run-all").addEventListener("click", () => {
  const boxes = $$("#run-models input"), all = boxes.every(b => b.checked);
  boxes.forEach(b => { b.checked = !all; });
  runSummary();
});

const AREAS = [["Thinking and code", "B"], ["Using tools", "C"], ["Making art", "DEF"]];
const MISSING = { tools: "tools do not work with it here", vision: "it cannot see pictures", ctx: "its memory for long texts is too small" };
/** What a plain number hides. "It" speaks for a single model, else the name does. */
const FLAGS = {
  made_up: (who, n, r) => `${who} made up ${n === 1 ? "an answer" : n + " answers"} instead of looking ${n === 1 ? "it" : "them"} up (${n} of ${r.tools} tool tasks).`,
  cut_off: (who, n) => `${who} hit the length limit in ${n} task${n === 1 ? "" : "s"}. ${n === 1 ? "The answer broke off unfinished, so it" : "The answers broke off unfinished, so they"} may not be wrong.`,
  error: (who, n) => `${who} broke off with an error in ${n} task${n === 1 ? "" : "s"}. ${n === 1 ? "It is" : "They are"} not part of the points.`,
  timeout: (who, n) => `${who} ran out of time in ${n} task${n === 1 ? "" : "s"}.`,
};
/** Is a lead larger than what the tasks scatter by themselves? diffs: points of one model minus the other's, task by task. Few tasks need a larger lead (t distribution, 95 %). */
function clearLead(diffs) {
  const n = diffs.length;
  if (n < 3) return false;
  const d = diffs.reduce((a, b) => a + b, 0) / n, error = Math.sqrt(diffs.reduce((a, v) => a + (v - d) ** 2, 0) / (n - 1) / n);
  return d > ([, , 4.30, 3.18, 2.78, 2.57, 2.45, 2.36, 2.31, 2.26][n - 1] ?? (n < 20 ? 2.23 : 2.09)) * error;
}
/** ran: {model: {task: {suite, points, why, flag, level, passed}}}, points null = skipped because the model lacks something. One sentence that never hides skipped tasks,
 *  models are compared on the tasks all of them did, and one wins only when its lead is larger than what the tasks scatter by themselves. */
function verdict(ran) {
  // Easy tasks tell nobody apart: they count as passed or not, their points only where nothing else was tested.
  const scored = l => { const x = l.filter(t => t.level !== "easy"); return x.length ? x : l; };
  const mean = v => v.length ? v.reduce((a, b) => a + b, 0) / v.length : null, tasks = n => `${n} task${n === 1 ? "" : "s"}`;
  const all = Object.entries(ran).map(([model, t]) => {
    const list = Object.values(t), did = list.filter(x => x.points != null), skipped = list.filter(x => x.points == null && x.flag !== "error");
    const areas = AREAS.map(([name, suites]) => { const l = list.filter(x => suites.includes(x.suite)), d = l.filter(x => x.points != null); return { name, points: mean(scored(d).map(x => x.points)), did: d.length, of: l.length }; }).filter(x => x.of);
    const reasons = [...new Set(skipped.map(x => MISSING[(x.why || "").match(/'(\w+)/)?.[1]] || "something it needs is missing"))].join(" and ");
    return { model, t, areas, did: did.length, of: list.length, skipped: skipped.length, own: mean(scored(did).map(x => x.points)), easy: did.filter(x => x.level === "easy"), reasons, tools: did.filter(x => x.suite === "C").length, list };
  });
  const rows = all.filter(r => r.did), none = all.filter(r => !r.did);
  if (!rows.length) return null;
  const common = Object.keys(rows[0].t).filter(k => rows.every(r => r.t[k]?.points != null)), harder = common.filter(k => rows[0].t[k].level !== "easy");
  const shared = harder.length ? harder : common;
  for (const r of rows) r.points = shared.length ? mean(shared.map(k => r.t[k].points)) : r.own;
  rows.sort((a, b) => b.points - a.points);
  const skips = [...rows.filter(r => r.skipped).map(r => `${rows.length > 1 ? r.model + " skipped" : "It skipped"} ${tasks(r.skipped)}: ${r.reasons}.`), ...none.map(r => `${r.model} could do none of the tasks.`)].join(" ");
  const [a, b] = rows, join = (...s) => s.filter(Boolean).join(" ");
  const flags = Object.entries(FLAGS).flatMap(([key, say]) => rows.map(r => [r, r.list.filter(x => x.flag === key).length]).filter(([, n]) => n)
    .map(([r, n]) => ({ key, text: say(rows.length > 1 ? r.model : "It", n, r) })));
  for (const r of rows) if (r.easy.length) flags.push({ key: "basics", text: `${rows.length > 1 ? r.model + ": b" : "B"}asics, ${r.easy.filter(x => x.passed).length} of ${r.easy.length} passed. ${r.easy.length < r.did ? "They do not count towards the points" : "Nothing harder was tested, so the points say little"}.` });
  if (!b) return { rows, flags, title: a.did < a.of ? `${a.model} did ${a.did} of ${a.of} tasks, with ${Math.round(a.own)} points on average` : `${a.model} reached ${Math.round(a.own)} of 100 points`, why: join(skips, "Test a second model to compare.") };
  if (!shared.length) return { rows, flags, title: "These models cannot be compared", why: join("They have no finished task in common.", skips) };
  const diff = shared.map(k => a.t[k].points - b.t[k].points);
  const basis = `Compared on the ${tasks(shared.length)}${harder.length && harder.length < common.length ? " beyond the basics" : ""} ${rows.length > 2 ? "all of them" : "both"} did.`;
  if (clearLead(diff)) return { rows, flags, title: `${a.model} did best${a.skipped > b.skipped ? `, but skipped ${tasks(a.skipped)}` : ""}`, why: join(basis, `Its lead over ${b.model} is clear.`, skips) };
  return { rows, flags, title: `${a.model} and ${b.model} are level`, why: join(basis, `The gap is too small to call a winner${diff.length < 12 ? ", a more thorough run may tell them apart" : ""}.`, skips) };
}
function verdictHTML(v, note) {
  const cell = x => x.did ? `<i style="--p:${x.points.toFixed(1)}%"></i><span>${Math.round(x.points)}${x.did < x.of ? `<small>${x.did} of ${x.of} tasks</small>` : ""}</span>` : `<em>no result</em>`;
  const names = v.rows.length > 1 ? AREAS.map(a => a[0]).filter(n => v.rows.some(r => r.areas.some(x => x.name === n))) : [];
  const body = v.rows.length === 1 ? `<ul style="--c:${familyColor(v.rows[0].model)}">${v.rows[0].areas.map(x => `<li><b>${x.name}</b>${cell(x)}</li>`).join("")}</ul>`
    : `<table><thead><tr><th></th>${names.map(n => `<th>${n}</th>`).join("")}</tr></thead><tbody>${v.rows.map(r => `<tr style="--c:${familyColor(r.model)}"><th title="${esc(r.model)}">${esc(r.model)}</th>${names.map(n => { const x = r.areas.find(y => y.name === n); return `<td>${x ? cell(x) : ""}</td>`; }).join("")}</tr>`).join("")}</tbody></table>`;
  return `<h2>${esc(v.title)}</h2><p>${note}${esc(v.why)}</p>${v.flags.map(f => `<p class="flag ${f.key}">${esc(f.text)}</p>`).join("")}${body}<a href="#" data-goto="gallery">See every task in the gallery</a>`;
}

/** A guess per task while the models work: the wait gets a game, and the user learns what a model can do. Never part of the points. */
const call = {
  next: null, right: 0, made: 0, since: 0,
  reset() { Object.assign(this, { next: null, right: 0, made: 0 }); $("#call").hidden = true; $("#call-line").textContent = ""; },
  ask(model, task) {
    this.next = { model, task, guess: null }; this.since = Date.now();
    $("#call").hidden = false;
    $("#call-task").textContent = `${model}: ${task}`;
    $$("#call button").forEach(b => { b.disabled = false; b.classList.remove("on"); });
  },
  /** The next model starts or speed is measured: nothing to guess. */
  leave() { this.next = null; $("#call").hidden = true; $("#call-line").textContent = ""; },
  pick(b) {
    if (!this.next || this.next.guess != null || Date.now() - this.since < 350) return;  // the click was meant for the task before
    this.next.guess = b.dataset.call === "1";
    b.classList.add("on");
    $$("#call button").forEach(x => (x.disabled = true));
  },
  result(json) {
    const n = this.next;
    this.next = null;
    $$("#call button").forEach(x => (x.disabled = true));
    if (!n || n.guess == null || n.task !== json.task || n.model !== json.model || json.passed == null) return;
    const right = n.guess === !!json.passed;
    this.made++; this.right += right;
    $("#call-line").textContent = `${right ? "Right" : "Wrong"}: ${json.task} ${json.passed ? "passed" : "failed"}. ${this.right} of ${this.made} calls right.`;
  },
  summary() { return this.made ? `You called ${this.right} of ${this.made} right. ` : ""; },
};
$("#call").addEventListener("click", e => { const b = e.target.closest("[data-call]"); if (b) call.pick(b); });

$("#run-start").addEventListener("click", () => {
  if (busy("pull:")) return toast("Wait for downloads to finish first: they skew the results.", true);
  preflight("Benchmark", startRun);
});
function startRun() {
  const models = runModels(), suites = runSuites(), depth = runDepth().id, all = suites.length === 6;
  if (!models.length || !suites.length) return;
  if (busy("pull:")) return toast("Wait for downloads to finish first: they skew the results.", true);
  const args = ["run", "--suite", depth === "full" ? (all ? "full" : suites.join(",")) : (all ? depth : depth + ":" + suites.join(",")), "--models", models.join(","), "-y", "--no-open"];
  if (!$("#run-jury").checked) args.push("--no-jury");
  const log = $("#run-log"), ran = {}, count = {};
  let done = 0;
  log.textContent = `$ bench ${args.join(" ")}\n`;
  const running = on => {
    $("#run-setup").hidden = $("#run-start").hidden = on;
    $("#run-now").hidden = $("#run-stop").hidden = !on;
    on ? runEasel.start() : runEasel.stop();
  };
  running(true);
  $("#run-verdict").hidden = true;
  $("#run-verdict").innerHTML = $("#run-recent").innerHTML = "";
  $("#run-summary").textContent = "Only one model is loaded at a time. Best leave the PC alone.";
  runTitle("Getting ready", "Checking models and memory");
  call.reset();
  runSky.to(0);
  startJob("run", "Benchmark", args, ({ text, json }) => {
    const j = state.jobs.run;
    if (json?.event === "run_progress" && j) {
      j.done = json.done; j.total = json.total;
      const which = json.count > 1 ? `Model ${json.index + 1} of ${json.count}` : "", left = json.left_s != null ? fmtLeft(json.left_s) : "";
      const where = [which, `${json.model_done} of ${json.model_total} tasks`].filter(Boolean).join(" · ");
      if (json.phase === "jury") {
        j.text = "second opinion";
        $("#call").hidden = true;
        runEasel.clear();
        runTitle("Looking at the pictures", "All models are done. A second model gives its opinion.");
      } else if (json.phase === "model") {
        j.text = json.model;
        call.leave();
        runEasel.clear();
        runArrive(json.model);
        runTitle(json.model, [which, "getting ready"].filter(Boolean).join(" · "), left);
        runSky.to(json.total ? json.done / json.total : 0);
      } else if (json.phase === "measure") {
        call.leave();
        j.text = `${json.model}: speed`;
        runTitle(json.model, where, MEASURES[json.id] || json.task);
      } else if (json.phase === "task") {
        call.ask(json.model, json.task);
        runEasel.task(json.task);
        j.text = where;
        runTitle(json.model, where, left);
      } else {
        call.result(json);
        j.text = where;
        if (json.picture) runEasel.finished(json.picture, json.task);
        done = json.done;
        runTitle(json.model, where, json.suite === "A" ? saying.split("|") : left);
        runSky.to(json.done / json.total);
        if (json.suite !== "A" && (json.score != null || json.status === "unsupported" || json.status === "error")) {
          const nth = count[json.model + json.task] = (count[json.model + json.task] || 0) + 1;
          (ran[json.model] ??= {})[json.task + nth] = { suite: json.suite || "", points: json.score, why: json.reason, flag: json.flag, level: json.level, passed: json.passed };
        }
        const mark = json.status !== "ok" ? `<span class="muted">${json.status === "unsupported" ? "skipped" : esc(json.status)}</span>`
          : json.score == null ? `<span class="muted">measured</span>` : `<b class="${json.passed ? "ok" : "warn"}">${Math.round(json.score)}</b>`;
        $("#run-recent").insertAdjacentHTML("afterbegin", `<li><span>${esc(json.task)}</span>${mark}</li>`);
        $("#run-recent").children[6]?.remove();
      }
      renderJobs();
      return;
    }
    const atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
    log.textContent += text + "\n";
    if (atEnd) log.scrollTop = log.scrollHeight;
  }, ({ code, cancelled }) => {
    running(false);
    const v = verdict(ran), good = code === 0 && !cancelled;
    if (good) runSky.to(1);
    if (v) $("#run-verdict").innerHTML = verdictHTML(v, (good ? "" : "Stopped early, so this is only part of the picture. ") + call.summary());
    $("#run-verdict").hidden = !v;
    runTitle(good ? "All done" : cancelled ? "Stopped" : "Something went wrong", good ? "The sun has set." : cancelled ? `${done} finished tasks are saved.` : `Exit code ${code}. The technical log below says more.`);
    if (!v) $("#run-verdict").innerHTML = " ";  // keeps the closing line above
    setTimeout(runSummary);
    if (code === 0) loadGallery();
  }).then(() => { if (!state.jobs.run && !$("#run-now").hidden) { running(false); runSummary(); } });  // it never started: Euler is still building
}
$("#run-stop").addEventListener("click", () => invoke("bench_cancel", { job: "run" }));

// -- Gallery -------------------------------------------------------------------------------
const AREA_NAMES = { A: "Speed", B: "Quality", C: "Tool use", D: "Pixel art", E: "3D scenes", F: "Vector design" };
const TIER_EN = { "Meisterwerk": "Masterpiece", "Galerie-reif": "Gallery-ready", "Skizze": "Sketch", "Entwurf": "Draft" };
const MODE_EN = { on: "thinking on", off: "thinking off" };
const DEPTH_EN = { quick: "Quick", standard: "Standard", full: "Full" };

function areaBars(e) {
  return `<div class="areas">${Object.keys(AREA_NAMES).map(a => {
    const v = e.areas?.[a];
    return v == null ? `<i class="na" title="${AREA_NAMES[a]}: not tested"></i>`
      : `<i style="--h:${Math.max(4, v)}%" title="${AREA_NAMES[a]}: ${Math.round(v)}"></i>`;
  }).join("")}</div>`;
}
function whenText(r) {
  const [d, t] = (r.started || r.name.replace(/_/, " ").replace(/-(\d\d)-(\d\d)$/, ":$1")).split(" ");
  const date = new Date(d + "T00:00");
  const day = isNaN(date) ? d : date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  return `${day}${t ? " · " + t : ""}`;
}

async function loadRuns() {
  try {
    const lines = await bench(["runs", "--json"]);
    state.runs = lines.find(l => l.event === "runs")?.runs || [];
  } catch (e) { toast(String(e), true); state.runs = state.runs || []; }
  return state.runs;
}

async function loadGallery() {
  const box = $("#gallery-list");
  if (!state.runs) { box.innerHTML = `<div class="panel muted">Loading sessions …</div>`; hung = ""; }
  await loadRuns();
  renderGallery();
  renderBoard();
}

// The Vernissage: one session hangs on the wall, the others wait below. Which one is kept by its folder name.
let shownRun = null, hung = "";  // hung: what is on the wall, so the same pictures are not hung (and faded in) twice
const vnMark = e => logoOf(e.model) || `<i class="vn-dot" style="background:${familyColor(e.model)}"></i>`;
const vnName = e => window.modelName(e.model).name;

function renderGallery() {
  const box = $("#gallery-list"), runs = (state.runs || []).filter(r => r.kind !== "score");
  if (!runs.length) {
    hung = "";
    box.innerHTML = `<div class="vn-wall bare"><p>The walls are still empty.<br><a href="#" data-goto="run">Start a benchmark</a> and your models fill them.</p></div>`;
    return;
  }
  const before = shownRun;
  const r = runs.find(x => x.name === shownRun) || runs.find(x => x.works.length > 2) || runs[0];
  shownRun = r.name;
  const at = state.runs.indexOf(r);
  const facts = [DEPTH_EN[r.mode] || r.suite, `${r.attempts} attempts`, r.device.split(" · ")[0]].filter(Boolean).map(esc).join(" · ");
  const hang = r.works.length ? `<div class="vn-hang n${r.works.length}">${r.works.map((w, i) => `<button class="vn-work" data-work="${i}" style="--i:${i}">
      <span class="vn-frame"><img src="${w.img}" alt="${esc(w.title)}"></span>
      <span class="vn-label"><b>${esc(w.title)}</b><span>${esc(vnName(w))}</span></span></button>`).join("")}</div>`
    : `<p class="vn-words">No pictures in this session. The models solved ${r.entries.some(e => e.areas?.B != null) ? "logic, code and text" : "speed and tool"} tasks. Their points are below${r.report ? ", every answer is in the report" : ""}.</p>`;
  const artists = r.entries.map(e => {
    const areas = Object.keys(AREA_NAMES).filter(a => e.areas?.[a] != null);
    return `<li><span class="vn-who">${vnMark(e)}<span><b>${esc(vnName(e))}</b><small>${[MODE_EN[e.mode], e.quant].filter(Boolean).map(esc).join(" · ")}</small></span></span>
      <span class="vn-areas">${areas.map(a => `<span><small>${AREA_NAMES[a]}</small><i><i style="width:${Math.min(100, e.areas[a])}%"></i></i><b>${Math.round(e.areas[a])}</b></span>`).join("")}</span>
      <span class="vn-sum"><strong>${e.score == null ? "–" : Math.round(e.score)}</strong><small>${e.tasks_total ? `${e.tasks_passed ?? 0} of ${e.tasks_total} solved` : "speed only"}${e.decode_tps ? `<br>${Math.round(e.decode_tps)} tok/s` : ""}${e.skipped ? `<br>${e.skipped} not supported` : ""}${e.timeouts ? `<br>${e.timeouts} out of time` : ""}</small></span></li>`; }).join("");
  const past = runs.filter(x => x !== r).map(x => `<li><button data-show="${esc(x.name)}">
      <span class="vn-when"><b>${esc(whenText(x))}</b><small>${[DEPTH_EN[x.mode] || x.suite, !x.finished && "incomplete"].filter(Boolean).map(esc).join(" · ")}</small></span>
      <span class="vn-cast">${x.entries.slice(0, 6).map(e => `<span title="${esc(e.model)}">${vnMark(e)}</span>`).join("")}<small>${x.entries.length === 1 ? esc(vnName(x.entries[0])) : x.entries.length ? `${x.entries.length} models` : "no points yet"}</small></span>
      <span class="vn-mini">${x.works.slice(0, 4).map(w => `<img src="${w.img}" alt="" loading="lazy">`).join("")}</span></button></li>`).join("");
  const html = `<section class="vn-wall${before === r.name && hung ? " still" : ""}" aria-label="Pictures of this session">
      <header><div><h2>${esc(whenText(r))}</h2><p>${facts}${r.finished ? "" : ` · <span class="vn-cut" title="Stopped before the end. Finished attempts are saved, the numbers cover what ran.">incomplete</span>`}</p></div>
        <div class="actions">${r.duels.length ? `<button data-duel="${at}" title="Replay two models side by side">Duel</button>` : ""}
          ${r.report ? `<button class="primary" data-open="${esc(r.report)}">Open report</button>` : `<button data-report="${at}" title="Builds the report from the finished attempts">Create report</button>`}</div></header>
      ${hang}</section>
    ${artists ? `<section class="vn-artists"><h2>The artists</h2><ol>${artists}</ol></section>` : ""}
    ${r.duel_pages.length ? `<p class="vn-duels">Recorded duels: ${r.duel_pages.map(d => `<button class="link" data-open="${esc(d.path)}">${esc(r.duels.find(x => x.task === d.task)?.title ?? d.task)}</button>`).join(" ")}</p>` : ""}
    ${past ? `<section class="vn-past"><h2>Other sessions</h2><ol>${past}</ol></section>` : ""}`;
  const key = html.replace("vn-wall still", "vn-wall");
  if (key === hung) return;
  hung = key;
  box.innerHTML = html;
}

// Small pictures are pixel art: enlarge them with hard edges.
for (const box of [$("#gallery-list"), $("#vn-dlg")]) box.addEventListener("load", e => { if (e.target.tagName === "IMG" && e.target.naturalWidth && !e.target.closest(".vn-who, .vn-cast, #vn-by")) e.target.classList.toggle("px", e.target.naturalWidth <= 96); }, true);

// Step closer: one picture large, with arrow keys through the room.
let vnAt = 0;
const vnWorks = () => state.runs.find(r => r.name === shownRun)?.works ?? [];
function vnShow(i) {
  const all = vnWorks(), w = all[vnAt = (i + all.length) % all.length];
  if (!w) return;
  $("#vn-img").src = w.img; $("#vn-img").alt = w.title; 
  $("#vn-title").textContent = w.title;
  $("#vn-by").innerHTML = `${vnMark(w)}${esc(vnName(w))}`;
  $("#vn-points").textContent = w.score == null ? "" : `${Math.round(w.score)} of 100 points from the automatic check`;
  $("#vn-prev").hidden = $("#vn-next").hidden = all.length < 2;
  if (!$("#vn-dlg").open) $("#vn-dlg").showModal();
}
$("#vn-prev").addEventListener("click", () => vnShow(vnAt - 1));
$("#vn-next").addEventListener("click", () => vnShow(vnAt + 1));
$("#vn-x").addEventListener("click", () => $("#vn-dlg").close());
$("#vn-dlg").addEventListener("click", e => { if (e.target === e.currentTarget) e.currentTarget.close(); });
$("#vn-dlg").addEventListener("keydown", e => { if (e.key === "ArrowRight") vnShow(vnAt + 1); if (e.key === "ArrowLeft") vnShow(vnAt - 1); });

$("#gallery-refresh").addEventListener("click", loadGallery);
$("#gallery-list").addEventListener("click", async e => {
  const work = e.target.closest("[data-work]"), other = e.target.closest("[data-show]");
  if (work) return vnShow(+work.dataset.work);
  if (other) { shownRun = other.dataset.show; hung = ""; renderGallery(); $("main").scrollTo({ top: 0 }); return; }
  const open = e.target.closest("[data-open]");
  if (open) return invoke("open_report", { path: open.dataset.open }).catch(err => toast(String(err), true));
  const rep = e.target.closest("[data-report]");
  if (rep) {
    const r = state.runs[+rep.dataset.report];
    rep.disabled = true; rep.textContent = "Creating …";
    try {
      await bench(["report", r.dir, "--no-open"]);
      await loadGallery();
      const fresh = state.runs.find(x => x.name === r.name);
      if (fresh?.report) invoke("open_report", { path: fresh.report });
    } catch (err) { toast(String(err), true); rep.disabled = false; rep.textContent = "Create report"; }
    return;
  }
  const d = e.target.closest("[data-duel]");
  if (d) openDuel(state.runs[+d.dataset.duel]);
});

// -- Duel ----------------------------------------------------------------------------------
let duelRun = null;
const artistLabel = a => { const [m, mode] = a.split("@"); return `${m} · ${MODE_EN[mode] || mode}`; };
function fillDuelArtists() {
  const d = duelRun.duels.find(x => x.task === $("#duel-task").value) || duelRun.duels[0];
  const opts = d.artists.map(a => `<option value="${esc(a)}">${esc(artistLabel(a))}</option>`).join("");
  $("#duel-a").innerHTML = opts; $("#duel-b").innerHTML = opts;
  $("#duel-a").selectedIndex = 0; $("#duel-b").selectedIndex = Math.min(1, d.artists.length - 1);
}
function openDuel(run) {
  duelRun = run;
  $("#duel-task").innerHTML = run.duels.map(d => `<option value="${esc(d.task)}">${esc(d.title)}</option>`).join("");
  fillDuelArtists();
  $("#duel-dlg").showModal();
}
$("#duel-task").addEventListener("change", fillDuelArtists);
$("#duel-cancel").addEventListener("click", () => $("#duel-dlg").close());
$("#duel-go").addEventListener("click", async () => {
  const a = $("#duel-a").value, b = $("#duel-b").value;
  if (a === b) return toast("Pick two different artists.", true);
  const go = $("#duel-go");
  go.disabled = true; go.textContent = "Preparing …";
  try {
    const args = ["duel", duelRun.dir, "--task", $("#duel-task").value, "--models", `${a},${b}`, "--no-open", "--json", "--lang", "en"];
    if ($("#duel-names").checked) args.push("--names");
    const res = (await bench(args)).find(l => l.path);
    await invoke("open_report", { path: res.path });
    $("#duel-dlg").close();
    loadGallery();
  } catch (err) { toast(String(err), true); }
  go.disabled = false; go.textContent = "Open duel";
});

// -- Leaderboard ---------------------------------------------------------------------------
const board = { depth: "deep", area: "all" };
for (const [id, key] of [["#board-depth", "depth"], ["#board-area", "area"]]) {
  $(id).addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    $$(id + " button").forEach(x => x.classList.toggle("on", x === b));
    board[key] = b.dataset[key];
    renderBoard();
  });
}

function renderBoard() {
  const box = $("#board-table");
  if (!state.runs) { box.innerHTML = skeleton(6); return; }
  // One session per (device, model, thinking mode): the one that tested most areas, the newest of those. Runs come newest first.
  const tested = e => Object.keys(AREA_NAMES).filter(a => e.areas?.[a] != null).length;
  const seen = new Map();
  for (const r of state.runs) {
    if (r.kind !== "run" || (board.depth === "quick") !== (r.mode === "quick")) continue;
    for (const e of r.entries) {
      const key = `${r.device}|${e.model}|${e.mode}`;
      if (!seen.has(key) || tested(e) > tested(seen.get(key))) seen.set(key, { ...e, run: r });
    }
  }
  const val = e => board.area === "all" ? e.score : e.areas?.[board.area];
  const full = e => Object.keys(AREA_NAMES).every(a => e.areas?.[a] != null);
  let rows = [...seen.values()].filter(e => val(e) != null);
  // Overall: more areas tested ranks first, so one lucky task cannot top the board.
  rows.sort((x, y) => (board.area === "all" ? tested(y) - tested(x) : 0) || val(y) - val(x));
  if (!rows.length) {
    box.innerHTML = `<div class="panel empty"><b>Nothing to rank yet</b>${board.area === "all" ? "" : AREA_NAMES[board.area] + " was not tested in these sessions. "}
      Run a benchmark with this depth under <a href="#" data-goto="run">Benchmark</a>.</div>`;
    return;
  }
  // Two models share a rank when the tasks both did cannot tell them apart. Speed is measured, there every gap counts.
  const cut = e => board.area === "all" && !full(e);
  const level = (x, y) => {
    if (board.area === "A" || cut(x) || cut(y)) return false;
    const keys = Object.keys(x.points || {}).filter(k => y.points?.[k] && (board.area === "all" || x.points[k].suite === board.area));
    return keys.length > 0 && !clearLead(keys.map(k => x.points[k].points - y.points[k].points));
  };
  let lead = 0;
  const rank = new Map(rows.map((e, i) => { if (i && !level(rows[lead], e)) lead = i; return [e, lead + 1]; }));
  const tied = e => rows.some(x => x !== e && rank.get(x) === rank.get(e));
  const missing = e => "Not tested in: " + Object.keys(AREA_NAMES).filter(a => e.areas?.[a] == null).map(a => AREA_NAMES[a]).join(", ");
  const about = e => [MODE_EN[e.mode], e.quant, e.decode_tps && Math.round(e.decode_tps) + " tok/s", e.skipped && e.skipped + " skipped", tied(e) && "level"].filter(Boolean).map(esc).join(" · ");
  const partial = e => board.area === "all" && !full(e) ? badge("tight", "partial", missing(e)) : "";
  const color = e => familyColor(e.model);
  const mark = e => logoOf(e.model).replace("<img", `<img class="mark"`);
  const open = e => e.run.report ? ` data-open="${esc(e.run.report)}" title="Open the session of ${esc(whenText(e.run))}, ${esc(e.run.device)}"` : ` disabled title="${esc(whenText(e.run))}, ${esc(e.run.device)}"`;
  const others = rows.slice(3);
  const ranks = list => list.length ? `<ol class="ranks">${list.map(e => { const v = val(e);
    return `<li><button${open(e)}><em>${cut(e) ? "–" : rank.get(e)}</em><span class="who"><b>${mark(e)}${esc(e.model)}</b><span>${about(e)}</span></span>
      <span class="bar"><i style="width:${Math.min(100, v)}%;background:${color(e)}"></i></span><strong>${Math.round(v)}</strong>${areaBars(e)}</button></li>`; }).join("")}</ol>` : "";
  // The winner stands in the middle. The height of a step is the score.
  const top = rows.slice(0, 3), order = [1, 0, 2].filter(i => top[i]);
  box.innerHTML = `<div class="podium">${order.map(i => { const e = top[i], v = val(e);
      return `<button class="step p${i + 1}" style="--c:${color(e)};--v:${Math.min(100, v)}"${open(e)}><span class="who">${mark(e)}<b>${esc(e.model)}</b><span>${about(e)}</span>${partial(e)}</span>
        <span class="block"><strong>${Math.round(v)}</strong><em>${cut(e) ? "" : rank.get(e)}</em></span></button>`; }).join("")}</div>
    ${rows.some(tied) ? `<p class="muted small">Models with the same rank are level: on the tasks both did, the gap is too small to call a winner.</p>` : ""}
    ${ranks(others.filter(e => !cut(e)))}${others.some(cut) ? `<h2 class="cut">Tested in part, not ranked</h2>${ranks(others.filter(cut))}` : ""}`;
}
$("#board-table").addEventListener("click", e => {
  const b = e.target.closest("[data-open]");
  if (b) invoke("open_report", { path: b.dataset.open }).catch(err => toast(String(err), true));
});

// -- Live canvas (easel) --------------------------------------------------------------------
// The MCP server writes the canvas state on every change; the app reads it while a job runs.
let easelPath = null;
async function getEaselPath() {
  if (easelPath === null) {
    try { easelPath = (await bench(["canvas", "--where"])).find(l => l.event === "easel")?.path || ""; }
    catch { easelPath = ""; }
  }
  return easelPath;
}
function drawEasel(cv, st) {
  const w = st.width, h = st.height, px = Math.max(1, Math.floor(256 / Math.max(w, h)));
  if (cv.width !== w * px || cv.height !== h * px) { cv.width = w * px; cv.height = h * px; }
  const ctx = cv.getContext("2d");
  ctx.clearRect(0, 0, cv.width, cv.height);
  st.grid.forEach((row, y) => [...row].forEach((ch, x) => {
    const c = st.palette[ch];
    if (c) { ctx.fillStyle = c; ctx.fillRect(x * px, y * px, px, px); }
  }));
}
function liveEasel(root) {
  let timer = null, since = 0, lastT = 0, task = "", turn = 0;
  /** A picture of the core, as large as it fits. Small ones are pixel art and keep their hard edges. */
  const picture = (src, text) => {
    const mine = ++turn, img = new Image();
    img.onload = () => {
      if (mine !== turn) return;  // something newer is shown by now
      cv.width = img.naturalWidth; cv.height = img.naturalHeight;
      cv.classList.toggle("smooth", img.naturalWidth > 200);
      cv.getContext("2d").drawImage(img, 0, 0);
      root.classList.add("on"); cap.textContent = text;
    };
    img.src = src;
  };
  const painted = st => st.grid.some(row => [...row].some(ch => st.palette[ch]));
  const cv = $("canvas", root), cap = $(".live-cap", root);
  return {
    async start() {
      this.stop();
      since = Date.now() / 1000 - 1;
      lastT = 0;
      this.clear();
      const path = await getEaselPath();
      if (!path) return;
      const tick = async () => {
        try {
          const st = await invoke("easel_state", { path });
          if (st && st.time >= since && st.time !== lastT && (st.image || st.grid)) {
            lastT = st.time;
            // Every task begins with an empty canvas: the last picture stays until there is something new to see.
            if (st.image) { root.classList.add("live"); picture(st.image, `${task || "Live"} · ${st.steps} shape${st.steps === 1 ? "" : "s"}`); }
            else if (painted(st)) {
              turn++;
              cv.classList.remove("smooth");
              drawEasel(cv, st);
              root.classList.add("on", "live");
              cap.textContent = `${task || "Live"} · step ${st.steps}`;
            }
          }
        } catch { /* file busy while it is replaced: next tick */ }
        timer = setTimeout(tick, 300);
      };
      tick();
    },
    task(name) { task = name; },
    /** The graded work, also for drawings that never touch the canvas (icons and logos). */
    finished(src, name) { since = Date.now() / 1000; root.classList.remove("live"); picture(src, `Finished: ${name}`); },
    /** The next model: nothing of the one before stays. */
    clear() { turn++; task = ""; since = Math.max(since, Date.now() / 1000 - 1); root.classList.remove("on", "live"); cap.textContent = ""; },
    stop() { clearTimeout(timer); timer = null; },
  };
}
const runEasel = liveEasel($("#run-now .live-easel"));

// -- Updates: asks GitHub once a day, installs only after a click -------------------------------
async function lookForUpdate() {
  const b = $("#update");
  try {
    const e = (await invoke("bench_json", { args: ["update", "--check", "--json"] })).at(-1);
    if (!e?.new) return;
    b.textContent = `Update to ${e.version}`; b.hidden = false;
    b.onclick = async () => {
      if ($$("#jobs > *").length) return toast("Something is still running. Update when it is done.", true);
      b.disabled = true; b.textContent = "Downloading …";
      try { b.textContent = (await invoke("bench_json", { args: ["update", "--json"] })).at(-1).message; }
      catch (x) { toast(String(x), true); b.textContent = `Update to ${e.version}`; b.disabled = false; }
    };
  } catch { /* no connection: the next start asks again */ }
}
setTimeout(lookForUpdate, 4000);

// The installed app brings the command `hokusai` for the terminal along.
invoke("bench_json", { args: ["shortcut", "--json"] }).then(all => {
  const e = all.at(-1);
  if (e?.new) toast(e.known ? "New: type hokusai in a terminal to use Volta there." : `Volta also runs in the terminal: ${e.path}. Add its folder to your PATH to type only hokusai.`);
}).catch(() => {});

// -- Start ---------------------------------------------------------------------------------
invoke("app_info").then(i => {
  const el = $("#core-info");
  const held = {}; // which part has a model in the memory
  window.showStat = (mine, free, who = "euler") => {
    held[who] = mine;
    const model = held.volta || held.euler;
    el.classList.toggle("held", !!model);
    if (!model) return void (el.textContent = `Version ${i.version}`);
    // The model as a small card: name, build, and how full the memory is.
    const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
    const { name, build } = window.modelName(model), total = state.profile?.memory?.ram_total_mb;
    const bar = make("i", { className: "held-bar" + (free && free < 1500 ? " low" : "") }, make("i"));
    const away = model.includes("@"); // on another PC: the memory here says nothing about it
    if (away) free = 0;
    if (free && total) bar.firstChild.style.width = `${Math.min(100, Math.max(2, (1 - free / total) * 100))}%`;
    el.replaceChildren(make("span", { className: "held-top" }, window.makerLogo(model), make("span", {}, make("b", { textContent: name, title: model }), make("span", { className: "held-build", textContent: away ? "On the other PC" : build ? `${build}, loaded` : "Loaded" }))),
      ...(free && total ? [bar] : []),
      make("span", { className: "held-row" }, make("span", { textContent: free ? `${(free / 1024).toFixed(1)} GB free` : "" }),
        make("button", { type: "button", className: "unload", textContent: "Unload", title: "Take the model out of the memory. The next order loads it again.", onclick: () => (held.volta ? window.volta : window.euler).unload() })));
  };
  window.showStat(null);
  el.title = `Core: ${i.bench}\nWorking folder: ${i.workdir}`;
});
renderFiles();
loadProfile();

loadLogos();

// -- Where to start: three ways into the app, on My PC until the user hides them. ------------------
$("#start").hidden = !!localStorage.getItem("start hidden");
$("#start-x").addEventListener("click", () => { localStorage.setItem("start hidden", "1"); $("#start").hidden = true; });
$$("select:not([hidden])").forEach(window.dropdown); // hidden ones have a menu of their own

// -- The names: a short story behind each part, only when somebody asks --------------------------
const WHY = {
  darwin: ["Darwin", '<path d="M1.800 6.500c2 0 2.300-2.200 4.200-2.200s2.200 2.200 4.100 2.200 2.200-2.200 4.100-2.200M1.800 11.500c2 0 2.300-2.200 4.200-2.200s2.200 2.200 4.100 2.200 2.200-2.200 4.100-2.200"/>', "Charles Darwin saw that finches on different islands had different beaks, each one suited to the food there. No beak is the best everywhere. It is the same with AI models: this part finds the one that suits your device."],
  volta: ["Volta", '<path d="M3.500 4h9M5 7h6M3.500 10h9M5 13h6"/>', "Alessandro Volta presented the first true battery in 1800: a stack of metal discs and wet cloth that gave steady current on a table. Here, the power also sits on your own desk."],
  kepler: ["Kepler", '<ellipse cx="8" cy="8" rx="6.500" ry="4.200"/><circle cx="5" cy="8" r="1.300"/>', "Johannes Kepler expected circular orbits until precise measurements said otherwise. He gave up the circle and found the ellipse. This part works the same way: measured, not guessed."],
  euler: ["Euler", '<path d="M8 1.800l5.500 3.100v6.200L8 14.200l-5.500-3.100V4.900zM8 8v6.200M8 8l5.500-3.100M8 8L2.500 4.900"/>', "Leonhard Euler found that corners minus edges plus faces equals 2 for every closed solid without holes. The rule still helps to check 3D models. This studio builds solids, so it carries his name."],
};
$$("[data-why]").forEach(b => b.addEventListener("click", () => {
  const [name, icon, text] = WHY[b.dataset.why];
  $("#why").innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${icon}</svg><h2>Why ${name}?</h2><p>${text}</p><form method="dialog"><button>Close</button></form>`;
  $("#why").showModal();
}));
