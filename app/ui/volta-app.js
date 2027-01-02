// Volta in the app: starts the core process, lets the user choose a folder, and hands events to the workspace (volta.js).
"use strict";
window.volta = (() => {
  const { invoke } = window.__TAURI__.core, { listen } = window.__TAURI__.event;
  const root = document.getElementById("page-volta");
  const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  const FRESH = ["Build a small quiz game for the browser", "Make a simple website about me", "Write a tool that sorts my photos by date"];
  const KNOWN = ["Explain this project to me", "Run the tests and repair what fails", "Find one real bug and show me why it is one"];
  let running = false, working = false, info = null, view = null, loaded = null, gone = null, dirs = null, entered = false, shares = false; // shares: another PC uses a model of this one

  let send = async message => {
    try {
      if (!running) {
        running = true;
        await invoke("bench_start", { job: "volta", args: ["volta", "--json"], talk: true }).catch(e => { if (!/already running/.test(e)) throw e; }); // this page was loaded again
      }
      await invoke("bench_send", { job: "volta", message });
    } catch (e) { running = working = false; fail(String(e)); }
  };
  // The sidebar holds the last three projects, with the newest chats of the open one. All others are on the start page.
  const FEW = 3;
  const side = document.getElementById("vo-side");
  let now = null;
  const go = m => { window.show?.("volta"); if (working) return window.toast?.("Volta is still working. Stop it first, or wait.", true); send(m); };
  function sidebar() {
    const row = (cls, text, title, onclick) => make("button", { type: "button", className: cls, textContent: text, title, onclick });
    const all = info?.recent ?? [], some = all.slice(0, FEW), at = view ? all.findIndex(p => p.path === now?.path) : -1;
    if (at >= FEW) some[FEW - 1] = all[at];
    side.replaceChildren(...some.flatMap(p => {
      const open = view && now?.path === p.path;
      return [row("vo-proj" + (open ? " on" : ""), p.name, p.path, () => (open ? window.show?.("volta") : go({ op: "open", project: p.path }))),
        ...(open ? now.chats.slice(0, FEW).map(c => row("vo-chat" + (c.id === now.chat ? " on" : ""), c.title, `${c.title}\n${ago(c.at)}`, () => (c.id === now.chat ? window.show?.("volta") : go({ op: "open", project: p.path, chat: c.id })))) : [])];
    }), ...(all.length > some.length ? [row("vo-proj add", `All projects (${all.length})`, "Every project, with a search", () => { if (working) return go(); window.show?.("volta"); every = true; choose(); sidebar(); root.querySelector(".vo-find")?.focus(); })] : []),
      row("vo-proj add", "+ New project", "New project, or a folder you already have", () => { if (working) return go(); window.show?.("volta"); every = false; choose(); sidebar(); }));
  }
  let leaving = false; // the user pressed Unload
  let next = null, free = 0; // the model that is loading, free memory in MB
  const unloadB = make("button", { type: "button", className: "vo-act", hidden: true, title: "Take the model out of the memory. The next order loads it again.", onclick: () => window.volta.unload() }, window.voltaSign("unload"), make("span", { textContent: "Unload" }));
  const stat = () => { unloadB.hidden = !loaded; window.showStat?.(loaded, free, "volta"); };
  const fail = message => { if (view) { view.on({ event: "error", message }); view.on({ event: "idle" }); } else window.toast?.(message, true); };

  // -- start page: new project, recent ones, any folder ----------------------------------------
  const ago = at => { const m = (Date.now() / 1000 - at) / 60; return m < 2 ? "just now" : m < 60 ? `${Math.round(m)} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : m < 2880 ? "yesterday" : `${Math.round(m / 1440)} days ago`; };
  let browsing = false, typed = "", every = false; // every: the whole list of projects is open
  function choose() {
    view = null;
    const open = path => send({ op: "open", project: path });
    const row = (name, note, go, side = "") => make("button", { type: "button", className: "vo-dir", onclick: go }, make("b", { textContent: name }), make("span", { textContent: note }), ...(side ? [make("small", { textContent: side })] : []));
    const name = make("input", { type: "text", placeholder: "Name, for example quiz-game", maxLength: 60, value: typed, spellcheck: false, oninput: e => (typed = e.target.value) });
    name.setAttribute("aria-label", "Name of the new project");
    const form = make("form", { className: "vo-new", onsubmit: e => { e.preventDefault(); if (typed.trim()) send({ op: "create", name: typed.trim(), path: browsing ? dirs?.path : "" }); else name.focus(); } },
      name, make("button", { type: "submit", className: "primary", textContent: "Create" }));
    const recent = info?.recent ?? [], old = root.querySelector(".vo-find"), finding = !!old && document.activeElement === old;
    // A few to go on with. The rest opens on a click, with a search as soon as the list gets long.
    const list = make("div"), find = make("input", { type: "search", className: "vo-find", placeholder: "Find a project", value: old?.value ?? "", spellcheck: false, oninput: () => fill() });
    find.setAttribute("aria-label", "Find a project");
    const fill = () => {
      const word = find.value.trim().toLowerCase(), hits = !every ? recent.slice(0, 5) : recent.filter(r => `${r.name} ${r.path}`.toLowerCase().includes(word));
      list.replaceChildren(...hits.map(r => row(r.name, r.last || r.path, () => open(r.path), ago(r.at))), ...(hits.length ? [] : [make("p", { textContent: "No project with this name." })]),
        ...(!every && recent.length > 5 ? [make("button", { type: "button", className: "link small vo-all", textContent: `Show all ${recent.length}`, onclick: () => { every = true; choose(); root.querySelector(".vo-find")?.focus(); } })] : []));
    };
    fill();
    const had = document.activeElement?.closest?.(".vo-new");
    root.replaceChildren(make("header", { className: "eu-top" }, make("h1", { textContent: "Volta" }), make("span", { textContent: "Works on your files, on your PC" })),
      make("div", { className: "vo-open" }, make("div", {}, make("h2", { textContent: "What are we working on?" }),
        make("h3", { textContent: "New project" }), form,
        make("p", { textContent: `Creates a folder in ${browsing && dirs ? dirs.path : info?.home ?? "your projects"}.` }),
        ...(recent.length ? [make("h3", { textContent: every ? "All projects" : "Go on with" }), ...(every && recent.length > 5 ? [find] : []), list] : []),
        make("h3", { textContent: "A folder you already have" }),
        ...(!browsing ? [make("button", { type: "button", textContent: "Choose a folder", onclick: () => { browsing = true; choose(); send({ op: "browse", path: dirs?.path ?? "" }); } })] : [
          make("div", { className: "vo-here" }, make("button", { type: "button", className: "small", textContent: "Up", disabled: !dirs?.parent, onclick: () => send({ op: "browse", path: dirs.parent }) }),
            make("code", { textContent: dirs?.path ?? "" }), make("button", { type: "button", className: "primary small", textContent: "Open this folder", disabled: !dirs, onclick: () => open(dirs.path) })),
          make("div", { className: "vo-dirs" }, ...(dirs?.folders ?? []).map(n => row(n.name, "", () => send({ op: "browse", path: n.path }))),
            ...(dirs && !dirs.folders.length ? [make("p", { textContent: "No folders in here." })] : []))]))));
    if (finding && find.isConnected) find.focus();
    if (had) { name.focus(); name.setSelectionRange(typed.length, typed.length); }
  }
  let wanted = null; // chosen by Darwin, taken over once
  const CHOICE = "volta-model"; // what the user chose: it stays for every chat, also after a restart
  const setModels = () => { const names = (info?.models ?? []).map(m => window.modelName(m.name).name); view?.setModels((info?.models ?? []).map(m => {
    const { name, build } = window.modelName(m.name), gb = Math.max(1, Math.round(m.need_mb / 1024));
    return { value: m.name, name, away: m.away && m.name.split("@")[1], short: m.away ? `${name} · other PC` : build && names.filter(n => n === name).length > 1 ? `${name} · ${build}` : name, logo: m.name, off: !m.fits, thinks: m.thinks, sees: m.sees,
      note: m.away ? [build, m.fits ? "runs on another PC" : `needs ${Math.ceil(m.need_mb / 1024)} GB free on the other PC`].filter(Boolean).join(" · ") : m.blocked ? [build, "format not supported"].filter(Boolean).join(" · ") : [build, m.fits ? `${gb} GB` : `${build ? "needs" : "Needs"} ${Math.ceil(m.need_mb / 1024)} GB free`, m.sees ? "sees pictures" : "", m.fits && m.tight ? "memory gets tight" : ""].filter(Boolean).join(" · "),
      darwin: m.name === info.darwin,
      tag: m.name === info.darwin ? `Darwin's choice${m.name === loaded ? ", loaded" : ""}` : m.name === loaded ? "Loaded" : m.name === info.best ? "Best fit" : "" };
  }), info?.best);
    if (wanted && view && info?.models?.some(m => m.name === wanted && m.fits)) { localStorage.setItem(CHOICE, wanted); wanted = null; }
    const mine = localStorage.getItem(CHOICE); // also when it does not fit right now: then the start says so, instead of another model answering
    if (mine && info?.models?.some(m => m.name === mine)) view?.use(mine); };

  // -- events ---------------------------------------------------------------------------------
  const on = {
    hello(e) { info = e; loaded = e.loaded; free = e.free_mb; stat(); if (e.now) now = e.now; if (view) setModels(); else if (entered) choose(); sidebar(); },
    plugins(e) { shares = !!e.shared; window.plugins.on(e); if (e.does && !working) send({ op: "hello" }); }, // its models come or go
    plugin_pc(e) { window.plugins.pc(e); view?.where(); },
    spent(e) { window.plugins.rate(loaded, e.rate); view?.on(e); },
    folder(e) { dirs = e; if (!view) choose(); },
    status(e) {
      if (e.phase === "load") { if (!e.again) next = { model: e.model, at: Date.now() }; e = { ...e, last: +localStorage.getItem("load " + e.model) || 0 }; }
      else if (next) { loaded = next.model; localStorage.setItem("load " + loaded, Math.round((Date.now() - next.at) / 1000)); next = null; stat(); }
      view?.on(e);
    },
    tide(e) { free = e.free_mb; },
    memory(e) { free = e.free_mb; if (loaded) stat(); if (e.low) window.toast?.(window.lowMemory(e)); },
    project(e) {
      working = !!e.working;
      typed = "";
      now = e;
      view = window.voltaView(root, { notes: !!e.notes, project: e.name, path: e.path, ask1: args => invoke("bench_json", { args: ["volta", e.path, "--json", ...args] }), send, start: allowed, ask: e.empty ? "What should we build?" : undefined, hints: e.chat ? [] : e.empty ? FRESH : KNOWN,
        commands: { model: name => localStorage.setItem(CHOICE, name), clear: () => go({ op: "open", project: e.path, new: true }), unload: () => (loaded ? window.volta.unload() : window.toast?.("No model is loaded.")), memory: () => free,
          rooms: name => ({ rooms: info?.models.find(m => m.name === name)?.rooms, context: info?.context }), context: size => { if (info) info.context = size; send({ op: "context", size }); } },
        actions: [make("button", { type: "button", className: "vo-act", title: `Open the folder ${e.path}`, onclick: () => send({ op: "reveal" }) }, window.voltaSign("folder"), make("span", { textContent: "Folder" })), unloadB, make("button", { type: "button", className: "vo-act", title: "Start a new chat in this project", onclick: () => go({ op: "open", project: e.path, new: true }) }, window.voltaSign("chat"), make("span", { textContent: "New chat" }))] });
      setModels();
      sidebar();
      view.focus();
    },
    notice(e) { window.toast?.(e.message, true); },
    error(e) { fail(e.message); },
    done(e) {
      if (e.op === "plugin") window.plugins.idle();
      if (e.op === "task") { working = false; view?.on({ event: "idle" }); send({ op: "hello" }); }
      if (e.op === "unload") { loaded = null; stat(); gone?.(); if (view && leaving) view.left(free); else if (!e.why && leaving) window.toast?.("Unloaded. The memory is free again."); leaving = false; if (e.why) window.toast?.(window.leftMemory(e.why)); }
    },
  };
  /** Only one model at a time, in the whole app. */
  function allowed() {
    const other = Object.values(window.eulerBlockers?.() ?? {})[0];
    if (other) { fail(`Wait until this is done: ${other}. Only one model runs at a time.`); return false; }
    if (!info?.models?.length) { fail("There is no model on this PC yet. Get one on the Models page."); return false; }
    return true;
  }
  const plain = send;
  send = async m => { // a model is needed: Euler gives its memory back first
    if (m.op === "task") {
      working = true;
      if (!(await window.euler.release())) { working = false; return fail("Euler is still building. Stop it first."); }
    }
    return plain(m);
  };
  listen("bench://line", ({ payload }) => { if (payload.job !== "volta" || !payload.json) return; const e = payload.json; if (on[e.event]) on[e.event](e); else view?.on(e); });
  listen("bench://exit", ({ payload }) => {
    if (payload.job !== "volta") return;
    if (working) fail("Volta stopped unexpectedly. The conversation is saved, open the folder again.");
    running = working = shares = false; loaded = null; info = null;
    window.plugins.gone();
    stat();
    gone?.();
  });
  sidebar();
  send({ op: "attach" }); // projects are there from the start, and a running order comes back
  return {
    enter() {
      if (!entered) { entered = true; if (!view) choose(); }
      if (!working) { send({ op: "hello" }); }
    },
    get working() { return working; },
    get shares() { return shares; },
    get loaded() { return loaded; },
    get models() { return info?.models ?? []; },
    get best() { return localStorage.getItem(CHOICE) ?? info?.best; },
    /** For the Plugins page. Sharing loads a model here, so everything else gives its memory back first. */
    async plugin(m) {
      if (["share", "newcode"].includes(m.do)) {
        if (!allowed()) return false;
        if (!(await window.euler.release())) { window.toast?.("Euler is still building. Stop it first.", true); return false; }
      }
      send(m);
      return true;
    },
    holds: () => !!loaded || shares,
    /** mine: the user picked it, so it is not marked as Darwin's choice. */
    prefer(name, mine) { wanted = name; if (mine) localStorage.setItem(CHOICE, name); if (info) { if (!mine) info.darwin = name; setModels(); } },
    refresh() { if (running && !working) send({ op: "hello" }); }, // a model came to this PC
    unload() { if (working) return fail("Volta is still working. Stop it first, then unload."); if (running && loaded && !leaving) { leaving = true; unloadB.hidden = true; view?.leave(window.modelName(loaded).name); send({ op: "unload" }); } },
    /** Give the memory back. False while Volta works. */
    async release() {
      if (working || shares) return false;
      if (!running || !loaded) return true;
      const end = new Promise(done => (gone = done));
      send({ op: "unload" });
      await end;
      gone = null;
      return true;
    },
  };
})();
