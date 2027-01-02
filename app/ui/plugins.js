// Plugins: extras that only some people need. Hokusai ships none. Opening this page asks GitHub for our list, nothing before that.
"use strict";
window.plugins = (() => {
  const root = document.getElementById("page-plugins");
  const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  const B = (textContent, onclick, className = "", more = {}) => make("button", { type: "button", className, textContent, onclick, ...more });
  const SAY = { find: "Asking GitHub for the list", on: "Connecting", add: "Loading from GitHub", share: "Loading the model. This can take some minutes", newcode: "Loading the model with a new code", unshare: "Unloading the model" };
  const DONE = { on: "Connected.", add: "Added.", remove: "Removed, with everything you typed.", share: "Shared. Enter the code on the other PC.",
    newcode: "The old code no longer works. Enter the new one on the other PC.", unshare: "No longer shared.", off: "Switched off." };
  const say = make("p", { className: "pl-say" }), cards = make("div");
  say.setAttribute("role", "status");
  const pcs = {}; // name of the plugin -> how the other PC is doing: {now, problem, at, asking}
  let here = [], offers = null, shared = null, asked = false, busy = false, pick = null;
  root.append(make("header", { className: "head" }, make("div", {}, make("h1", { textContent: "Plugins" }), make("p", { className: "lead", textContent: "Extras for Hokusai. You decide which ones you want." }))), say, cards);

  const tell = (text, bad = false, ...kids) => { say.className = "pl-say" + (bad ? " bad" : ""); say.replaceChildren(text, ...kids); };
  const lock = off => { busy = off; cards.querySelectorAll("button").forEach(b => { b.disabled = off; }); };
  const run = async (does, name, more = {}) => {
    if (window.volta.working) return tell("Volta is working. Try again when it is done.", true);
    tell(SAY[does] ?? "One moment", false, ...(["share", "newcode"].includes(does) ? [B("Stop", () => window.volta.plugin({ op: "stop" }), "small")] : []));
    lock(true);
    if (!(await window.volta.plugin({ op: "plugin", do: does, name, ...more }))) { lock(false); tell(""); }
  };

  const ago = at => { const s = Math.round((Date.now() - at) / 1000); return s < 5 ? "just now" : s < 60 ? `${s} s ago` : `${Math.round(s / 60)} min ago`; };
  const look = p => { const s = (pcs[p.name] ??= {}); if (s.asking) return; s.asking = true; window.volta.plugin({ op: "plugin_look", name: p.name }); status(p); };
  /** The other PC, large and first: what it is, whether it answers, and what runs there. */
  const status = p => { const old = document.getElementById("pl-pc-" + p.name); if (old) old.replaceWith(pc(p)); };
  function pc(p) {
    const s = pcs[p.name] ?? {}, n = s.now, models = n?.models?.length ? n.models : p.models.map(id => ({ id })), first = models[0], mine = window.volta.loaded?.endsWith("@" + p.name), rate = +localStorage.getItem("rate " + p.name);
    const [cls, word] = s.problem ? ["bad", "Not reachable"] : !n ? ["", s.asking ? "Checking" : "Connected"] : n.busy ? ["busy", "Working now"] : ["ok", n.busy === null ? "Reachable" : "Ready"];
    const fact = (name, value) => (value ? [make("div", {}, make("dt", { textContent: name }), make("dd", { textContent: value }))] : []);
    const named = first && window.modelName(first.id);
    return make("section", { className: "pl-pc " + cls, id: "pl-pc-" + p.name }, make("header", {}, make("i"), make("div", {}, make("h3", { textContent: n?.pc?.[0] ?? "The other PC" }), make("p", { textContent: n?.pc?.slice(1).join(" · ") ?? "" })), make("strong", { textContent: word })),
      ...(s.problem ? [make("p", { textContent: s.problem })] : []),
      make("dl", {}, ...(models.length > 1 ? fact("Models", String(models.length)) : named ? fact("Model", [named.name, named.build].filter(Boolean).join(" · ")) : []), ...fact("Size", first?.gb && models.length === 1 ? `${first.gb} GB` : ""), ...fact("Context", first?.ctx ? `${Math.round(first.ctx / 1024)}k tokens` : ""),
        ...fact("Answers in", n?.ms || n?.ms === 0 ? `${n.ms} ms` : ""), ...fact("Last speed", rate ? `${rate} tokens/s` : ""), ...fact("In Volta", mine ? "In use" : "Not in use")),
      make("div", { className: "pl-row" }, ...(first ? [B("Use in Volta", () => { window.volta.prefer(`${first.id}@${p.name}`, true); window.show("volta"); }, "primary")] : []), B("Check again", () => look(p), "", { disabled: !!s.asking }), B("Switch off", () => run("off", p.name)),
        make("small", { textContent: s.asking ? "Checking" : s.at ? `Checked ${ago(s.at)}` : "" })));
  }

  /** This PC uses a model of another one. The fields come from the plugin. */
  function use(p) {
    const inputs = p.fields.map(f => { const i = make("input", { type: f.secret ? "password" : "text", autocomplete: "off", spellcheck: false, id: `pl-${p.name}-${f.key}`, value: f.value, placeholder: f.secret && f.set ? "Saved. Type to change it" : f.hint }); i.dataset.key = f.key; return i; });
    const rows = more => p.fields.flatMap((f, n) => (f.more === more ? [make("label", { htmlFor: inputs[n].id, textContent: f.label + (f.optional && (f.more || !p.more) ? " (optional)" : "") }), inputs[n]] : []));
    return make("form", { className: "pl-way", onsubmit: e => { e.preventDefault(); if (!busy) run("on", p.name, { settings: Object.fromEntries(inputs.map(i => [i.dataset.key, i.value])) }); } },
      make("h3", { textContent: p.on ? "Change the connection" : p.share ? "This PC uses the model" : "Settings" }), ...rows(false),
      ...(p.fields.some(f => f.more) ? [make("details", { open: p.fields.some(f => f.more && f.set) }, make("summary", { textContent: p.more ?? "More" }), ...rows(true))] : []),
      make("div", { className: "pl-row" }, make("button", { type: "submit", className: "primary", textContent: p.on ? "Connect again" : "Connect" })));
  }

  /** This PC is the strong one. The code is a key, so it is hidden until the user wants to see it. */
  function give(p) {
    if (shared?.plugin === p.name) {
      const code = make("input", { type: "password", readOnly: true, value: shared.code, onfocus: () => code.select() });
      code.setAttribute("aria-label", "Code");
      const showB = B("Show", () => { const now = code.type === "password"; code.type = now ? "text" : "password"; showB.textContent = now ? "Hide" : "Show"; });
      const copyB = B("Copy code", async () => { try { await navigator.clipboard.writeText(shared.code); copyB.textContent = "Copied"; } catch { code.type = "text"; code.select(); copyB.textContent = "Copy it by hand"; } setTimeout(() => (copyB.textContent = "Copy code"), 2000); }, "primary");
      return make("div", { className: "pl-way" }, make("h3", { textContent: `${window.modelName(shared.model).name} is shared` }), code, make("div", { className: "pl-row" }, copyB, showB, B("New code", () => run("newcode", p.name, { model: shared.model })), B("Stop sharing", () => run("unshare", p.name))),
        make("p", { className: "fine", textContent: "Whoever has this code can use the model, and nothing else on this PC. The model stays in memory until you stop." }));
    }
    const mine = window.volta.models.filter(m => !m.away);
    pick = window.voltaMenu("Model", mine.map(m => { const { name, build } = window.modelName(m.name); return { value: m.name, name, short: [name, build].filter(Boolean).join(" · "), logo: m.name, off: !m.fits, note: [build, m.blocked ? "format not supported" : m.fits ? "" : "needs more free memory"].filter(Boolean).join(" · ") }; }), { below: true });
    if (mine.some(m => m.name === window.volta.best)) pick.value = window.volta.best;
    return make("div", { className: "pl-way" }, make("h3", { textContent: "This PC gives a model" }), make("p", { textContent: mine.length ? "You get a code for the other PC." : "There is no model on this PC yet. Get one on the Models page." }),
      ...(mine.length ? [make("div", { className: "pl-row" }, pick.el, B("Share", () => run("share", p.name, { model: pick.value }), "primary"))] : []));
  }

  const ways = p => make("div", { className: "pl-ways" }, use(p), ...(p.share ? [give(p)] : []));
  const seen = () => root.classList.contains("active") && !document.hidden;
  setInterval(() => { if (!seen() || busy) return; here.filter(p => p.on).forEach(p => { const s = pcs[p.name] ?? {}; if (!s.asking && Date.now() - (s.at ?? 0) > 20000) look(p); else status(p); }); }, 5000);

  function draw() {
    document.querySelector('.nav[data-page="plugins"]').classList.toggle("live", here.some(p => p.on) || !!shared);
    const news = n => offers?.find(o => o.name === n);
    cards.replaceChildren(...here.map(p => { const o = news(p.name); return make("article", { className: "pl-card" },
      make("header", {}, make("div", {}, make("h2", { textContent: p.title }), make("p", { textContent: p.about })), make("span", { className: "pl-on", textContent: shared?.plugin === p.name ? "Shared" : p.on ? "Connected" : "" })),
      ...(p.on ? [pc(p)] : []),
      ...(p.on && shared?.plugin !== p.name ? [make("details", { className: "pl-other" }, make("summary", { textContent: p.share ? "Change the connection, or share a model of this PC" : "Change the connection" }), ways(p))] : [ways(p)]), make("p", { className: "fine", textContent: p.rights }),
      make("div", { className: "pl-row", style: "margin-top:14px" }, ...(o && o.works && o.version !== p.version ? [B(`Update to ${o.version}`, () => run("add", p.name), "primary")] : []), B("Remove plugin", () => run("remove", p.name), "small", { title: "Delete the plugin and what you typed here" }))); }),
    ...(offers ?? []).filter(o => !here.some(p => p.name === o.name)).map(o => make("article", { className: "pl-card" },
      make("header", {}, make("div", {}, make("h2", { textContent: o.title }), make("p", { textContent: o.about })), o.works ? B("Add", () => run("add", o.name), "primary") : make("span", { className: "fine", textContent: "Needs another version of Hokusai" })),
      make("p", { className: "fine", textContent: o.rights }), make("p", { className: "fine", textContent: "A plugin runs with the same rights as Hokusai itself." }))),
    ...(!offers && !busy ? [B("Ask for the list again", () => run("find"))] : []));
  }

  return {
    enter() { if (window.volta.working) window.volta.plugin({ op: "plugins" }); // what is here, without GitHub
      else if (!asked) { asked = true; run("find"); } else if (!busy && !cards.contains(document.activeElement) && ![...cards.querySelectorAll("input:not([readonly])")].some(i => i.value)) draw(); here.filter(p => p.on).forEach(look); }, // models may have come
    pc(e) { pcs[e.name] = { now: e.now ?? (e.problem ? pcs[e.name]?.now : null), problem: e.problem, at: Date.now() }; const p = here.find(p => p.name === e.name); if (p) status(p); },
    /** For the chat: how the other PC is doing. Asks it when the last answer is old. */
    state(name) { const s = (pcs[name] ??= {}); if (!s.asking && Date.now() - (s.at ?? 0) > 20000) { s.asking = true; window.volta.plugin({ op: "plugin_look", name }); } return s; },
    rate(model, r) { const name = model?.split("@")[1]; if (name && r) localStorage.setItem("rate " + name, r); },
    idle() { if (busy) { lock(false); tell(""); } }, // the order ended without an answer
    gone() { asked = busy = false; shared = null; tell(""); },
    on(e) {
      here = e.plugins; shared = e.shared; busy = false;
      if (e.offers) offers = e.offers;
      if (e.problem) { tell(e.problem, true); if (e.does === "on") return lock(false); return draw(); } // what was typed stays
      tell(DONE[e.does] ?? "");
      if (e.does === "on") delete pcs[e.name];
      draw();
      if (["on", "find", "add"].includes(e.does)) here.filter(p => p.on).forEach(look);
    },
  };
})();
