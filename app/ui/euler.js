// Euler page: talks to `bench euler` (one running process) and shows the object it builds.
"use strict";

window.euler = (() => {
  const { invoke } = window.__TAURI__.core, { listen } = window.__TAURI__.event;
  const el = id => document.getElementById("eu-" + id);
  const make = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };
  const IDEAS = ["Build a red racing car", "Build a small robot with one eye", "Build a wizard hat", "Build a hot air balloon"];
  const START = { auto: "Euler finds a start", free: "Build freely" };
  const PHASE = { load: "Loading the model", think: "Planning the parts", build: "Putting it together", repair: "Fixing what did not fit",
    write: "Writing the first draft", improve: "Working on it", run: "Building it in Blender", look: "Looking at the result", choose: "Comparing the drafts" };
  const RIPPLE = `<span class="eu-ripple" aria-hidden="true"><svg viewBox="0 0 68 14"><path d="M-8.500 7c4.250 0 4.250-5 8.500-5s4.250 10 8.500 10S12.750 2 17 2s4.250 10 8.500 10S29.750 2 34 2s4.250 10 8.500 10S46.750 2 51 2s4.250 10 8.500 10S63.750 2 68 2"/></svg></span>`;
  const nice = name => { const n = name.replace(/_/g, " "); return n[0].toUpperCase() + n.slice(1); };
  let running = false, working = false, info = null, object = null, names = [], view = null, gone = null, picked = null, waiting = false, restarted = false, drafts = [], agreed = false, warned = false, passing = false, phase = "write";

  const say = (text, cls = "") => { el("say").className = "eu-say " + cls; el("say").textContent = text; };
  // The sea stands for the memory of this PC: it rises while a model loads and falls when it leaves.
  let water = null, dry = 0;
  const tide = (free, total) => {
    if (!free || !total) return;
    clearTimeout(dry);
    const used = 1 - free / total;
    if (water) water.to(used); else { water = window.sea(el("sea"), used, true); el("sea").classList.add("on"); }
  };
  const ebb = (after = 0) => {
    clearTimeout(dry);
    if (water) dry = setTimeout(() => { el("sea").classList.remove("on"); const w = water; water = null; setTimeout(() => w.stop(), 1000); }, after);
  };
  const work = (phase, extra = "") => {
    say("");
    el("say").innerHTML = RIPPLE;
    el("say").append(make("span", { textContent: PHASE[phase] + (extra ? " · " + extra : " …") }));
  };

  /** Free building is for large models, and the code should be locked in. Says so once before it starts. False: the user decides first. */
  function mayBuildFreely(model, go) {
    if (el("start").value !== "free" && !object?.free) return true;
    const small = !model.free && !warned, open = !info.locked && !agreed;
    if (!small && !open) return true;
    const text = [small && (model.rank > 2 ? "This model is small. Free building often fails with it, templates work better." : "Free building was not tested with this model. Templates are the safer way."),
      open && "Euler runs code that the model writes. On this system it cannot be locked in, so it could reach your files and the internet."].filter(Boolean).join(" ");
    say("", "ask");
    el("say").append(make("span", { textContent: text }),
      ...(object ? [] : [make("button", { type: "button", textContent: "Use a template", onclick: () => { el("start").value = "auto"; picks(); go(); } })]),
      make("button", { type: "button", textContent: open ? "I understand, build freely" : "Build freely anyway", onclick: () => { if (small) warned = true; if (open) agreed = true; go(); } }));
    return false;
  }

  function empty() {
    const chips = list => make("div", { className: "eu-chips" }, ...list.map(([textContent, onclick]) => make("button", { type: "button", textContent, onclick })));
    el("empty").replaceChildren(make("h2", { textContent: "What should Euler build?" }),
      chips(IDEAS.map(t => [t, () => { el("text").value = t; el("text").focus(); }])));
    if (info?.objects.length) el("empty").append(make("small", { textContent: "Your objects" }),
      chips(info.objects.slice(0, 8).map(o => [o.title, () => send({ op: "open", id: o.id })])));
  }

  // -- Pickers: the select keeps the value, this menu is what people see -----------------------
  let open = null;
  const choose = (id, value) => { el(id).value = value; menu(null); picks(); el("text").focus(); };
  const option = (id, value, inner, cls = "") => {
    const b = make("button", { type: "button", className: "eu-opt " + cls + (el(id).value === value ? " on" : ""), innerHTML: inner, onclick: () => choose(id, value) });
    b.setAttribute("aria-pressed", el(id).value === value);
    return b;
  };
  const short = name => name.replace(/[-_](it|ud)(?=[-_]|$)/gi, "").replace(/[-_]i?q\d\w*$/i, "");
  const line = (title, sub) => `<span><b>${esc(title)}</b><small>${esc(sub)}</small></span>`;
  function modelMenu() {
    const local = m => state.profile?.models?.find(x => x.name === m.name), tile = m => modelTile({ id: m.name, params: local(m)?.params });
    const sub = m => m.blocked ? "Format not supported" : !m.fits ? `Needs ${Math.ceil(m.need_mb / 1024)} GB free` : m.tight ? "Tight, close other apps" : `Uses ${Math.ceil(m.need_mb / 1024)} GB`;
    const best = info.models.find(m => m.name === info.best), rest = info.models.filter(m => m !== best);
    const row = m => option("model", m.name, tile(m) + line(short(m.name), [sub(m), local(m)?.quant].filter(Boolean).join(" · ")), m.fits ? "" : "dim");
    const group = (title, list) => list.length ? [make("h3", { textContent: title }), make("div", { className: "eu-grid" }, ...list.map(row))] : [];
    return [...(best ? [make("h3", { textContent: "Our pick" }), option("model", best.name, tile(best) + line(short(best.name), "The best tested model that fits right now"), "big")] : []),
      ...group("Also good", rest.filter(m => m.tested && m.fits)), ...group("Not tested with Euler", rest.filter(m => !m.tested && m.fits)), ...group("Needs more free memory", rest.filter(m => !m.fits && !m.blocked)), ...group("Does not run here", rest.filter(m => m.blocked))];
  }
  function startMenu() {
    const model = info.models.find(m => m.name === el("model").value), bold = model?.free && info.locked;
    const find = make("input", { type: "search", placeholder: `Search ${info.starts.length} starting points` }), list = make("div", { className: "eu-names" });
    const fill = () => list.replaceChildren(...info.starts.filter(n => nice(n).toLowerCase().includes(find.value.trim().toLowerCase())).map(n => option("start", n, esc(nice(n)), "name")));
    find.setAttribute("aria-label", "Search starting points");
    find.oninput = fill;
    find.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); list.firstChild?.click(); } };
    fill();
    return [make("h3", { textContent: "Our pick" }), option("start", "auto", line(START.auto, bold ? "Builds freely with this model, animals by rules" : "It looks for the closest start to your sentence"), "big"),
      option("start", "free", line(START.free, model?.free ? "The model writes the Blender code itself. Takes minutes" : "Meant for Qwen4 35B or larger. Often fails with small models"), "big"), make("h3", { textContent: "Start from" }), find, list];
  }
  function menu(id) {
    open = id;
    el("menu").hidden = !id;
    for (const k of ["model", "start"]) el(k + "-b").setAttribute("aria-expanded", k === id);
    if (id) { el("menu").replaceChildren(...(id === "model" ? modelMenu() : startMenu())); el("menu").scrollTop = 0; }
  }
  function picks() {
    if (!info) return;
    const start = el("start").value, model = el("model").value;
    el("start-b").textContent = START[start] ?? nice(start);
    el("model-b").textContent = model ? short(model) : "No model";
    el("model-b").disabled = !model;
    if (open) menu(open);
  }
  for (const id of ["model", "start"]) el(id + "-b").addEventListener("click", () => { if (info) menu(open === id ? null : id); else open = id; /* opens when the list is here */ });
  document.addEventListener("pointerdown", e => { if (open && !el("box").contains(e.target)) menu(null); });
  document.addEventListener("keydown", e => { if (open && e.key === "Escape") { const b = el(open + "-b"); menu(null); b.focus(); } });

  const plan = window.scaffold(el("plan"));
  function controls() {
    el("send").textContent = working ? "Stop" : object ? "Change" : "Build";
    el("send").className = working ? "danger" : "primary";
    el("text").placeholder = !object ? "Build a …" : picked ? `What should be different about: ${nice(picked)}?` : "What should be different? For example: make the roof blue";
    el("start-b").hidden = !!object;
    if (working) menu(null);
    for (const id of ["new", "undo", "save"]) { el(id).hidden = !object; el(id).disabled = !!working; }
    el("undo").disabled = !!working || !object || object.version < 2;
    el("empty").hidden = !!object || !!working;
    el("enough").hidden = !working || !drafts.length;
    if (working === "make" && !drafts.length) plan.start(); else plan.stop();
    el("gl").classList.toggle("busy", !!object && ["change", "detail"].includes(working));
    el("level").disabled = !!working || !!object?.free;
    el("chip").hidden = !!object?.free;
    if (!object) { el("title").textContent = "Euler"; el("facts").textContent = "Create 3D game assets"; }
    wave.busy(!!working);
  }

  /** Animals follow rules: every proportion is a slider, no model needed. */
  function sliders() {
    const send1 = (field, value) => send({ op: "set", field, value });
    const row = c => {
      if (c.type === "range") {
        const value = make("span", { textContent: c.value }), input = make("input", { type: "range", min: c.min, max: c.max, step: c.step, value: c.value, disabled: !!working });
        const fill = () => input.style.setProperty("--p", `${100 * (input.value - c.min) / (c.max - c.min)}%`);
        input.oninput = () => { value.textContent = input.value; fill(); };
        input.onchange = () => send1(c.name, +input.value);
        fill();
        return make("label", { className: "eu-range" }, nice(c.name), value, input);
      }
      const input = c.type === "choice" ? make("select", {}, ...c.options.map(o => new Option(nice(o), o))) : make("input", { type: c.type === "flag" ? "checkbox" : "color" });
      if (c.type === "flag") input.checked = c.value; else input.value = c.value;
      input.disabled = !!working;
      input.onchange = () => send1(c.name, c.type === "flag" ? input.checked : input.value.toLowerCase());
      return make("label", { className: c.type === "color" ? "eu-part" : "eu-pick" }, ...(c.type === "color" ? [input, nice(c.name)] : [nice(c.name), input]));
    };
    const of = (...types) => object.controls.filter(c => types.includes(c.type)).map(row);
    return [make("h3", { textContent: "Colors" }), ...of("color"), make("h3", { textContent: "Kind" }), ...of("choice", "flag"), make("h3", { textContent: "Shape" }), ...of("range")];
  }
  function moves(on = null) {
    const list = Object.keys(object?.rig?.motions ?? {});
    el("moves").hidden = !list.length;
    el("moves").replaceChildren(...["still", ...list].map(m => make("button", { type: "button", textContent: nice(m), className: (on ?? "still") === m ? "on" : "", onclick: () => { view.play(m); moves(m); } })));
  }

  function panel() {
    const seen = new Set(), parts = object?.controls ? [] : (object?.parts ?? []).filter(p => !seen.has(p.name) && seen.add(p.name)); // a pair is one part
    el("parts-title").hidden = !!object?.controls;
    el("parts").replaceChildren(...(working && !object ? [...names.map((n, i) => make("div", { className: "eu-part" + (i === names.length - 1 ? " new" : "") }, make("span", { textContent: nice(n) }))), ...[70, 52, 62].map(w => { const s = make("i", { className: "sk" }); s.style.width = w + "%"; return make("div", { className: "eu-part" }, s); })] : parts.map(p => {
      const color = make("input", { type: "color", value: p.color, title: "Change the color", disabled: !!working });
      color.setAttribute("aria-label", `Color of ${nice(p.name)}`);
      color.onchange = () => send({ op: "paint", part: p.name, color: color.value.toLowerCase() });
      const name = make("button", { type: "button", textContent: nice(p.name), title: "Point at this part", onclick: () => pick(picked === p.name ? null : p.name) });
      name.setAttribute("aria-pressed", picked === p.name);
      const more = make("button", { type: "button", className: "eu-more", textContent: "More detail", title: "Euler adds smaller parts to this one", disabled: !!working,
        onclick: () => { names = []; drafts = []; send({ op: "detail", part: p.name, model: el("model").value, trust: agreed }); pick(null); work("think"); } });
      return make("div", { className: "eu-part" + (picked === p.name ? " on" : "") }, color, name, ...(picked === p.name ? [more] : []));
    })));
    if (object?.controls) el("parts").replaceChildren(...sliders());
    const some = working ? drafts : object?.drafts?.length > 1 ? drafts : [];
    el("drafts-title").hidden = el("drafts").hidden = !some.length;
    el("drafts").replaceChildren(...some.map(d => {
      const on = working ? d === some.at(-1) : d.n === object.draft;
      const b = make("button", { type: "button", className: on ? "on" : "", disabled: !!working, title: d.faults ? "A part floats in this draft" : `Take draft ${d.n}`, onclick: () => send({ op: "take", draft: d.n }) },
        ...(d.shot ? [make("img", { src: d.shot, alt: "" })] : []), make("span", { textContent: d.n + (d.faults ? " !" : "") }));
      b.setAttribute("aria-label", `Draft ${d.n}`);
      b.setAttribute("aria-pressed", on);
      return b;
    }));
    if (!el("parts").children.length) el("parts").append(make("p", { textContent: "They appear here while Euler plans." }));
    if (working && !object) el("parts").lastChild.scrollIntoView({ block: "nearest" });
    const check = (ok, text, note = "") => make("div", { className: "eu-check" + (ok ? "" : " no") }, text, make("span", { textContent: note }));
    el("checks").replaceChildren(...(object ? [check(object.attached, object.attached ? "Every part attached" : "A part did not fit"),
      check(object.closed, object.closed ? "Closed meshes" : "Open mesh"), check(true, "Triangles", object.triangles.toLocaleString("en"))]
      : [make("p", { textContent: "Run by themselves after every build." })]));
    el("log").replaceChildren(...(object?.wishes ?? []).map(w => make("li", { textContent: w })));
  }
  function pick(name) {
    picked = name;
    view?.pick(name);
    panel();
    controls();
    if (name) el("text").focus();
  }

  // -- Process ------------------------------------------------------------------------------
  async function send(message) {
    if (message.op !== "hello") { working = message.op; controls(); panel(); }
    try {
      if (["make", "change", "detail"].includes(message.op) && !(await window.volta?.release())) throw window.volta.shares ? "This PC shares a model. Stop that on the Plugins page first." : "Volta is still working. Stop it first.";
      if (!running) {
        running = true;
        await invoke("bench_start", { job: "euler", args: ["euler"], talk: true }).catch(e => { if (!/already running/.test(e)) throw e; }); // this page was loaded again
      }
      await invoke("bench_send", { job: "euler", message });
    } catch (e) {
      working = running = false;
      say(String(e), "err");
      controls();
    }
  }

  const on = {
    hello(e) {
      const first = !info, keep = el("model").value, was = el("start").value || "auto";
      info = e;
      el("model").replaceChildren(...e.models.map(m => new Option(m.fits ? m.name + (m.tight ? " (tight, close other apps)" : "") : m.blocked ? `${m.name} (format not supported)` : `${m.name} (needs ${Math.ceil(m.need_mb / 1024)} GB free)`, m.name)));
      const best = e.models.some(m => m.name === keep) ? keep : e.best || e.models.find(m => m.fits)?.name;
      if (best) el("model").value = best;
      el("start").replaceChildren(...Object.entries(START).map(([v, t]) => new Option(t, v)),
        make("optgroup", { label: "Start from" }, ...e.starts.map(n => new Option(nice(n), n))));
      el("start").value = was;
      window.showStat?.(e.loaded, e.free_mb);
      picks();
      empty();
      if (first) {
        say("");
        if (waiting) { waiting = false; setTimeout(() => el("box").requestSubmit()); }
        if (!e.models.length) say("There is no model on this PC yet. Get one on the Models page.", "err");
        if (!e.engine) say("The AI engine is missing. Install it on the My PC page.", "err");
        if (!e.blender) say("Euler builds with Blender, and Blender is not installed on this PC. It is free at blender.org.", "err");
      }
    },
    tide(e) { tide(e.free_mb, e.total_mb); if (e.last) ebb(2600); },
    status(e) { if (["write", "improve"].includes(e.phase)) phase = e.phase; work(e.phase, e.phase === "load" ? e.model : ""); if (e.phase !== "load") ebb(); if (e.phase === "think") names = []; },
    start(e) { if (working === "change") { restarted = true; names = []; } },
    part(e) { names.push(e.name); plan.add(e.name); work("think", nice(e.name)); if (!object) panel(); },
    /** What the model writes above the part it is working on: its own words, nothing invented. */
    step(e) { work(phase, e.text); if (!drafts.length) plan.add(e.text); },
    draft(e) {
      if (e.n === 1) drafts = [];
      plan.stop();
      passing = true;
      view ??= viewer(el("gl"));
      view.show(e.parts, e.n > 1 || !!object, null);
      drafts.push({ n: e.n, faults: e.faults, shot: view.shot() });
      controls();
      panel();
    },
    object(e) {
      plan.stop();
      if (!e.drafts) drafts = [];
      else drafts = e.drafts.map(d => ({ ...d, shot: working === "open" || working === "undo" ? "" : drafts.find(x => x.n === d.n)?.shot }));
      const same = object?.id === e.id;
      passing = false;
      object = e;
      if (!e.parts.some(p => p.name === picked)) picked = null;
      el("title").textContent = e.title;
      el("facts").textContent = e.controls ? `Built from rules, version ${e.version}` : `${new Set(e.parts.map(p => p.name)).size} parts, version ${e.version}`;
      if (!e.free) wave.set(e.level);
      view ??= viewer(el("gl"));
      view.show(e.parts, same, e.rig);
      moves(view.playing);
      view.pick(picked);
      if (!same) el("shots").replaceChildren();
      while (el("shots").children.length >= Math.min(e.version, 7)) el("shots")[same && !["undo", "level", "take"].includes(working) ? "firstChild" : "lastChild"].remove();
      el("shots").append(make("img", { src: view.shot(), alt: `Version ${e.version}` }));
      say({ undo: "Back to the version before.", level: "Same object, new level of detail.", paint: "Painted.", detail: "More detail added. You can go deeper on the new parts too.", set: "Done. Move another slider, or say what to change.", change: restarted ? "I built it again from the start. Undo brings the old one back." : "Changed. What next?", open: "Welcome back. What should be different?" }[working]
        ?? (working === "take" ? "Taken. Tell me what to change." : e.free ? e.drafts.length > 1 ? `This is draft ${e.draft} of ${e.drafts.length}. You can take another one on the right, or tell me what to change.` : "Drag to look around, or tell me what to change." : e.start === "animal" ? "An animal, built from rules. Try Walk at the top, or the sliders on the right." : e.start ? `I started from a finished ${nice(e.start).toLowerCase()} and adapted it. Wrong idea? Choose another start for a new object.` : "Drag to look around, or tell me what to change."));
    },
    memory(e) { if (info?.loaded) window.showStat?.(info.loaded, e.free_mb); if (e.low) window.toast?.(window.lowMemory(e)); },
    saved(e) { say(`Saved as ${e.file} in ${e.folder}.`); },
    stopped() { ebb(); say("Stopped."); },
    error(e) { ebb(); say(e.message, "err"); },
    done(e) {
      if (e.op === "hello") return;
      if (e.op === "unload") say(e.why ? window.leftMemory(e.why) : "Unloaded. The memory is free again.");
      if (passing) { passing = false; drafts = []; view?.show(object?.parts ?? [], !!object, object?.rig); } // stopped: back to what was there
      working = restarted = false;
      controls();
      panel();
      send({ op: "hello" }); // free memory and saved objects have changed
    },
  };
  listen("bench://line", ({ payload }) => { if (payload.job === "euler" && payload.json) on[payload.json.event]?.(payload.json); });
  listen("bench://exit", ({ payload }) => {
    if (payload.job !== "euler") return;
    running = false;
    ebb();
    if (!info) { waiting = false; say("Euler could not start. Open this page again to retry.", "err"); }
    if (working) say("Euler stopped unexpectedly. Your saved objects are still there.", "err");
    working = false;
    controls();
    panel();
    window.showStat?.(null);
    gone?.();
  });

  const wave = window.detailWave(level => { if (object && !working && level !== object.level) send({ op: "level", level }); });
  el("chip").addEventListener("click", () => {
    el("pop").hidden = !el("pop").hidden;
    el("chip").setAttribute("aria-expanded", !el("pop").hidden);
    wave.wake();
  });
  el("box").addEventListener("submit", e => {
    e.preventDefault();
    if (working) return invoke("bench_send", { job: "euler", message: { op: "stop" } }).catch(() => {});
    const text = el("text").value.trim(), model = el("model").value;
    if (!text) return el("text").focus();
    if (!info) { waiting = true; return say("One moment, I am looking for your models. Then I start.", ""); }
    if (!model) return say(info ? "There is no model on this PC yet. Get one under Models." : "One moment, I am still looking for your models.", "err");
    const other = Object.values(window.eulerBlockers?.() ?? {})[0];
    if (other) return say(`Wait until this is done: ${other}. Only one model runs at a time.`, "err");
    const known = info.models.find(m => m.name === model);
    if (!mayBuildFreely(known ?? {}, () => el("box").requestSubmit())) return;
    el("text").value = "";
    names = []; drafts = [];
    send(object ? { op: "change", text, model, part: picked, trust: agreed } : { op: "make", text, model, level: wave.level, start: el("start").value, trust: agreed });
    work("think");
  });
  el("text").addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); if (!working) el("box").requestSubmit(); }
  });
  el("enough").addEventListener("click", () => { el("enough").hidden = true; invoke("bench_send", { job: "euler", message: { op: "enough" } }).catch(() => {}); });
  el("undo").addEventListener("click", () => send({ op: "undo" }));
  el("save").addEventListener("click", () => send({ op: "save" }));
  el("new").addEventListener("click", () => {
    object = picked = null;
    drafts = [];
    view?.show([], false);
    moves();
    el("shots").replaceChildren();
    say("");
    controls();
    panel();
    el("text").focus();
  });

  // -- 3D view ------------------------------------------------------------------------------
  function viewer(canvas) {
    const g = canvas.getContext("webgl", { antialias: true, alpha: true });
    if (!g) { say("This PC cannot show 3D in the app. Export GLB still works.", "err"); return { show() {}, pick() {}, play() {}, shot: () => "" }; }
    const calm = matchMedia("(prefers-reduced-motion: reduce)");
    const shader = (type, src) => { const s = g.createShader(type); g.shaderSource(s, src); g.compileShader(s); return s; };
    const prog = g.createProgram();
    g.attachShader(prog, shader(g.VERTEX_SHADER, `attribute vec3 p, n; uniform mat4 m, j; uniform vec3 c; uniform float k; varying vec3 N, W;
      void main() { vec3 w = (j * vec4((p - c) * k + c, 1.)).xyz; N = mat3(j) * n; W = w; gl_Position = m * vec4(w, 1.); }`));
    g.attachShader(prog, shader(g.FRAGMENT_SHADER, `precision highp float; varying vec3 N, W; uniform vec3 col, eye, foot; uniform float sh, dim;
      void main() {
        if (sh > 0.) { gl_FragColor = vec4(.03, .08, .15, smoothstep(1., .2, length((W.xy - foot.xy) / foot.z)) * sh); return; }
        vec3 n = normalize(N), l = normalize(vec3(.45, -.75, 1.)), v = normalize(eye - W);
        float d = max(dot(n, l), 0.), r = pow(1. - max(dot(n, v), 0.), 3.);
        gl_FragColor = vec4(col * (mix(vec3(.38, .43, .5), vec3(.62, .66, .7), n.z * .5 + .5) + vec3(.7, .67, .61) * d) + r * .06, 1.);
        if (dim > 0.) gl_FragColor.rgb = mix(gl_FragColor.rgb, vec3(.72, .75, .78), dim);
      }`));
    g.linkProgram(prog);
    g.useProgram(prog);
    const U = Object.fromEntries(["m", "j", "c", "k", "col", "eye", "foot", "sh", "dim"].map(u => [u, g.getUniformLocation(prog, u)]));
    const ap = g.getAttribLocation(prog, "p"), an = g.getAttribLocation(prog, "n");
    g.enableVertexAttribArray(ap);
    g.enableVertexAttribArray(an);
    g.enable(g.DEPTH_TEST);
    g.blendFunc(g.SRC_ALPHA, g.ONE_MINUS_SRC_ALPHA);
    const upload = (vert, tri) => {
      const v = g.createBuffer(), t = g.createBuffer();
      g.bindBuffer(g.ARRAY_BUFFER, v);
      g.bufferData(g.ARRAY_BUFFER, new Float32Array(vert), g.STATIC_DRAW);
      g.bindBuffer(g.ELEMENT_ARRAY_BUFFER, t);
      g.bufferData(g.ELEMENT_ARRAY_BUFFER, new Uint16Array(tri), g.STATIC_DRAW);
      return { v, t, n: tri.length };
    };
    let floor = null, parts = [], mid = [0, 0, 0], size = 1, yaw = .7, pitch = .38, zoom = 1, since = 0, drag = null, frame = 0, picked = null, rig = null, motion = "still", began = 0, flat = false;
    const ONE = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
    const times = (a, b) => ONE.map((_, i) => { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + i % 4] * b[(i >> 2) * 4 + k]; return s; });
    /** Where every joint stands at this moment: turned around its own point, then moved along with its parent. */
    const pose = now => {
      const tracks = rig?.motions[motion], out = {};
      if (!tracks) return out;
      for (const [name, j] of Object.entries(rig.joints)) { // parents come first
        const up = out[j.parent] ?? ONE, keys = tracks[name];
        if (!keys) { out[name] = up; continue; }
        const t = (now - began) / 1000 % keys.at(-1)[0], i = Math.max(1, keys.findIndex(k => k[0] >= t)), [t0, a] = keys[i - 1], [t1, b] = keys[i];
        const [x, y, z] = a.map((v, k) => (v + (b[k] - v) * (t - t0) / (t1 - t0)) * Math.PI / 180);
        const [cx, sx, cy, sy, cz, sz] = [x, y, z].flatMap(v => [Math.cos(v), Math.sin(v)]), p = j.at;
        const r = [cz * cy, sz * cy, -sy, 0, cz * sy * sx - sz * cx, sz * sy * sx + cz * cx, cy * sx, 0, cz * sy * cx + sz * sx, sz * sy * cx - cz * sx, cy * cx, 0, 0, 0, 0, 1];
        for (let k = 0; k < 3; k++) r[12 + k] = p[k] - r[k] * p[0] - r[4 + k] * p[1] - r[8 + k] * p[2];
        out[name] = times(up, r);
      }
      return out;
    };

    const draw = now => {
      frame = 0;
      const r = Math.min(devicePixelRatio || 1, 2), w = canvas.clientWidth * r | 0, h = canvas.clientHeight * r | 0;
      if (!w || !h) return;
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      g.viewport(0, 0, w, h);
      g.clearColor(0, 0, 0, 0);
      g.clear(g.COLOR_BUFFER_BIT | g.DEPTH_BUFFER_BIT);
      if (!parts.length) return;
      const asp = w / h, f = 2.6, low = flat ? 0 : Math.min(.6, el("box").offsetHeight / canvas.clientHeight + .08), D = size * 2.9 / (1 - low) / Math.min(asp, 1) / zoom, cp = Math.cos(pitch), sp = Math.sin(pitch);
      const F = [cp * Math.sin(yaw), -cp * Math.cos(yaw), sp], R = [Math.cos(yaw), Math.sin(yaw), 0]; // F points to the eye
      const Up = [F[1] * R[2] - F[2] * R[1], F[2] * R[0] - F[0] * R[2], F[0] * R[1] - F[1] * R[0]];
      const E = F.map((v, i) => v * D + mid[i] - Up[i] * low * D / f), dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
      const near = D * .05, far = D * 4, A = (far + near) / (near - far), B = 2 * far * near / (near - far), fx = f / Math.max(asp, .01);
      const tx = -dot(R, E), ty = -dot(Up, E), tz = -dot(F, E);
      g.uniformMatrix4fv(U.m, false, [fx * R[0], f * Up[0], A * F[0], -F[0], fx * R[1], f * Up[1], A * F[1], -F[1],
        fx * R[2], f * Up[2], A * F[2], -F[2], fx * tx, f * ty, A * tz + B, -tz]);
      g.uniform3fv(U.eye, E);
      const put = (q, c, k) => {
        g.bindBuffer(g.ARRAY_BUFFER, q.v);
        g.vertexAttribPointer(ap, 3, g.FLOAT, false, 24, 0);
        g.vertexAttribPointer(an, 3, g.FLOAT, false, 24, 12);
        g.bindBuffer(g.ELEMENT_ARRAY_BUFFER, q.t);
        g.uniform3fv(U.c, c);
        g.uniform1f(U.k, k);
        g.drawElements(g.TRIANGLES, q.n, g.UNSIGNED_SHORT, 0);
      };
      const joints = pose(now);
      let more = !!rig?.motions[motion];
      g.uniform1f(U.sh, 0);
      for (const p of parts) {
        const t = calm.matches || p.delay == null ? 1 : Math.min(1, Math.max(0, (now - since - p.delay) / 420));
        if (t < 1) more = true;
        if (t <= 0) continue;
        g.uniform3fv(U.col, p.col);
        g.uniform1f(U.dim, picked && picked !== p.name ? .72 : 0);
        g.uniformMatrix4fv(U.j, false, joints[p.joint] ?? ONE);
        put(p.buf, p.mid, 1 - (1 - t) ** 3 + Math.sin(t * Math.PI) * .12);
      }
      g.uniform1f(U.dim, 0);
      g.uniformMatrix4fv(U.j, false, ONE);
      g.enable(g.BLEND);
      g.depthMask(false);
      g.uniform1f(U.sh, .3);
      g.uniform3f(U.foot, mid[0], mid[1], size * 1.15);
      put(floor, [0, 0, 0], 1);
      g.depthMask(true);
      g.disable(g.BLEND);
      if (more) ask();
    };
    const ask = () => { frame ||= requestAnimationFrame(draw); };
    canvas.onpointerdown = e => { drag = [e.clientX, e.clientY]; canvas.setPointerCapture(e.pointerId); };
    canvas.onpointerup = canvas.onpointercancel = () => (drag = null);
    canvas.onpointermove = e => {
      if (!drag) return;
      yaw -= (e.clientX - drag[0]) * .009;
      pitch = Math.min(1.5, Math.max(-.3, pitch + (e.clientY - drag[1]) * .007));
      drag = [e.clientX, e.clientY];
      ask();
    };
    canvas.onwheel = e => { e.preventDefault(); zoom = Math.min(5, Math.max(.5, zoom * Math.exp(-e.deltaY * .0012))); ask(); };
    const seen = new ResizeObserver(ask); // the object stays above the message box, also when the slider opens
    seen.observe(canvas);
    seen.observe(el("box"));

    return {
      /** keep: the same object after a change, so the camera stays and only new or changed parts move in. */
      show(list, keep, bones = null) {
        rig = bones;
        if (!rig?.motions[motion]) motion = "still";
        const old = keep ? new Set(parts.map(p => p.key)) : new Set();
        for (const p of parts) { g.deleteBuffer(p.buf.v); g.deleteBuffer(p.buf.t); }
        const lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
        let step = 0;
        parts = list.map(p => {
          const a = [1e9, 1e9, 1e9], b = [-1e9, -1e9, -1e9];
          for (let i = 0; i < p.vert.length; i += 6) for (let k = 0; k < 3; k++) {
            a[k] = Math.min(a[k], p.vert[i + k]);
            b[k] = Math.max(b[k], p.vert[i + k]);
          }
          for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], a[k]); hi[k] = Math.max(hi[k], b[k]); }
          const key = p.color + p.vert.join();
          return { key, name: p.name, joint: p.joint, buf: upload(p.vert, p.tri), mid: a.map((v, k) => (v + b[k]) / 2), delay: old.has(key) ? null : 90 * step++,
            col: [1, 3, 5].map(i => parseInt(p.color.slice(i, i + 2), 16) / 255) };
        });
        if (list.length) {
          mid = lo.map((v, k) => (v + hi[k]) / 2);
          size = Math.max(.01, Math.hypot(...hi.map((v, k) => v - lo[k])) / 2);
          if (floor) { g.deleteBuffer(floor.v); g.deleteBuffer(floor.t); }
          const s = size * 1.2, corner = (x, y) => [mid[0] + x * s, mid[1] + y * s, 0, 0, 0, 1];
          floor = upload([...corner(-1, -1), ...corner(1, -1), ...corner(1, 1), ...corner(-1, 1)], [0, 1, 2, 0, 2, 3]);
        }
        if (!keep) { yaw = .7; pitch = .38; zoom = 1; }
        since = performance.now();
        ask();
      },
      pick(name) { picked = name; ask(); },
      play(name) { motion = name; began = performance.now(); ask(); },
      get playing() { return motion; },
      /** Small picture of the object as it stands now, for the list of versions. */
      shot() {
        const was = [yaw, pitch, zoom, picked, motion];
        [yaw, pitch, zoom, picked, motion] = [.7, .38, 1, null, "still"];
        cancelAnimationFrame(frame);
        flat = true;
        draw(1e12);
        flat = false;
        const c = document.createElement("canvas"), n = Math.min(canvas.width, canvas.height);
        c.width = c.height = 136;
        c.getContext("2d").drawImage(canvas, (canvas.width - n) / 2, (canvas.height - n) / 2, n, n, 0, 0, 136, 136);
        [yaw, pitch, zoom, picked, motion] = was;
        ask();
        return c.toDataURL("image/webp", .9);
      },
    };
  }

  return {
    enter() {
      controls();
      panel();
      if (!info) say("Looking for models …");
      if (!working) send({ op: "hello" });
      if (!object) el("text").focus();
    },
    /** The model leaves the memory, the object stays. */
    unload() {
      if (working) return say("Still building. Stop it first, then unload.", "err");
      if (running) send({ op: "unload" });
    },
    /** Before a measurement: end Euler so that its model leaves the memory. False while it builds. */
    async release() {
      if (working) return false;
      if (!running) return true;
      const end = new Promise(done => (gone = done));
      await invoke("bench_cancel", { job: "euler" });
      await end;
      gone = null;
      return true;
    },
  };
})();
