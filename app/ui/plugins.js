// Plugins: extras that only some people need. Hokusai ships none. Opening this page asks GitHub for our list, nothing before that.
"use strict";
window.plugins = (() => {
  const root = document.getElementById("page-plugins");
  const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  const B = (textContent, onclick, className = "", more = {}) => make("button", { type: "button", className, textContent, onclick, ...more });
  const SAY = { find: "Asking GitHub for the list", on: "Connecting", add: "Loading from GitHub", share: "Loading the model. This can take some minutes", newcode: "Loading the model with a new code", unshare: "Unloading the model" };
  const DONE = { on: "Connected. Choose the model in Volta, below the message. It is marked “other PC”.", add: "Added.", remove: "Removed, with everything you typed.", share: "Shared. Enter the code on the other PC.",
    newcode: "The old code no longer works. Enter the new one on the other PC.", unshare: "No longer shared.", off: "Switched off." };
  const say = make("p", { className: "pl-say" }), cards = make("div");
  say.setAttribute("role", "status");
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

  /** This PC uses a model of another one. The fields come from the plugin. */
  function use(p) {
    const inputs = p.fields.map(f => { const i = make("input", { type: f.secret ? "password" : "text", autocomplete: "off", spellcheck: false, id: `pl-${p.name}-${f.key}`, value: f.value, placeholder: f.secret && f.set ? "Saved. Type to change it" : f.hint }); i.dataset.key = f.key; return i; });
    const rows = more => p.fields.flatMap((f, n) => (f.more === more ? [make("label", { htmlFor: inputs[n].id, textContent: f.label + (f.optional && (f.more || !p.more) ? " (optional)" : "") }), inputs[n]] : []));
    return make("form", { className: "pl-way", onsubmit: e => { e.preventDefault(); if (!busy) run("on", p.name, { settings: Object.fromEntries(inputs.map(i => [i.dataset.key, i.value])) }); } },
      make("h3", { textContent: p.share ? "This PC uses the model" : "Settings" }), ...rows(false),
      ...(p.fields.some(f => f.more) ? [make("details", { open: p.fields.some(f => f.more && f.set) }, make("summary", { textContent: p.more ?? "More" }), ...rows(true))] : []),
      make("div", { className: "pl-row" }, make("button", { type: "submit", className: "primary", textContent: p.on ? "Connect again" : "Connect" }), ...(p.on ? [B("Switch off", () => run("off", p.name))] : [])));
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
    pick = window.voltaMenu("Model", mine.map(m => { const { name, build } = window.modelName(m.name); return { value: m.name, name, short: [name, build].filter(Boolean).join(" · "), logo: m.name, off: !m.fits, note: [build, m.fits ? "" : "needs more free memory"].filter(Boolean).join(" · ") }; }), { below: true });
    if (mine.some(m => m.name === window.volta.best)) pick.value = window.volta.best;
    return make("div", { className: "pl-way" }, make("h3", { textContent: "This PC gives a model" }), make("p", { textContent: mine.length ? "You get a code for the other PC." : "There is no model on this PC yet. Get one on the Models page." }),
      ...(mine.length ? [make("div", { className: "pl-row" }, pick.el, B("Share", () => run("share", p.name, { model: pick.value }), "primary"))] : []));
  }

  function draw() {
    const news = n => offers?.find(o => o.name === n);
    cards.replaceChildren(...here.map(p => { const o = news(p.name); return make("article", { className: "pl-card" },
      make("header", {}, make("div", {}, make("h2", { textContent: p.title }), make("p", { textContent: p.about })), make("span", { className: "pl-on", textContent: shared?.plugin === p.name ? "Shared" : p.on ? "Connected" : "" })),
      make("div", { className: "pl-ways" }, use(p), ...(p.share ? [give(p)] : [])), make("p", { className: "fine", textContent: p.rights }),
      make("div", { className: "pl-row", style: "margin-top:14px" }, ...(o && o.works && o.version !== p.version ? [B(`Update to ${o.version}`, () => run("add", p.name), "primary")] : []), B("Remove plugin", () => run("remove", p.name), "small", { title: "Delete the plugin and what you typed here" }))); }),
    ...(offers ?? []).filter(o => !here.some(p => p.name === o.name)).map(o => make("article", { className: "pl-card" },
      make("header", {}, make("div", {}, make("h2", { textContent: o.title }), make("p", { textContent: o.about })), o.works ? B("Add", () => run("add", o.name), "primary") : make("span", { className: "fine", textContent: "Needs another version of Hokusai" })),
      make("p", { className: "fine", textContent: o.rights }), make("p", { className: "fine", textContent: "A plugin runs with the same rights as Hokusai itself." }))),
    ...(!offers && !busy ? [B("Ask for the list again", () => run("find"))] : []));
  }

  return {
    enter() { if (window.volta.working) window.volta.plugin({ op: "plugins" }); // what is here, without GitHub
      else if (!asked) { asked = true; run("find"); } else if (!busy && !cards.contains(document.activeElement) && ![...cards.querySelectorAll("input:not([readonly])")].some(i => i.value)) draw(); }, // models may have come
    idle() { if (busy) { lock(false); tell(""); } }, // the order ended without an answer
    gone() { asked = busy = false; shared = null; tell(""); },
    on(e) {
      here = e.plugins; shared = e.shared; busy = false;
      if (e.offers) offers = e.offers;
      if (e.problem) { tell(e.problem, true); if (e.does === "on") return lock(false); return draw(); } // what was typed stays
      tell(DONE[e.does] ?? "");
      draw();
    },
  };
})();
