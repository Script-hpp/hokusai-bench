// Volta workspace. It only draws events; where they come from (the core, or the recorded demo) does not matter.
//   task {id, text} · say {text} · step {id, kind: look | change | check, title, sub, state: run | ok | bad | back, from: [ids], body, diff}
//   ask {id, text, diff} · idle {}
"use strict";
/** A button that opens a small list above or below it. The system's own drop-downs look foreign and cut the text off.
    items: [{value, name, short: text on the button, note, off, logo: name of a model, tag: a word on the right, darwin: chosen by Darwin}] */
window.voltaMenu = (label, items, { below = false, change, short } = {}) => {
  const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  let value = items[0]?.value ?? "";
  const face = make("button", { type: "button", className: "eu-pickb", title: label }), list = make("div", { className: "vo-menu" + (below ? " below" : ""), hidden: true });
  const el = make("div", { className: "vo-pick" }, face, list);
  face.setAttribute("aria-haspopup", "listbox");
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", label);
  const open = yes => { list.hidden = !yes; face.setAttribute("aria-expanded", yes); if (yes) (list.querySelector(".on") ?? list.firstChild)?.focus(); };
  const paint = () => {
    const now = items.find(i => i.value === value);
    face.replaceChildren(...(now?.darwin ? [window.voltaSign("darwin")] : []), now ? now.short ?? now.name : short ?? label);
    face.title = now?.darwin ? `${label}, chosen by Darwin for this PC` : label;
    list.replaceChildren(...items.map(i => {
      const b = make("button", { type: "button", className: "vo-item" + (i.value === value ? " on" : "") + (i.off ? " off" : ""), onclick: () => { const was = value; value = i.value; paint(); open(false); face.focus(); if (was !== value) change?.(value); } },
        ...(i.logo ? [window.makerLogo(i.logo)] : []), make("b", { textContent: i.name }), ...(i.note ? [make("small", { textContent: i.note })] : []), ...(i.tag ? [make("em", { className: i.darwin ? "darwin" : "" }, ...(i.darwin ? [window.voltaSign("darwin")] : []), i.tag)] : []));
      if (i.logo) { b.classList.add("logo"); b.title = i.logo; }
      b.setAttribute("role", "option");
      b.setAttribute("aria-selected", i.value === value);
      return b;
    }));
  };
  face.addEventListener("click", () => open(list.hidden));
  el.addEventListener("keydown", e => {
    if (list.hidden) return;
    const all = [...list.children], at = all.indexOf(document.activeElement);
    if (e.key === "Escape") { open(false); face.focus(); e.stopPropagation(); }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); all[(at + (e.key === "ArrowDown" ? 1 : -1) + all.length) % all.length]?.focus(); }
  });
  el.addEventListener("focusout", e => { if (!el.contains(e.relatedTarget)) open(false); });
  open(false); paint();
  return { el, get item() { return items.find(i => i.value === value); }, get value() { return value; }, set value(v) { value = v; paint(); },
    set(next, best) { items = next; if (!items.some(i => i.value === value)) value = best ?? items[0]?.value ?? ""; paint(); } };
};
/** Symbols for the bar above the workspace, drawn like the ones in the sidebar. */
window.voltaSign = name => {
  const D = { tools: "M10 2.200a3.600 3.600 0 0 0-3.300 5L2.300 11.600a1.500 1.500 0 0 0 2.100 2.100L8.800 9.300a3.600 3.600 0 0 0 4.800-4.500L11.500 6.900 9.600 6.400 9.100 4.500l2.100-2.100a3.600 3.600 0 0 0-1.200-.2z", map: "M8 1.800a1.700 1.700 0 1 1 0 3.400a1.700 1.700 0 0 1 0-3.400zM3.800 10.800a1.700 1.700 0 1 1 0 3.400a1.700 1.700 0 0 1 0-3.400zM12.200 10.800a1.700 1.700 0 1 1 0 3.400a1.700 1.700 0 0 1 0-3.400zM8 5.200v1.600M3.800 10.800c0-3 4.200-1.500 4.200-4M12.200 10.800c0-3-4.200-1.500-4.200-4",
    docs: "M8 4.200C6.500 3 4.500 2.700 2 2.800v9.400c2.500-.1 4.500.2 6 1.400M8 4.200c1.500-1.200 3.500-1.500 6-1.400v9.400c-2.500-.1-4.500.2-6 1.400M8 4.200v9.400",
    git: "M4.500 5.200a1.600 1.600 0 1 0 0-3.200a1.600 1.600 0 0 0 0 3.200zM4.500 14a1.600 1.600 0 1 0 0-3.200a1.600 1.600 0 0 0 0 3.200zM11.500 6.600a1.600 1.600 0 1 0 0-3.200a1.600 1.600 0 0 0 0 3.200zM4.500 5.200v5.600M11.500 6.600c0 3-7 1.600-7 4.200",
    darwin: "M1.800 6.500c2 0 2.300-2.200 4.200-2.200s2.200 2.200 4.100 2.200 2.200-2.200 4.100-2.200M1.800 11.500c2 0 2.300-2.200 4.200-2.200s2.200 2.200 4.100 2.200 2.200-2.200 4.100-2.200",
    folder: "M2 12.500v-9h4.200l1.600 2H14v7z", unload: "M8 2.500l5 6H3zM3 12h10", chat: "M13.500 8.500v3a1 1 0 0 1-1 1H7L4 14.500v-2h-.5a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1h4M8 8.500l5.300-5.300" };
  const NS = "http://www.w3.org/2000/svg", s = document.createElementNS(NS, "svg"), p = document.createElementNS(NS, "path");
  s.setAttribute("viewBox", "0 0 16 16"); s.setAttribute("class", "vo-ic"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", D[name]); s.append(p);
  return s;
};
window.voltaView = (root, { send, project = "", models = [], hints = [], actions = [], commands = {}, ask1 = async () => [], notes = false, start, ask = "What should change?" }) => {
  const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  const ICON = { web: "M8 1.700a6.300 6.300 0 1 1 0 12.600a6.300 6.300 0 0 1 0-12.600zM1.700 8h12.600M8 1.700c2.200 2 2.900 4 2.900 6.300s-.7 4.300-2.900 6.300c-2.200-2-2.900-4-2.900-6.300s.7-4.300 2.900-6.300z", tool: "M5.500 1.500v3M10.500 1.500v3M3.500 4.500h9v3a4.500 4.500 0 0 1-9 0zM8 12v2.500", commit: "M8 5.200a2.800 2.800 0 1 1 0 5.600a2.800 2.800 0 0 1 0-5.600zM1.500 8h3.700M10.800 8h3.700", link: "M8 1.500a1.700 1.700 0 1 1 0 3.400a1.700 1.700 0 0 1 0-3.400zM8 11.100a1.700 1.700 0 1 1 0 3.400a1.700 1.700 0 0 1 0-3.400zM8 5v6", ask: "M2.500 3.500h11v7.500H7L4 13.500V11H2.500z", look: "M4 2h5l3 3v9H4zM9 2v3h3", change: "M3 13l.6-2.700L10.800 3a1.400 1.400 0 0 1 2.200 2.200L5.700 12.400z", check: "M2.500 3.500h11v9h-11zM5 6.500l2 1.700-2 1.700M8.500 10H11" };
  const NS = "http://www.w3.org/2000/svg";
  const icon = kind => { const s = document.createElementNS(NS, "svg"), p = document.createElementNS(NS, "path"); s.setAttribute("viewBox", "0 0 16 16"); s.setAttribute("class", "vo-ic"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", ICON[kind]); s.append(p); return s; };
  const diff = text => make("pre", { className: "vo-diff" }, ...text.split("\n").map(l => make("i", { className: l[0] === "+" ? "add" : l[0] === "-" ? "del" : "", textContent: l || " " })));
  const SAID = { ask: "You asked", look: "Read", change: "Changed", check: "Ran", commit: "Committed", tool: "Used", web: "Looked up" };
  const said = n => n.kind === "look" && n.title[0] === "“" ? "Searched" : SAID[n.kind];

  // True stories of people who followed an effect back to its cause, each with what it has to do with the map.
  // Sources: docs/volta.md. Add only checked ones.
  const STORIES = [["1854", "London has cholera. John Snow puts the deaths on a map, and they gather around one water pump. A list of names would not have shown that."],
    ["1846", "Uranus strays from its path. Le Verrier works out what must be pulling on it, and so Neptune is found. Nobody had to see the cause first, the effect led there."],
    ["1947", "A computer at Harvard fails. The engineers follow the fault to one relay and find a moth in it. The wrong result alone would never have told them."],
    ["1964", "An antenna hisses. Is it the city? The pigeons inside? They check one cause after the other. In the end it is the afterglow of the Big Bang."],
    ["1994", "A maths professor gets wrong results from his new Pentium. The cause is a few missing numbers in one table, far away from the result."],
    ["1996", "Ariane 5 breaks up less than a minute into its first flight. The cause is a piece of software taken over from the older Ariane 4."],
    ["1999", "A Mars probe is lost. One program counted in pounds, the other one in newtons. The mistake was not in a program, it was in the connection between two."]];
  const nodes = new Map();
  let picked = null, busy = false, steps = null, words = null, starters = null, next = [];
  const opened = new Set();

  const title = make("h1", { textContent: project });
  // The place on the right shows one of these. A click on the open one hides it.
  const tab = (name, words, title, onclick) => { const b = make("button", { type: "button", title, onclick }, window.voltaSign(name), make("span", { textContent: words }), make("em", { hidden: true })); return b; };
  const mapB = tab("map", "Map", "What led to what", () => show1("map"));
  const under = make("i", { innerHTML: '<svg viewBox="0 0 48 6" preserveAspectRatio="none" aria-hidden="true"><path d="M0 4c4 0 4-3 8-3s4 3 8 3 4-3 8-3 4 3 8 3 4-3 8-3 4 3 8 3"/></svg>' });
  const tabs = make("div", { className: "vo-tabs" }, under, mapB);
  tabs.setAttribute("role", "group"); tabs.setAttribute("aria-label", "Shown on the right");
  const log = make("div", { className: "vo-log" });
  log.setAttribute("role", "log");
  const text = make("textarea", { rows: 1, maxLength: 4000, placeholder: ask });
  text.setAttribute("aria-label", "Message to Volta");
  const model = window.voltaMenu("Model", models.map(m => ({ value: m, name: m, thinks: "switch" })), { change: name => { commands.model?.(name); thinkable(); } });
  // How many tokens the model can keep in mind. The sizes that fit come from Volta, with the memory of this moment.
  const room = window.voltaMenu("Context: how much the model can keep in mind", [{ value: 32768, name: "32k" }], { change: size => commands.context?.(size) });
  const openRoom = () => room.el.querySelector("button").click();
  const showRooms = () => {
    const { rooms = [], context = 32768 } = commands.rooms?.(model.value) ?? {}, best = rooms.filter(r => r.fits).at(-1), short = n => `${Math.round(n / 1024)}k`;
    room.el.hidden = !rooms.length;
    if (!rooms.length) return;
    room.set([...rooms.map(r => ({ value: r.size, name: `${count(r.size)} tokens`, short: `${short(r.size)} context`, off: !r.fits, note: `${r.fits ? "about" : "needs"} ${(r.need_mb / 1024).toFixed(1)} GB${r.fits ? r.size === 32768 ? ", the usual choice" : "" : ", too big right now"}` })),
      { value: 0, name: "Maximum", short: best ? `${short(best.size)} context` : "Maximum", note: best ? `As much as fits, ${count(best.size)} tokens right now` : "Nothing fits right now" }], 0);
    room.value = rooms.some(r => r.size === context) || !context ? context : rooms.at(-1).size;
  };
  const mode = window.voltaMenu("What Volta may do", [{ value: "ask", name: "Asks first", note: "Shows you every change and command. You say yes or no." },
    { value: "edit", name: "Edits freely", note: "Changes files right away. You can undo each change. It still asks before it runs commands." },
    { value: "auto", name: "Auto", note: "Also runs commands. It checks each one first and asks when it looks dangerous or needs the internet." },
    { value: "plan", name: "Plans first", note: "For long orders. It only reads and writes a plan. You change it, then Volta works part by part and checks each one." }]);
  // How long it thinks before each step: the wave slider of Euler. While Volta works, the same water moves.
  const LEVELS = [, { n: "Still", s: "No thinking. Fastest, good for small, clear changes.", p: 1, v: "off" }, { n: "Ripple", s: "Thinks briefly. Right for most work.", p: 2, v: "short" },
    { n: "Wave", s: "Thinks longer. For harder problems.", p: 3, v: "long" }, { n: "The Great Wave", s: "Thinks as long as it can.", p: 4, v: "max" }];
  const wide = make("div", { className: "vo-pop eu-pop", id: "vo-pop", hidden: true, innerHTML: `<div><section><div class="eu-lv"><b id="vo-name"></b><span id="vo-sub"></span></div>
    <div id="vo-track" class="w-track"><input id="vo-level" class="w-level" type="range" min="1" max="4" step="0.01" value="2" aria-label="How long Volta thinks"></div>
    <p class="vo-warn" hidden>Only for hard problems. Each step can take minutes, and on easy tasks a small model can talk itself out of a right answer.</p></section></div>` });
  const chip = make("button", { type: "button", id: "vo-chip", title: "How long it thinks before each step", innerHTML: '<svg viewBox="0 0 26 16" aria-hidden="true"><path id="vo-ic"/></svg><span id="vo-cn"></span>' });
  const water = make("canvas", { id: "vo-wave", className: "w-wave" });
  water.setAttribute("aria-hidden", "true");
  const pop = yes => { wide.hidden = !yes; chip.setAttribute("aria-expanded", yes); wave.wake(); };
  chip.addEventListener("click", () => pop(wide.hidden));
  let wave = null, soon = 0, mine = false; // mine: the wave opened by itself because work began
  /** Not every model can think, and gpt-oss cannot stop. */
  const thinkable = () => {
    const can = model.item?.thinks ?? "switch";
    chip.hidden = can === "no";
    LEVELS[1].s = can === "effort" ? "Thinks as little as this model can." : "No thinking. Fastest, good for small, clear changes.";
    if (!busy) wave?.set(wave.level);
    seePics?.();
    showRooms();
  };
  let seePics = null;
  const go = make("button", { type: "submit", className: "primary", textContent: "Send" });
  // "/" at the start offers orders, "@" offers files of the project.
  const ORDERS = [["/review", "Look for mistakes in what changed", "Review the changes that are not committed yet. Look for mistakes, missing tests and leftovers. Do not change anything, list what you find with file and line."],
    ["/commit", "Commit the work so far", "Commit the changes that are not committed yet, with a fitting message."],
    ["/test", "Run the tests and repair what fails", "Run the tests of this project. If something fails, find the cause and repair it."],
    ["/explain", "What this project does", "Explain this project: what it does, how it is built and where to start reading. Do not change anything."],
    ["/learn", "Write down how this was done, as a skill", "Look at what we did in this chat and write it down as a skill for next time, in .volta/skills/<short-name>/SKILL.md. It starts with these lines:\n---\nname: <short-name>\ndescription: <when to use it, one sentence>\n---\nThen the steps, short, with the exact commands and files that worked and the mistakes to avoid. No secrets. Tell me its name at the end."],
    ["/init", "Write down the rules of this project", "Look at this project and write AGENTS.md: what it is, how to build, run and test it, how the code is organised and which style it uses. Short, only what you verified."]];
  // These act at once, without the model, also while it works.
  const place = (what, then) => { if (shown1() !== what) show1(what); then?.(); };
  const COMMANDS = [["/mcp", "Connect tools of other programs", () => place("tools", () => toolsBody.scrollTo?.(0, 0))],
    ["/hooks", "Run your own commands at fixed moments", () => place("tools", () => hookH.scrollIntoView({ block: "start" }))],
    ["/stats", "Tokens, speed and context of this chat", () => showStats(), "/cost /usage /status"],
    ["/model", "Choose another model", () => model.el.querySelector("button").click(), "/models"],
    ["/context", "Choose how much it can keep in mind", () => openRoom(), "/tokens /max"],
    ["/think", "Choose how long it thinks", () => chip.hidden ? window.toast?.("This model does not think.") : chip.click(), "/effort"],
    ["/plan", "For long orders: first a plan, then part by part", () => { mode.value = "plan"; text.focus(); window.toast?.("Now describe the whole order. Volta plans it first."); }],
    ["/clear", "Start a new chat", () => commands.clear?.(), "/new /reset"],
    ["/unload", "Take the model out of the memory", () => commands.unload?.()],
    ["/diff", "See what changed since the last commit", () => place("git"), "/git"],
    ["/tools", "See which tools Volta has and used", () => place("tools", () => toolsList.scrollIntoView({ block: "start" }))],
    ["/map", "Show the map", () => place("map")], ["/docs", "Show the documents", () => place("docs")],
    ["/help", "List all commands", () => showHelp()]];
  const command = t => /^\/\w+$/.test(t) ? COMMANDS.find(c => c[0] === t.toLowerCase() || c[3]?.split(" ").includes(t.toLowerCase())) : null;
  const act1 = c => { text.value = ""; text.style.height = ""; text.dispatchEvent(new Event("input")); closeOffer(); c[2](); };
  const total = { orders: 0, tokens: 0, timed: 0, wrote: 0, seconds: 0, full: null };
  const card1 = (head, ...kids) => { const c = add(make("section", { className: "vo-card" }, make("header", {}, make("b", { textContent: head }), make("button", { type: "button", className: "small ghost", textContent: "Close", onclick: () => { c.remove(); text.focus(); } })), ...kids)); c.setAttribute("aria-label", head); words = steps = null; return c; };
  const showStats = () => {
    log.querySelector(".vo-card.stats")?.remove();
    const bad = uses.filter(u => u.result === "bad").length, files = new Set([...nodes.values()].filter(n => n.kind === "change" && n.state === "ok").map(n => n.title)).size, free = commands.memory?.(), f = total.full;
    const row = (name, value, note) => make("div", {}, make("dt", { textContent: name }), make("dd", {}, make("b", { textContent: value }), ...(note ? [make("span", { textContent: note })] : [])));
    const part = f ? Math.min(100, Math.round(f[0] / f[1] * 100)) : 0;
    card1("This chat", make("dl", {}, row("Model", model.item?.name ?? "None"), row("Tokens written", count(total.tokens), `in ${total.orders} order${total.orders === 1 ? "" : "s"}`),
      ...(total.timed ? [row("Speed", `${(total.wrote / total.timed).toFixed(1)} tok/s`, "on average")] : []),
      ...(total.seconds ? [row("Working time", total.seconds < 90 ? `${total.seconds} s` : `${Math.round(total.seconds / 60)} min`, "without loading")] : []),
      row("Tools", `${uses.length} use${uses.length === 1 ? "" : "s"}`, bad ? `${bad} failed` : ""), row("Files changed", String(files)), ...(free ? [row("Free memory", `${Math.round(free / 1024)} GB`)] : [])),
      ...(f ? [make("div", { className: "vo-full" }, make("div", {}, make("span", { textContent: "Context" }), make("span", { textContent: `${count(f[0])} of ${count(f[1])} tokens, ${part} %` })), make("i", {}, make("i", { style: `width:${part}%` })), make("p", {}, "At about 70 % Volta forgets old tool results by itself. ", make("button", { type: "button", className: "vo-more1", textContent: "Change the size", onclick: () => openRoom() })))] : [])).classList.add("stats");
    down();
  };
  const showHelp = () => {
    log.querySelector(".vo-card.help")?.remove();
    const list = (rows, go1) => make("ul", {}, ...rows.map(r => make("li", {}, make("button", { type: "button", onclick: () => go1(r) }, make("code", { textContent: r[0] }), make("span", { textContent: r[1] })))));
    card1("Commands", list(COMMANDS.filter(c => c[0] !== "/help"), act1), make("h4", { textContent: "Orders for the model" }), list(ORDERS, o => choose1({ order: o[2] })), make("p", { textContent: "@ hands Volta a file of the project. Ctrl+V adds a screenshot." })).classList.add("help");
    down();
  };
  const offer = make("div", { className: "vo-offer", id: "vo-offer", hidden: true });
  offer.setAttribute("role", "listbox"); offer.setAttribute("aria-label", "Suggestions");
  text.setAttribute("aria-controls", "vo-offer"); text.setAttribute("aria-autocomplete", "list");
  let skills = [], names = [], at1 = 0, found = [];
  const closeOffer = () => { offer.hidden = true; found = []; text.removeAttribute("aria-activedescendant"); };
  const choose1 = f => {
    if (f.command) return act1(f.command);
    const end = text.selectionStart, rest = text.value.slice(end);
    const head = f.order ? f.order : text.value.slice(0, f.from) + (/\s/.test(f.name) ? `@"${f.name}" ` : `@${f.name} `);
    text.value = head + (f.order ? "" : rest); closeOffer(); text.focus(); text.setSelectionRange(head.length, head.length); text.dispatchEvent(new Event("input"));
  };
  const mark1 = i => {
    at1 = (i + found.length) % found.length;
    [...offer.children].forEach((c, k) => { c.setAttribute("aria-selected", k === at1); if (k === at1) { c.scrollIntoView({ block: "nearest" }); text.setAttribute("aria-activedescendant", c.id); } });
  };
  const look1 = () => {
    const before = text.value.slice(0, text.selectionStart), slash = /^\/([\w-]*)$/.exec(before), sign = /(?:^|\s)@([^\s"]*)$/.exec(before);
    if (slash) {
      const q = before.toLowerCase(), fits = c => c[0].startsWith(q) || c[3]?.split(" ").some(a => a.startsWith(q) && q.length > 1);
      found = [...COMMANDS.filter(fits).map(c => ({ name: c[0], note: c[1], command: c })), ...ORDERS.filter(o => o[0].startsWith(q)).map(([name, note, order]) => ({ name, note, order })),
        ...skills.filter(s => `/${s.name}`.startsWith(q)).map(s => ({ name: `/${s.name}`, note: s.about, order: `/${s.name} ` }))].sort((a, b) => b.name.startsWith(q) - a.name.startsWith(q));
    }
    else if (sign) {
      const q = sign[1].toLowerCase(), base = n => n.slice(n.lastIndexOf("/") + 1).toLowerCase();
      const rank = n => base(n).startsWith(q) ? 0 : base(n).includes(q) ? 1 : 2;
      found = names.filter(n => n.toLowerCase().includes(q)).sort((a, b) => rank(a) - rank(b) || a.length - b.length).slice(0, 8).map(name => ({ name, from: before.length - sign[1].length - 1 }));
    } else found = [];
    if (!found.length) return closeOffer();
    offer.replaceChildren(...found.map((f, i) => { const b = make("div", { id: `vo-offer-${i}`, onmousedown: e => { e.preventDefault(); choose1(f); } }, make("b", { textContent: f.name }), make("span", { textContent: f.note || "" })); b.setAttribute("role", "option"); return b; }));
    offer.hidden = false; mark1(0);
  };
  // Pictures: pasted, dropped or chosen. Made smaller here, a model does not see more in a larger one.
  let pics = [];
  const shelf = make("div", { className: "vo-shelf", hidden: true }), hint = make("p", { className: "vo-pichint", hidden: true }), fileI = make("input", { type: "file", accept: "image/png,image/jpeg,image/webp", multiple: true, hidden: true });
  const clip = make("button", { type: "button", className: "vo-clip", title: "Add a picture, or paste a screenshot with Ctrl+V", onclick: () => fileI.click() });
  clip.setAttribute("aria-label", "Add a picture");
  clip.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2" y="3" width="12" height="10" rx="1.500"/><circle cx="5.700" cy="6.500" r="1"/><path d="M2.500 12l3.500-3 2 1.600L11 7.500l3 3"/></svg>';
  const showPics = () => {
    shelf.hidden = !pics.length;
    shelf.replaceChildren(...pics.map(p => { const x = make("button", { type: "button", textContent: "×", title: "Remove this picture", onclick: () => { pics = pics.filter(q => q !== p); showPics(); text.focus(); } }); x.setAttribute("aria-label", "Remove this picture"); return make("figure", {}, make("img", { src: p.thumb, alt: "Your picture" }), x); }));
    const blind = pics.length && model.item && model.item.sees === false;
    hint.hidden = !pics.length || !(blind || busy);
    hint.textContent = blind ? `${model.item.name} cannot see pictures. Choose a model marked “sees pictures”.` : "Volta is working. You can send pictures when it is done.";
  };
  seePics = showPics;
  const scaled = (img, side, type, q) => {
    const k = Math.min(1, side / Math.max(img.naturalWidth, img.naturalHeight)), c = make("canvas", { width: Math.max(1, Math.round(img.naturalWidth * k)), height: Math.max(1, Math.round(img.naturalHeight * k)) }), g = c.getContext("2d");
    g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
    return c.toDataURL(type, q);
  };
  const addPic = url => new Promise(done => {
    const img = new Image();
    img.onerror = () => { window.toast?.("This file is no picture Volta can read.", true); done(); };
    img.onload = () => { if (pics.length >= 4) window.toast?.("Four pictures at once are the most."); else { pics.push({ data: scaled(img, 1536, "image/jpeg", 0.92), thumb: scaled(img, 360, "image/jpeg", 0.8) }); showPics(); } done(); };
    img.src = url;
  });
  const addFiles = async files => { for (const f of files) if (f.type.startsWith("image/")) await addPic(await new Promise(ok => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => ok(""); r.readAsDataURL(f); })); text.focus(); };
  fileI.addEventListener("change", () => { addFiles([...fileI.files]); fileI.value = ""; });
  const box1 = () => { for (const t of ["dragover", "drop"]) box.addEventListener(t, e => { if (![...(e.dataTransfer?.types ?? [])].includes("Files")) return; e.preventDefault(); if (t === "drop") addFiles([...e.dataTransfer.files]); }); };
  let pasted = false;
  text.addEventListener("paste", e => {
    const files = [...(e.clipboardData?.files ?? [])].filter(f => f.type.startsWith("image/"));
    pasted = files.length > 0 || !!e.clipboardData?.getData("text/plain");
    if (files.length) { e.preventDefault(); addFiles(files); }
  });
  text.addEventListener("keydown", e => { // the web view on Linux may keep a picture to itself: then Volta looks into the clipboard
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "v") { pasted = false; setTimeout(() => { if (!pasted) send({ op: "clipboard" }); }, 150); }
  });
  const box = make("form", { className: "eu-box", id: "vo-box" }, water, wide, offer, shelf, hint, text, fileI, make("div", { className: "eu-row" }, clip, chip, model.el, room.el, mode.el, go));
  box1();
  const flow = make("div", { className: "vo-flow" }), info = make("div", { className: "vo-info", hidden: true });
  const lines = document.createElementNS(NS, "svg");
  flow.append(lines);
  const story = make("p", { className: "vo-story" });
  let told = Math.floor(Math.random() * STORIES.length);
  const tell = () => { const [year, words] = STORIES[told = (told + 1) % STORIES.length]; story.replaceChildren(make("span", {}, make("b", { textContent: `The same idea in ${year}. ` }), words)); };
  tell();
  const clock = setInterval(() => { if (!story.isConnected) return clearInterval(clock); if (root.offsetParent && !document.hidden && !story.matches(":hover")) tell(); }, 40000);
  // Empty: what the map is for, in plain words. Later: one line on how to read it.
  const none = make("div", { className: "vo-none" }, make("h2", { textContent: "Why is there a map?" }),
    make("p", { textContent: "An AI can tell you that it is done. Here you can check what it really did." }),
    make("ul", {}, ...[["look", "Each card is one step: a file it read, a change it made, or a test it ran."],
      ["link", "A line between two cards means: this led to that."],
      ["change", "Something looks wrong? Follow the lines up to the reason, and undo just that change."]].map(([k, t]) => make("li", {}, icon(k), t))));
  const how = make("p", { className: "vo-how", hidden: true, textContent: "Read it from top to bottom. A line means: this led to that. Click a card to see what happened there." });
  const tip = make("p", { className: "vo-tip", hidden: true }); // above the field, so it also shows when the wave is closed
  const st = make("div", { className: "vo-st" },
    make("div", { className: "vo-talk" }, log, make("div", { className: "vo-foot" }, tip, box)),
    make("div", { className: "vo-map" }, how, make("div", { className: "vo-sea" }, none, flow), story, info));
  root.replaceChildren(make("header", { className: "eu-top" }, title, make("div", { className: "actions" }, ...actions, tabs)), st);
  const warn = wide.querySelector(".vo-warn"), leveled = l => { warn.hidden = l !== 4 || busy; };
  wave = window.detailWave(l => { localStorage.setItem("volta wave", l); leveled(l); }, { id: "vo", levels: LEVELS });
  wave.set(Math.min(4, Math.max(1, +localStorage.getItem("volta wave") || 2)));
  leveled(wave.level);

  // -- running the program ----------------------------------------------------------------------
  // The best guess is one click, the others are in the menu beside it.
  const runB = make("button", { type: "button", className: "primary", hidden: true }), others = window.voltaMenu("Other files", [], { below: true, short: "More", change: v => { others.value = ""; start1(v); } });
  others.el.hidden = true;
  title.after(runB, others.el); others.el.classList.add("vo-others");
  const screen = make("pre", { className: "vo-out" }), state = make("span", {}), line = make("input", { type: "text", spellcheck: false, autocomplete: "off", placeholder: "Type here, then Enter" });
  line.setAttribute("aria-label", "Input for the program");
  const typeForm = make("form", { className: "vo-type", onsubmit: e => { e.preventDefault(); write(line.value + "\n"); send({ op: "type", text: line.value }); line.value = ""; } }, line, make("button", { type: "submit", textContent: "Enter" }));
  const runTitle = make("h2"), endB = make("button", { type: "button", textContent: "Stop", onclick: () => send({ op: "end" }) }), againB = make("button", { type: "button", textContent: "Run again", onclick: () => start1(ran) }),
    fixB = make("button", { type: "button", className: "primary", textContent: "Let Volta fix it", onclick: () => { if (busy) return; text.value = `${ran} stops with an error. Find the cause and repair it. This is the end of its output:\n\n${shown.trimEnd().slice(-1500)}`; box.requestSubmit(); } });
  const run = make("section", { className: "vo-run", hidden: true }, make("header", {}, runTitle, state, endB, againB, fixB, make("button", { type: "button", className: "ghost", textContent: "Close", onclick: () => { if (!endB.hidden) send({ op: "end" }); run.hidden = true; st.classList.remove("running"); draw(); follow(); } })), screen, typeForm);
  run.setAttribute("aria-label", "Running program");
  st.querySelector(".vo-map").append(run);
  let ran = "", shown = "", due = 0, rest = "";
  const start1 = name => send({ op: "start", name });
  runB.addEventListener("click", () => start1(runB.dataset.name));
  /** Plain text: colors and cursor moves of a terminal are dropped, "clear screen" clears. */
  function write(t) {
    t = rest + t;
    const cut = t.match(/\x1b(?:\[[0-9;?]*)?$/); // the piece ends inside a control code
    rest = cut ? cut[0] : "";
    if (cut) t = t.slice(0, cut.index);
    const wipe = Math.max(t.lastIndexOf("\x1b[2J"), t.lastIndexOf("\x1bc"), t.lastIndexOf("\x1b[3J"));
    if (wipe >= 0) { shown = ""; t = t.slice(wipe); }
    shown = (shown + t.replace(/\x1b\[[0-9;?]*[ -/]*[@-~]|\x1bc|\x1b\][^\x07]*\x07/g, "").replace(/\r\n/g, "\n")).replace(/[^\n]*\r(?!$)/g, "").slice(-100000);
    if (!due) due = setTimeout(() => { due = 0; const low = screen.scrollHeight - screen.scrollTop - screen.clientHeight < 40; screen.textContent = shown; if (low) screen.scrollTop = screen.scrollHeight; }, 30);
  }

  // -- documents: Markdown files, shown beside the talk -----------------------------------------
  const isDoc = n => n.kind === "change" && /\.(md|markdown|mdx)$/i.test(n.title);
  const paper = make("div", { className: "vo-paper" }), page = make("article", { className: "md" }), raw = make("pre", { className: "vo-raw", hidden: true });
  paper.tabIndex = 0;
  paper.append(page, raw);
  const docMenu = window.voltaMenu("Documents", [], { below: true, change: v => openDoc(v) }), docsB = tab("docs", "Docs", "Read the documents of this project", () => show1("docs"));
  docsB.hidden = true;
  const rawB = make("button", { type: "button", textContent: "Source", onclick: () => { raw.hidden = !raw.hidden; page.hidden = !page.hidden; rawB.textContent = raw.hidden ? "Source" : "Preview"; } });
  const copyB = make("button", { type: "button", textContent: "Copy", onclick: async () => { try { await navigator.clipboard.writeText(raw.textContent); copyB.textContent = "Copied"; } catch { copyB.textContent = "Not possible"; } setTimeout(() => (copyB.textContent = "Copy"), 1500); } });
  const doc = make("section", { className: "vo-doc", hidden: true }, make("header", {}, docMenu.el, make("div", { className: "vo-docb" }, rawB, copyB, make("button", { type: "button", className: "ghost", textContent: "Close", onclick: () => closeDoc() }))), paper);
  doc.setAttribute("aria-label", "Document");
  st.querySelector(".vo-map").append(doc);
  mapB.after(docsB);
  let docs = [], shownDoc = "", asked = 0;
  const waved = new Set(); // closed by the user during this order: does not open by itself again
  const closeDoc = () => { waved.add(shownDoc); doc.hidden = true; draw(); follow(); };
  const inDocs = () => { docMenu.set(docs.map(d => ({ value: d.name, name: d.name })), shownDoc); docMenu.value = shownDoc; docsB.hidden = !docs.length; };
  const listDocs = async () => { try { docs = (await ask1(["--docs"])).find(e => e.event === "docs")?.items ?? []; } catch { docs = []; } inDocs(); };
  const problem = e => window.toast?.(String(e), true);
  /** quiet: refresh what is open, keep the place. */
  async function openDoc(name, quiet = false) {
    if (!name) return;
    const turn = ++asked;
    let e;
    try { e = (await ask1(["--read=" + name])).find(x => x.event === "doc"); } catch (err) { if (!quiet) problem(err); return; }
    if (!e || turn !== asked) return;
    const same = shownDoc === e.name && !doc.hidden, top = paper.scrollTop;
    shownDoc = e.name;
    page.replaceChildren(...window.markdown(e.text, { pictures: e.pictures, link: to => follow1(to, e.name) }));
    if (!page.firstChild) page.append(make("p", { className: "vo-blank", textContent: "This file is empty." }));
    raw.textContent = e.text;
    if (!docs.some(d => d.name === e.name)) docs = [{ name: e.name }, ...docs];
    st.classList.remove("nomap");
    toolsP.hidden = true; doc.hidden = false; git.hidden = true;
    paper.scrollTop = same ? top : 0;
    inDocs();
  }
  /** A link: a heading, another document, or the browser. */
  function follow1(to, from = "") {
    if (/^https?:/i.test(to)) return ask1(["--link=" + to]).catch(problem);
    const [file, spot] = to.split("#");
    const jump = () => { if (spot) [...page.querySelectorAll("[data-to]")].find(h => h.dataset.to === decodeURIComponent(spot).toLowerCase())?.scrollIntoView({ block: "start" }); };
    if (!file) return jump();
    if (!/\.(md|markdown|mdx)$/i.test(file)) return window.toast?.(`${file} is not a document. You find it in the project folder.`);
    const parts = file.startsWith("/") ? [] : from.split("/").slice(0, -1);
    for (const p of decodeURIComponent(file).split("/")) if (p === "..") parts.pop(); else if (p && p !== ".") parts.push(p);
    openDoc(parts.join("/")).then(jump);
  }
  const cardFor = new Map();
  /** A changed document gets a card in the talk. While Volta works, the document opens by itself. */
  function wrote(n) {
    if (n.state !== "ok" && n.state !== "back") return;
    if (n.state === "ok" && !cardFor.has(n.title)) {
      const c = make("button", { type: "button", className: "vo-doccard", onclick: () => openDoc(n.title) }, icon("look"), make("b", { textContent: n.title.split("/").at(-1) }), make("span", { textContent: "Document" }), make("em", { textContent: "Open" }));
      cardFor.set(n.title, c);
      add(c); steps = null;
    }
    setTimeout(() => { // an old conversation is played back at once, nothing opens for that
      if (!doc.hidden && shownDoc === n.title) openDoc(n.title, true);
      else if (busy && run.hidden && git.hidden && toolsP.hidden && n.state === "ok" && !waved.has(n.title)) openDoc(n.title, true);
      if (!cardFor.wait) cardFor.wait = setTimeout(() => { cardFor.wait = 0; listDocs(); }, 300);
    }, 400);
  }

  // -- Git: what changed since the last commit, and a commit of the chosen files ------------------
  const WORD = { new: "New", changed: "Changed", gone: "Deleted", clash: "Conflict" };
  const gitB = tab("git", "Git", "See what changed and commit it", () => show1("git"));
  const gitTitle = make("h2"), gitBody = make("div", { className: "vo-gitb" });
  const git = make("section", { className: "vo-doc vo-git", hidden: true }, make("header", {}, gitTitle, make("div", { className: "vo-docb" }, make("button", { type: "button", textContent: "Refresh", onclick: () => openGit() }), make("button", { type: "button", className: "ghost", textContent: "Close", onclick: () => { git.hidden = true; draw(); follow(); } }))), gitBody);
  git.setAttribute("aria-label", "Git");
  st.querySelector(".vo-map").append(git);
  docsB.after(gitB);
  // -- Tools: what Volta can use, and what it really used in this chat ----------------------------
  const TOOLS = { list_files: ["look", "List files", "Sees which files the project has"], search: ["look", "Search the code", "Finds a word or pattern in all files"], read_file: ["look", "Read files", "Reads a file before it changes it"],
    outline: ["look", "Outline", "Shows the functions of a file without its whole text"], edit_file: ["change", "Edit files", "Changes a place in a file"], write_file: ["change", "Write files", "Creates a new file"], run: ["check", "Run commands", "Builds, tests, and starts servers beside a test"],
    open_page: ["check", "Open web pages", "Opens a page of the project in your browser, unseen, clicks through it and looks at it"],
    web_search: ["web", "Search the web", "Stack Overflow, MDN, Wikipedia, and packages"], web_fetch: ["web", "Read web pages", "Opens one page and reads its text"],
    ask_user: ["ask", "Ask you", "When only you can decide"], plan: ["look", "Plan", "Lists the parts of a long order"], note: ["look", "Notes", "Keeps what it found during a long order"], remember: ["change", "Remember", "Notes a rule in AGENTS.md for later chats"], git_commit: ["commit", "Commit", "Saves a state with Git, never pushes"],
    skill: ["look", "Skills", "Loads instructions for work that comes again"],
    hook: ["check", "Your hooks", "Your own commands, they run by themselves"],
    auto_check: ["check", "Check after changes", "Rust, TypeScript, Go, and Python with ruff, once you allow commands for the session"],
    auto_review: ["look", "Look at its own work", "After larger changes, before it says that it is done"] };
  const about1 = name => TOOLS[name] ?? ["tool", name.replace("__", ": "), "From another program, over MCP"];
  const RESULT = { ok: "Worked", bad: "Failed", no: "You said no", stop: "Stopped" };
  let uses = [];
  const toolsB = tab("tools", "Tools", "See which tools Volta has and which it used", () => show1("tools"));
  const toolsBody = make("div", { className: "vo-gitb" });
  const toolsP = make("section", { className: "vo-doc vo-git", hidden: true }, make("header", {}, make("h2", { textContent: "Tools" }), make("div", { className: "vo-docb" }, make("button", { type: "button", className: "ghost", textContent: "Close", onclick: () => { toolsP.hidden = true; draw(); follow(); } }))), toolsBody);
  toolsP.setAttribute("aria-label", "Tools");
  st.querySelector(".vo-map").append(toolsP);
  gitB.after(toolsB);
  const keepOpen = (name, open, ...inside) => { const d = make("details", { open: open.has(name) }, ...inside); d.dataset.name = name; return d; };
  // Programs the user connected over MCP. The form stays as it is while the list below changes.
  const conns = make("ul", { className: "vo-conns" }), connSay = make("p", { className: "vo-connsay", hidden: true }), toolsList = make("div");
  connSay.setAttribute("role", "status");
  let starting = "";
  const field = (tag, label, props) => { const f = make(tag, { spellcheck: false, ...props }); f.setAttribute("aria-label", label); return f; };
  const what = field("textarea", "Command, web address, or JSON", { rows: 3, placeholder: "npx -y @modelcontextprotocol/server-memory\nhttps://example.com/mcp\nor the JSON from a README" });
  const called = field("input", "Name", { type: "text", maxLength: 40, placeholder: "Name (optional)" });
  const keys = field("textarea", "Keys", { rows: 2, placeholder: "Keys, one per line (optional): API_KEY=…" });
  const connB = make("button", { type: "submit", className: "primary", textContent: "Connect" });
  const mcp = (does, more = {}, wait = "Starting") => {
    if (busy) { connSay.hidden = false; connSay.className = "vo-connsay bad"; connSay.textContent = "Volta is working. Change this when it is done."; return; }
    starting = more.name ?? ""; connB.disabled = true; connSay.hidden = false; connSay.className = "vo-connsay"; connSay.textContent = wait;
    send({ op: "mcp", do: does, ...more });
  };
  const connForm = make("form", { className: "vo-connf", hidden: true, onsubmit: e => { e.preventDefault(); if (!what.value.trim()) return what.focus(); mcp("add", { text: what.value, name: called.value, keys: keys.value }, "Starting it. The first time it may have to download itself."); } },
    what, called, keys, make("p", { textContent: "A program runs with your rights and is not locked in. A web server sees what Volta sends it. Connect only what you trust. Volta asks before the first use." }),
    make("div", { className: "vo-connb" }, connB, make("button", { type: "button", className: "ghost", textContent: "Cancel", onclick: () => { connForm.hidden = true; addB.hidden = false; connSay.hidden = true; addB.focus(); } })));
  const addB = make("button", { type: "button", textContent: "Connect a tool", onclick: () => { connForm.hidden = false; addB.hidden = true; what.focus(); } });
  // What Claude Code, Cursor and others already use. One click takes it over, keys have to be typed again.
  const offers = make("details", { className: "vo-offers", hidden: true });
  const showOffers = list => {
    offers.hidden = !list.length;
    offers.replaceChildren(make("summary", { textContent: `${list.length} more found on this PC` }), make("ul", {}, ...list.map(f => make("li", {}, make("div", {}, make("b", { textContent: f.name }), make("small", { textContent: `From ${f.from}${f.needs.length ? `, needs ${f.needs.join(", ")}` : ""}` }), make("code", { textContent: f.shown, title: f.shown })),
      make("button", { type: "button", className: "small", textContent: "Connect", onclick: () => {
        if (!f.needs.length) return mcp("add", { name: f.name, text: f.text }, `Starting ${f.name}`);
        connForm.hidden = false; addB.hidden = true; what.value = f.shown; called.value = f.name; keys.value = f.needs.map(k => `${k}=`).join("\n"); keys.focus(); connForm.scrollIntoView({ block: "nearest" });
      } })))));
  };
  const showConns = list => {
    const open = new Set([...conns.querySelectorAll("details[open]")].map(d => d.dataset.name));
    conns.hidden = !list.length;
    conns.replaceChildren(...list.map(s => {
      const n = s.tools.length, say = s.state === "ok" ? `${n} tool${n === 1 ? "" : "s"}` : s.state === "bad" ? s.say || "Did not start" : s.state === "off" ? "Switched off" : "Starts with your next order";
      const flip = make("button", { type: "button", className: "vo-switch", onclick: () => mcp("switch", { name: s.name, on: s.state === "off" }, s.state === "off" ? `Starting ${s.name}` : `Stopping ${s.name}`) });
      flip.setAttribute("role", "switch"); flip.setAttribute("aria-checked", String(s.state !== "off")); flip.setAttribute("aria-label", s.name);
      const gone = make("button", { type: "button", className: "small", textContent: "Remove", onclick: () => { if (gone.dataset.sure) return mcp("remove", { name: s.name }, `Removing ${s.name}`); gone.dataset.sure = "1"; gone.textContent = "Remove for good?"; setTimeout(() => { delete gone.dataset.sure; gone.textContent = "Remove"; }, 4000); } });
      return make("li", { className: s.state }, keepOpen(s.name, open, make("summary", {}, make("i"), make("div", {}, make("b", { textContent: s.name }), make("small", { textContent: say })), make("span", { textContent: s.web ? "Web" : "This PC" })),
        make("div", { className: "vo-conn" }, make("p", { textContent: `${s.web ? "Connects to" : "Runs"} ${s.where}${s.keys.length ? `. Keys: ${s.keys.join(", ")}` : ""}` }),
          ...(n ? [make("ul", {}, ...s.tools.map(t => make("li", {}, make("code", { textContent: t.name }), make("span", { textContent: t.about }))))] : []),
          make("div", { className: "vo-connb" }, ...(s.state === "bad" ? [make("button", { type: "button", className: "small", textContent: "Try again", onclick: () => mcp("check", {}, `Starting ${s.name}`) })] : []), gone))), flip);
    }));
  };
  // Skills: instructions for work that comes again. A click writes /name into the message.
  const skillList = make("ul", { className: "vo-conns vo-skills" }), skillH = make("div", { className: "vo-connh vo-hookh" }, make("div", {}, make("h3", { textContent: "Skills" }), make("p", { textContent: "Instructions for work that comes again. Volta loads one when it fits, or you start it with its name." })),
    make("button", { type: "button", textContent: "Learn from this chat", title: "Volta writes down how it was done", onclick: () => choose1({ order: ORDERS.find(o => o[0] === "/learn")[2] }) }));
  const showSkills = place => {
    skillList.replaceChildren(...skills.map(s => make("li", {}, make("button", { type: "button", onclick: () => choose1({ order: `/${s.name} ` }) }, make("b", { textContent: `/${s.name}` }), make("small", { textContent: s.about || "No description" })), make("span", { textContent: s.from === "yours" ? "Yours" : s.from === "this project" ? "This project" : `From ${s.from}` }))),
      ...(skills.length ? [] : [make("li", { className: "none" }, make("small", { textContent: `None yet. Put a folder with a SKILL.md into ${place}, or into .volta/skills in the project. Skills for Claude Code work too.` }))]));
  };
  // Hooks: commands of the user at fixed moments. They stand in the same list as the programs above.
  const hooks = make("ul", { className: "vo-conns" }), hookSay = make("p", { className: "vo-connsay bad", hidden: true });
  hookSay.setAttribute("role", "status");
  const hook = (does, more = {}) => send({ op: "hooks", do: does, ...more });
  const hookWhen = field("select", "When it runs", {}), hookWhat = field("textarea", "Command, or JSON from Claude Code", { rows: 2, placeholder: "cargo fmt\nor hooks as JSON, like in Claude Code" });
  const hookHere = make("input", { type: "checkbox", checked: true });
  const hookForm = make("form", { className: "vo-connf", hidden: true, onsubmit: e => { e.preventDefault(); if (!hookWhat.value.trim()) return hookWhat.focus(); hook("add", { when: hookWhen.value, command: hookWhat.value, here: hookHere.checked }); } },
    hookWhen, hookWhat, make("label", { className: "vo-here" }, hookHere, "Only in this project"),
    make("p", { textContent: "It runs with your rights, is not locked in, and Volta does not ask. With exit code 2 a hook says no, and Volta reads why." }),
    make("div", { className: "vo-connb" }, make("button", { type: "submit", className: "primary", textContent: "Add" }), make("button", { type: "button", className: "ghost", textContent: "Cancel", onclick: () => { hookForm.hidden = hookSay.hidden = true; hookB.hidden = false; hookB.focus(); } })));
  const hookB = make("button", { type: "button", textContent: "Add a hook", onclick: () => { hookForm.hidden = false; hookB.hidden = true; hookWhen.focus(); } });
  const hookH = make("div", { className: "vo-connh vo-hookh" }, make("div", {}, make("h3", { textContent: "Hooks" }), make("p", { textContent: "Your own commands at fixed moments, for example a formatter after every change." })), hookB);
  const showHooks = e => {
    if (!hookWhen.options.length) hookWhen.append(...e.moments.map(([value, textContent]) => make("option", { value, textContent })));
    hookSay.hidden = !e.problem; hookSay.textContent = e.problem;
    if (e.does === "add" && !e.problem) { hookWhat.value = ""; hookForm.hidden = true; hookB.hidden = false; }
    hooks.hidden = !e.hooks.length;
    hooks.replaceChildren(...e.hooks.map(h => {
      const flip = make("button", { type: "button", className: "vo-switch", onclick: () => hook("switch", { id: h.id, on: !h.on }) });
      flip.setAttribute("role", "switch"); flip.setAttribute("aria-checked", String(h.on)); flip.setAttribute("aria-label", h.command);
      const gone = make("button", { type: "button", className: "small", textContent: "Remove", onclick: () => { if (gone.dataset.sure) return hook("remove", { id: h.id }); gone.dataset.sure = "1"; gone.textContent = "Remove for good?"; setTimeout(() => { delete gone.dataset.sure; gone.textContent = "Remove"; }, 4000); } });
      return make("li", { className: !h.on ? "off" : h.works ? "ok" : "bad" }, make("details", {}, make("summary", {}, make("i"), make("div", {}, make("b", { textContent: h.command }), make("small", { textContent: h.works ? h.when : `Volta does not know ${h.when}` })), make("span", { textContent: h.project ? `Only ${h.project}` : "Everywhere" })),
        make("div", { className: "vo-conn" }, make("p", { textContent: h.command }), make("div", { className: "vo-connb" }, gone))), flip);
    }));
  };
  // Plugins: extras that only some people need. None comes with Hokusai. GitHub is asked only after a click on "Add plugin".
  const plugs = make("ul", { className: "vo-conns" }), plugSay = make("p", { className: "vo-connsay", hidden: true }), plugOffers = make("ul", { className: "vo-conns", hidden: true });
  const plugB = make("button", { type: "button", textContent: "Add plugin", onclick: () => plugin("find") });
  const plugOff = off => [plugB, ...plugs.querySelectorAll("button"), ...plugOffers.querySelectorAll("button")].forEach(b => { b.disabled = off || b.dataset.never === "1"; });
  plugSay.setAttribute("role", "status");
  const plugin = (does, name, settings) => {
    plugSay.hidden = false; plugSay.className = "vo-connsay" + (busy ? " bad" : "");
    plugSay.textContent = busy ? "Volta is working. Change this when it is done." : ({ on: "Connecting", find: "Asking GitHub for the list", add: "Loading from GitHub" })[does] ?? "One moment";
    if (busy) return;
    plugOff(true);
    send({ op: "plugin", do: does, name, settings });
  };
  const showPlugs = e => {
    if (e.problem) { plugSay.hidden = false; plugSay.className = "vo-connsay bad"; plugSay.textContent = e.problem; plugOff(false); return; } // what was typed stays
    const said = { on: "Connected. Choose a model in the list below the message. It starts there with your next order.", add: "Added. Fill in the form and connect.", remove: "Removed, with everything you typed." }[e.does] ?? (e.offers && !e.offers.length ? "The list is empty." : "");
    plugSay.hidden = !said; plugSay.className = "vo-connsay"; plugSay.textContent = said;
    plugOffers.hidden = !e.offers?.length;
    plugOffers.replaceChildren(...(e.offers ?? []).map(p => { const b = make("button", { type: "button", className: "primary", textContent: !p.here ? "Add" : p.here === p.version ? "Added" : `Update to ${p.version}`, onclick: () => plugin("add", p.name) });
      if (!p.works || p.here === p.version) b.dataset.never = "1";
      return make("li", {}, make("div", { className: "vo-connf" }, make("b", { textContent: p.title }), make("p", { textContent: p.about }), make("p", { textContent: p.rights }), make("p", { textContent: p.works ? "It runs with the same rights as Hokusai itself." : "It does not fit this version of Hokusai. Update Hokusai first." }), make("div", { className: "vo-connb" }, b))); }));
    plugs.replaceChildren(...e.plugins.map(p => {
      const inputs = p.fields.map(f => { const i = field("input", f.label, { type: f.secret ? "password" : "text", autocomplete: "off", value: f.value, placeholder: f.secret && f.set ? "Key is saved. Type to change it" : f.hint }); i.dataset.key = f.key; return i; });
      const form = make("form", { className: "vo-connf", onsubmit: ev => { ev.preventDefault(); plugin("on", p.name, Object.fromEntries(inputs.map(i => [i.dataset.key, i.value]))); } },
        ...inputs.flatMap((i, n) => [make("label", { textContent: p.fields[n].label + (p.fields[n].optional ? " (optional)" : "") }), i]), make("p", { textContent: p.rights }),
        make("div", { className: "vo-connb" }, make("button", { type: "submit", className: "primary", textContent: p.on ? "Connect again" : "Connect" }),
          ...(p.on ? [make("button", { type: "button", className: "ghost", textContent: "Switch off", onclick: () => plugin("off", p.name) })] : []),
          make("button", { type: "button", className: "ghost", textContent: "Remove", title: "Delete the plugin and what you typed here", onclick: () => plugin("remove", p.name) })));
      return make("li", { className: p.on ? "ok" : "off" }, make("details", { open: ["on", "add"].includes(e.does) && e.name === p.name }, make("summary", {}, make("i"), make("div", {}, make("b", { textContent: p.title }), make("small", { textContent: p.on ? `${p.models.length} model${p.models.length === 1 ? "" : "s"}` : p.about })), make("span", { textContent: p.on ? "On" : "Off" })), form));
    }));
    plugOff(false);
  };
  toolsBody.append(make("div", { className: "vo-connh" }, make("div", {}, make("h3", { textContent: "Tools of other programs" }), make("p", { textContent: "Over MCP, for example your notes, a database, or Blender." })), addB), connForm, connSay, conns, offers, skillH, skillList, hookH, hookForm, hookSay, hooks, make("div", { className: "vo-connh vo-hookh" }, make("div", {}, make("h3", { textContent: "Plugins" }), make("p", { textContent: "Extras that Hokusai does not bring along, for example a model on another PC." })), plugB), plugSay, plugOffers, plugs, make("h3", { textContent: "Built in" }), toolsList);
  const showTools = () => {
    if (toolsP.hidden) return;
    const open = new Set([...toolsList.querySelectorAll("details[open]")].map(d => d.dataset.name));
    const names = [...new Set([...Object.keys(TOOLS), ...uses.map(u => u.name)])], old = !uses.length && [...nodes.values()].some(n => n.kind !== "ask");
    toolsList.replaceChildren(make("p", { className: "vo-toolp", textContent: old ? "This chat is from before tools were counted. From your next message on, you see every use here."
      : uses.length ? `${uses.length} use${uses.length === 1 ? "" : "s"} in this chat. The model decides when it needs one.` : "The model decides when it needs one. Every use shows up here." }),
      make("ul", { className: "vo-tools" }, ...names.map(name => {
        const [k, title, note] = about1(name), mine = uses.filter(u => u.name === name), bad = mine.filter(u => u.result === "bad").length;
        const head = [icon(k), make("div", {}, make("b", { textContent: title }), make("small", { textContent: note })), make("span", { textContent: mine.length ? `${mine.length}×${bad ? `, ${bad} failed` : ""}` : "Not used" })];
        return make("li", { className: mine.length ? "used" : "" }, mine.length ? keepOpen(name, open, make("summary", {}, ...head),
          make("ol", {}, ...mine.slice(-30).reverse().map(u => make("li", { className: u.result }, make("code", { textContent: u.about || title }), make("span", { textContent: RESULT[u.result] }))))) : make("div", { className: "vo-tool" }, ...head));
      })));
  };
  const openTools = () => { st.classList.remove("nomap"); if (!doc.hidden) waved.add(shownDoc); doc.hidden = git.hidden = true; toolsP.hidden = false; showTools(); send({ op: "mcp_list" }); send({ op: "plugins" }); send({ op: "hooks" }); };
  const shown1 = () => !toolsP.hidden && run.hidden && !st.classList.contains("nomap") ? "tools" : st.classList.contains("nomap") ? "" : !run.hidden ? "run" : !git.hidden ? "git" : !doc.hidden ? "docs" : "map";
  function show1(what) {
    if (!run.hidden && what !== "map") { run.hidden = true; st.classList.remove("running"); if (!endB.hidden) send({ op: "end" }); }
    if (shown1() === what) { st.classList.add("nomap"); draw(); return; }
    st.classList.remove("nomap");
    if (what === "tools") return openTools();
    toolsP.hidden = true;
    if (what === "docs") return openDoc(shownDoc || docs[0]?.name);
    if (what === "git") return openGit();
    if (!doc.hidden) waved.add(shownDoc);
    doc.hidden = git.hidden = true; draw(); follow();
  }
  const mark = () => {
    const now = { map: mapB, docs: docsB, git: gitB, tools: toolsB }[shown1()];
    for (const b of [mapB, docsB, gitB, toolsB]) b.setAttribute("aria-pressed", b === now);
    under.classList.toggle("on", !!now && !now.hidden);
    if (now) { under.style.width = `${now.offsetWidth}px`; under.style.transform = `translateX(${now.offsetLeft}px)`; }
  };
  const watch = new MutationObserver(mark);
  for (const e of [doc, git, run, docsB, toolsP]) watch.observe(e, { attributes: true, attributeFilter: ["hidden"] });
  watch.observe(st, { attributes: true, attributeFilter: ["class"] });
  new ResizeObserver(mark).observe(tabs);
  const badge = e => { const n = e.repo ? e.files.length + e.more : 0, m = gitB.querySelector("em"); m.hidden = !n; m.textContent = n > 99 ? "99+" : n; gitB.title = n ? `${n} file${n === 1 ? "" : "s"} not committed yet` : "See what changed and commit it"; mark(); };
  let gitDue = 0;
  const left = new Set(); // files the user does not want in the commit
  let message = ""; // typed by the user, kept over a refresh
  const gitCall = async args => { const all = await ask1(args), e = all.find(x => x.event === "git"); if (!e) throw all.find(x => x.event === "error")?.message ?? "Git gave no answer."; return e; };
  async function openGit(args = ["--git=state"]) {
    let e;
    try { e = await gitCall(args); } catch (err) { problem(err); return false; }
    st.classList.remove("nomap");
    toolsP.hidden = doc.hidden = true; git.hidden = false;
    showGit(e);
    return true;
  }
  const lastOrder = () => { const t = [...nodes.values()].filter(n => n.kind === "ask").at(-1)?.title.split("\n")[0] ?? ""; return t.length > 70 ? t.slice(0, 67).replace(/[\s,.;:]+\S*$/, "") + "…" : t; };
  function showGit(e) {
    badge(e);
    gitTitle.textContent = e.repo ? `Git, branch ${e.branch}` : "Git";
    if (!e.repo) {
      gitBody.replaceChildren(make("div", { className: "vo-gitnone" }, make("h3", { textContent: e.why ? "Git does not work here" : "Keep every good state of this project" }),
        make("p", { textContent: e.why || "Git saves a state whenever you commit. You can always look back at it. It all stays on this PC." }),
        ...(e.why ? [] : [make("button", { type: "button", className: "primary", textContent: "Start Git here", disabled: busy, onclick: () => openGit(["--git=init"]) })])));
      return;
    }
    const ways = [];
    const files = e.files.map(f => {
      const tick = make("input", { type: "checkbox", checked: !left.has(f.path) && !f.secret && f.state !== "clash", onchange: () => { tick.checked ? left.delete(f.path) : left.add(f.path); tell(); } });
      tick.setAttribute("aria-label", `Commit ${f.path}`);
      ways.push([f, tick]);
      const plus = f.diff.split("\n").filter(l => l[0] === "+").length, minus = f.diff.split("\n").filter(l => l[0] === "-").length;
      const head = make("summary", {}, make("b", { textContent: f.path }), make("span", { className: f.state, textContent: f.secret ? "May hold a password or key" : WORD[f.state] }), ...(f.diff ? [make("i", { className: "add", textContent: `+${plus}` }), make("i", { className: "del", textContent: `−${minus}` })] : []));
      return make("div", { className: "vo-gitf" + (f.secret ? " secret" : "") }, tick, make("details", {}, head, f.diff ? diff(f.diff) : make("p", { textContent: f.secret ? "Volta does not show this file. Think twice before you commit it." : "Nothing to show, for example a picture or an empty file." })));
    });
    const say = make("textarea", { rows: 2, maxLength: 2000, value: message || lastOrder(), placeholder: "What did you change?", oninput: () => { message = say.value; tell(); } });
    say.setAttribute("aria-label", "Commit message");
    const goB = make("button", { type: "submit", className: "primary" });
    const chosen = () => ways.filter(([, t]) => t.checked).map(([f]) => f.path);
    const tell = () => { const n = chosen().length; goB.textContent = n === 1 ? "Commit 1 file" : `Commit ${n} files`; goB.disabled = busy || !n || !say.value.trim(); goB.title = busy ? "Volta is still working" : ""; };
    const form = make("form", { className: "vo-gitgo", onsubmit: async ev => {
      ev.preventDefault();
      goB.disabled = true;
      if (await openGit(["--commit=" + say.value.trim(), ...chosen().map(p => "--file=" + p)])) { message = ""; window.toast?.("Committed on this PC. Nothing was sent anywhere."); openGit(); } else tell();
    } }, say, goB);
    const when = at => { const m = Math.max(0, Math.round((Date.now() / 1000 - at) / 60)); return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : new Date(at * 1000).toLocaleDateString("en-GB"); };
    gitBody.replaceChildren(...(files.length ? [form, make("div", { className: "vo-gitl" }, ...files), ...(e.more ? [make("p", { className: "vo-blank", textContent: `${e.more} more files are not shown. A .gitignore file can keep built files out.` })] : [])]
      : [make("div", { className: "vo-gitnone" }, make("h3", { textContent: "Everything is committed" }), make("p", { textContent: "When Volta or you change a file, it shows up here." }))]),
      ...(e.log.length ? [make("h3", { textContent: "Last commits" }), make("ol", { className: "vo-gitlog" }, ...e.log.map(c => make("li", {}, make("b", { textContent: c.text }), make("span", { textContent: `${c.id}, ${when(+c.at)}` }))))] : []));
    tell();
  }
  /** Files changed: refresh the open panel, but not under the hands of the user. Closed, only the number. */
  const stale = () => {
    clearTimeout(gitDue);
    gitDue = setTimeout(async () => {
      if (!root.isConnected || !st.isConnected) return;
      try { const e = await gitCall(["--git=state"]); git.hidden || gitBody.contains(document.activeElement) ? badge(e) : showGit(e); } catch { /* the number stays as it was */ }
    }, 800);
  };

  const near = id => { // everything that led to a node, and everything that came from it
    const out = new Set([id]);
    const up = i => nodes.get(i)?.from.forEach(f => { if (!out.has(f)) { out.add(f); up(f); } });
    const down = i => nodes.forEach((n, k) => { if (n.from.includes(i) && !out.has(k)) { out.add(k); down(k); } });
    up(id); down(id);
    return out;
  };
  // The map flows from top to bottom: a cause always stands above what came of it, so no line runs back.
  // One block per order. Steps that led nowhere share one quiet card.
  function layout() {
    const led = new Set([...nodes.values()].flatMap(n => n.from));
    const blocks = [];
    for (const [id, n] of nodes) {
      if (n.kind === "ask") blocks.push({ id, rows: [[id]], aside: [], depth: new Map([[id, 0]]) });
      const b = blocks.at(-1);
      if (!b || n.kind === "ask") continue;
      if (n.kind === "look" && !led.has(id)) { b.aside.push(id); continue; }
      const d = 1 + Math.max(0, ...n.from.map(f => b.depth.get(f) ?? 0));
      b.depth.set(id, d);
    }
    const want = [];
    for (const b of blocks) {
      b.box ??= nodes.get(b.id).box ??= make("section", { className: "vo-block" });
      const ids = [...b.depth.keys()].slice(1);
      for (const i of [...ids].reverse()) { // each step right above the first thing it led to
        const next = ids.filter(k => nodes.get(k).from.includes(i)).map(k => b.depth.get(k));
        if (next.length) b.depth.set(i, Math.min(...next) - 1);
      }
      for (const i of ids) (b.rows[b.depth.get(i)] ??= []).push(i);
      const place = new Map([[b.id, 0]]);
      for (const row of b.rows.slice(1).filter(Boolean)) { // below their causes, so lines do not cross
        const mid = i => { const p = nodes.get(i).from.filter(f => place.has(f) && !detour(f, i)).map(f => place.get(f)); return p.length ? p.reduce((x, y) => x + y) / p.length : 0; };
        const at = new Map(row.map(i => [i, mid(i)]));
        row.sort((x, y) => at.get(x) - at.get(y)).forEach((i, k) => place.set(i, k - (row.length - 1) / 2));
      }
      const rows = b.rows.filter(Boolean).map(ids => make("div", { className: "vo-rank" }, ...ids.map(i => nodes.get(i).el)));
      if (b.aside.length) {
        const only = b.aside.length === 1, open = b.aside.includes(picked) || opened.has(b.id);
        const more = only ? nodes.get(b.aside[0]).el : make("button", { type: "button", className: "vo-more", textContent: open ? "Hide what led nowhere" : `Also looked at ${b.aside.length} other places`,
          onclick: () => { open ? opened.delete(b.id) : opened.add(b.id); if (open && b.aside.includes(picked)) pick(picked); else { layout(); draw(); } } });
        rows.push(make("div", { className: "vo-aside" }, more, ...(open && !only ? b.aside.map(i => nodes.get(i).el) : [])));
      }
      b.box.replaceChildren(...rows);
      want.push(b.box);
    }
    flow.replaceChildren(lines, ...want);
  }
  /** Is there a longer way from a to b? Then the direct line says nothing new. */
  const detour = (a, b) => { const up = (i, first) => nodes.get(i).from.some(f => nodes.has(f) && (f === a ? !first : up(f, false))); return up(b, true); };
  function draw() {
    const o = flow.getBoundingClientRect(), hot = picked ? near(picked) : null;
    const paths = [];
    for (const [id, n] of nodes) for (const f of n.from) {
      const from = nodes.get(f);
      if (!from?.el.isConnected || !n.el.isConnected || n.el.closest(".vo-aside") || detour(f, id)) continue;
      const a = from.el.getBoundingClientRect(), b = n.el.getBoundingClientRect(), p = document.createElementNS(NS, "path");
      const x1 = a.left + a.width / 2 - o.left, y1 = a.bottom - o.top, x2 = b.left + b.width / 2 - o.left, y2 = b.top - o.top, d = (y2 - y1) / 2;
      p.setAttribute("d", `M${x1} ${y1}C${x1} ${y1 + d} ${x2} ${y2 - d} ${x2} ${y2}`);
      p.setAttribute("class", hot?.has(id) && hot.has(f) ? "near" : "");
      paths.push(p);
    }
    lines.replaceChildren(...paths);
    flow.classList.toggle("pick", !!picked);
    for (const [id, n] of nodes) {
      n.el.className = `vo-n ${n.kind} ${n.state}${id === picked ? " on" : ""}${hot?.has(id) ? " near" : ""}`;
      n.el.setAttribute("aria-pressed", id === picked);
      if (n.row) n.row.className = (n.call ? `vo-call ${n.call.result ?? "run"}` : `vo-step ${n.kind} ${n.state}`) + (id === picked ? " on" : "");
    }
  }
  function pick(id) {
    picked = id === picked ? null : id;
    const n = nodes.get(picked);
    info.hidden = !n;
    if (n) {
      const jump = (label, ids) => ids.length ? [make("div", { className: "vo-from" }, label, ...ids.map(i => make("button", { type: "button", className: "small", textContent: nodes.get(i).title, onclick: () => pick(i) })))] : [];
      const next = [...nodes].filter(([, m]) => m.from.includes(picked)).map(([i]) => i);
      info.replaceChildren(make("header", {}, icon(n.kind), make("h2", { textContent: n.title }),
        ...(isDoc(n) && n.state === "ok" ? [make("button", { type: "button", className: "small primary", textContent: "Read", onclick: () => openDoc(n.title) })] : []), ...(n.kind === "change" && n.state === "ok" ? [make("button", { type: "button", className: "small", textContent: "Undo this change", disabled: busy, onclick: () => send({ op: "undo", id }) })] : []),
        make("button", { type: "button", className: "small ghost", textContent: "Close", onclick: () => pick(picked) })),
        ...(n.sub ? [make("p", { textContent: n.sub })] : []), ...(n.diff || n.body ? [diff(n.diff || n.body)] : []),
        ...jump("Came from", n.from.filter(f => nodes.has(f))), ...jump("Led to", next));
    }
    layout(); draw();
    n?.el.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  const put = (id, n) => {
    const old = nodes.get(id);
    n = { from: [], sub: "", state: "ok", ...old, ...n };
    n.el ??= make("button", { type: "button", onclick: () => pick(id) });
    n.el.replaceChildren(icon(n.kind), make("b", {}, make("em", { textContent: said(n) }), n.title), ...(n.sub ? [make("small", { textContent: n.sub })] : []));
    nodes.set(id, n);
    layout();
    none.hidden = true; how.hidden = false;
    return n;
  };
  // The map follows the newest step, until the user scrolls up or looks at a card. Back at the end it follows again.
  const sea = st.querySelector(".vo-sea"), gentle = matchMedia("(prefers-reduced-motion: reduce)");
  let follows = true, newest = null, due2 = 0;
  const follow = id => {
    newest = id ?? newest;
    if (due2) return;
    due2 = requestAnimationFrame(() => {
      due2 = 0;
      const el = nodes.get(newest)?.el, last = flow.lastElementChild;
      if (!follows || picked || !el || !last) return;
      const at = (el.isConnected ? el : last).getBoundingClientRect(), o = sea.getBoundingClientRect();
      // the newest card in the middle; one in the folded "also looked at" has no place of its own, then the end
      const top = sea.scrollTop + (el.isConnected ? at.top + at.height / 2 - o.top - o.height / 2 : at.bottom - o.bottom + 20);
      sea.scrollTo({ top, behavior: gentle.matches ? "auto" : "smooth" });
    });
  };
  const leave = () => { follows = false; };
  sea.addEventListener("wheel", e => { if (e.deltaY < 0) leave(); }, { passive: true });
  sea.addEventListener("touchmove", leave, { passive: true });
  sea.addEventListener("pointerdown", e => { if (e.target === sea) leave(); }); // the scrollbar
  sea.addEventListener("keydown", e => { if (["ArrowUp", "PageUp", "Home"].includes(e.key)) leave(); });
  sea.addEventListener("scroll", () => { if (sea.scrollHeight - sea.scrollTop - sea.clientHeight < 30) follows = true; }, { passive: true });
  const down = () => log.scrollTo({ top: log.scrollHeight });
  const live = make("div", { className: "vo-live", hidden: true });
  live.setAttribute("role", "status");
  let wait = 0, began = Date.now();
  // While a model loads: Volta's pile. Discs of copper, zinc and wet cloth stack up, a spark at the end.
  // How fast it grows follows the last load of this model. It is a guess, so there is no percentage.
  let pile = null, sparks = 0;
  const DISCS = 15, KIND = ["zn", "cloth", "cu"];
  const pileSvg = () => {
    const y = i => 101 - i * 5.4;
    return `<svg viewBox="0 0 132 124" aria-hidden="true"><path class="rod" d="M22 14v96M70 14v96"/><path class="wire" d="M78 112H112V72M74 14H112V${58}"/>${Array.from({ length: DISCS }, (_, i) => `<g class="disc ${KIND[i % 3]}" style="--i:${i}"><path d="M26 ${y(i)}v4.600a20 5 0 0 0 40 0v-4.600z"/><ellipse cx="46" cy="${y(i)}" rx="20" ry="5"/></g>`).join("")}<path class="base" d="M14 112h64M18 14h56"/><circle class="tip" cx="112" cy="58" r="2.600"/><circle class="tip" cx="112" cy="72" r="2.600"/><path class="spark" d="M112 60l-4 4.500 6.500 1-2.500 4.500M103 60l-5-3M103 70l-5 3M121 60l5-3M121 70l5 3"/></svg>`;
  };
  const pileBox = (cls, note) => {
    const box = make("i", { innerHTML: pileSvg() }), head = make("b"), sub = make("span");
    pile = { box, head, sub, discs: [...box.querySelectorAll(".disc")] };
    live.replaceChildren(box, make("div", {}, head, sub, ...(note ? [make("small", { textContent: note })] : [])));
    live.className = `vo-live load ${cls}`; live.hidden = false; log.append(live); down();
  };
  /** The model leaves the memory: the pile comes apart, disc by disc from the top. */
  const unpile = name => {
    pileBox("leave");
    const mine = pile;
    mine.head.textContent = `Unloading ${name}`; mine.sub.textContent = "Giving the memory back"; mine.at = Date.now();
    mine.discs.forEach((d, i) => { d.classList.add("on"); setTimeout(() => d.classList.remove("on"), 250 + (DISCS - 1 - i) * 80); });
  };
  const unpiled = free => {
    const mine = pile;
    if (!mine?.at) return;
    setTimeout(() => {
      if (pile !== mine) return;
      mine.head.textContent = "The memory is free again"; mine.sub.textContent = `${free ? `${Math.round(free / 1024)} GB free. ` : ""}Your next order loads the model again.`;
      setTimeout(() => { if (pile === mine) live.classList.add("fade"); }, 3200);
      setTimeout(() => { if (pile === mine) status(); }, 3700);
    }, Math.max(0, 1700 - (Date.now() - mine.at)));
  };
  const loading1 = (name, seconds, last, again) => {
    if (!pile || pile.at) {
      pileBox("", "In 1800, Alessandro Volta stacked discs of copper, zinc and wet cloth. It was the first battery.");
    }
    const part = last ? Math.min(0.93, 0.93 * seconds / last) : 1 - Math.exp(-seconds / 25), n = Math.max(1, Math.floor(part * DISCS));
    pile.discs.forEach((d, i) => d.classList.toggle("on", i < n));
    pile.head.textContent = again ? "Starting the model again" : `Loading ${name}`; pile.name = name;
    pile.sub.textContent = again ? `Loading got stuck. Making room in the memory first, ${seconds} s` : `${seconds} s` + (last ? `, last time ${last} s` : "");
  };
  /** The model is there: the last discs, a spark, then the work begins. */
  const spark = () => {
    if (!pile || pile.at) return false;
    pile.discs.forEach(d => d.classList.add("on")); live.classList.add("done"); pile.head.textContent = `${pile.name} is ready`; pile.sub.textContent = "Now it reads your project";
    sparks = Date.now() + 1100;
    setTimeout(() => { if (pile && sparks) { sparks = 0; status("Reading"); } }, 1100);
    return true;
  };
  const line1 = make("span");
  const status = t => { if (!t) clearInterval(wait); if (t && Date.now() < sparks) return; pile = null; sparks = 0;
    // Twice a second only the words change. A new element would fade in again and start its wave from the beginning.
    if (t && !live.hidden && live.className === "vo-live" && line1.isConnected && log.lastChild === live) { line1.textContent = t; return; }
    live.className = "vo-live"; live.hidden = !t; line1.textContent = t || ""; live.replaceChildren(make("i", { className: "eu-ripple", innerHTML: '<svg viewBox="0 0 68 14"><path d="M0 9c5 0 6-6 11-6s7 6 12 6 6-6 11-6 7 6 12 6 6-6 11-6 7 6 11 6"/></svg>' }), line1); if (log.lastChild !== live) log.append(live); if (t) down(); };
  const add = e => { log.append(e, live); down(); return e; };
  // A long order: what the user could do meanwhile. Small things first, longer ones only when it really takes long.
  const PAUSE = [[60, ["Good moment to stretch your back.", "Look out of the window for a bit, your eyes will like it.", "A glass of water, maybe?"]],
    [180, ["Enough time to make a cup of tea.", "If you have a cat, now is a good time to play with it.", "You could water the plants.", "Put on a song you like."]],
    [480, ["This one is long. A short walk would fit in.", "The dishes, perhaps? Volta keeps going.", "Call someone you have not talked to in a while."]]];
  let since = 0, tips = 0, told2 = 0, last2 = "";
  const suggest = () => {
    if (log.querySelector(".vo-ask")) { tip.hidden = true; told2 = 0; return; } // it waits for the user, not the other way round
    const s = (Date.now() - since) / 1000, list = PAUSE.filter(([from]) => s >= from).at(-1)?.[1];
    if (!list || (told2 && Date.now() - told2 < 120000)) return;
    const rest = list.filter(t => t !== last2);
    last2 = rest[Math.floor(Math.random() * rest.length)];
    told2 = Date.now();
    tip.textContent = last2;
    tip.hidden = false;
  };
  /** During an order the button stops Volta. With text in the field it sends that text into the order. */
  const face = () => {
    const sends = !busy || (notes && !!text.value.trim());
    go.textContent = sends ? "Send" : "Stop";
    go.className = sends ? "primary" : "";
    text.placeholder = busy && notes ? "Add something while Volta works" : ask;
  };
  const waiting = new Map(); // messages that Volta has not read yet
  const setBusy = b => {
    clearInterval(tips); tip.hidden = true; told2 = 0;
    if (b) { since = Date.now(); tips = setInterval(() => tip.isConnected ? suggest() : clearInterval(tips), 3000); } busy = b; face();
    if (!wave) return;
    wave.busy(b);
    clearTimeout(soon); // an old conversation is played back at once, the wave must not open for that
    if (b && wide.hidden) soon = setTimeout(() => { mine = true; pop(true); }, 300); else if (!b && mine) { mine = false; pop(false); }
    if (!b) wave.set(wave.level);
    leveled(wave.level);
  };
  const routes = new Map(); // long orders, by the order that asked for the plan
  const plans = new Map(), orders = new Map(); // by order
  const count = n => Math.round(n).toLocaleString("en-US");
  // Each use of a tool stands in the talk: "Calling …" while it runs, then the result below it.
  const calls = new Map(); let calling = null;
  const drawCall = c => {
    c.row.className = `vo-call ${c.result ?? "run"}`;
    c.row.replaceChildren(make("i"), make("span", {}, c.result ? "Called " : "Calling ", make("b", { textContent: c.name }), c.about ? make("code", { textContent: c.about }) : ""), make("small", { textContent: c.say || (c.result ? RESULT[c.result] : "Working") }));
    c.row.disabled = !c.step;
  };
  const flowing = (name, facts) => { wide.querySelector("#vo-name").textContent = name; wide.querySelector("#vo-sub").textContent = facts.filter(Boolean).join(" · "); };

  const on = {
    files(e) { names = e.items; },
    skills(e) { skills = e.items; showSkills(e.place); },
    starts(e) {
      const best = e.items[0];
      runB.hidden = !best;
      if (best) { runB.dataset.name = best.name; runB.textContent = best.kind === "page" ? "Open page" : "Run"; runB.title = best.name; }
      others.el.hidden = e.items.length < 2;
      others.set(e.items.map(i => ({ value: i.name, name: i.name, note: i.kind === "page" ? "Opens in your browser" : i.kind === "window" ? "Opens its own window" : i.kind === "tool" ? "Builds it, then runs it here" : i.kind === "serves" ? "A web server, Volta cannot start it yet" : "Runs here" })));
      others.value = "";
    },
    began(e) {
      ran = e.name; shown = rest = ""; write("");
      st.classList.remove("nomap"); st.classList.add("running");
      runTitle.textContent = e.name; state.textContent = e.window ? "Running in its own window" : "Running"; state.className = "";
      run.title = e.boxed ? "Runs without network and can only write to this project." : "Runs with your own rights, this PC has no sandbox.";
      toolsP.hidden = doc.hidden = git.hidden = true;
      run.hidden = typeForm.hidden = endB.hidden = false; againB.hidden = fixB.hidden = true;
      line.value = ""; line.focus();
    },
    out(e) { write(e.text); },
    ended(e) {
      endB.hidden = typeForm.hidden = true; againB.hidden = false;
      state.textContent = e.code === null ? "Stopped" : e.code ? `Error ${e.code}` : "Finished"; state.className = e.code ? "bad" : "";
      fixB.hidden = !e.code;
    },
    note(e) {
      waiting.get(e.id)?.remove();
      waiting.delete(e.id);
      if (e.state === "left") { text.value = [e.text, text.value].filter(t => t.trim()).join("\n"); text.dispatchEvent(new Event("input")); return; }
      const wait = e.state === "wait", m = add(make("div", { className: "vo-me" + (wait ? " wait" : ""), textContent: e.text }));
      if (wait) { m.append(make("small", { textContent: "Volta reads this after the current step" })); waiting.set(e.id, m); } else words = steps = null;
      down();
    },
    mcp(e) {
      showConns(e.servers); showOffers(e.found ?? []);
      if (!e.does) { if (e.problem) { connSay.hidden = false; connSay.className = "vo-connsay bad"; connSay.textContent = e.problem; } return; }
      connB.disabled = false; connSay.hidden = !e.problem; connSay.className = "vo-connsay bad"; connSay.textContent = e.problem;
      if (e.does === "add" && !e.problem) { what.value = called.value = keys.value = ""; connForm.hidden = true; addB.hidden = false; }
    },
    hooks(e) { showHooks(e); },
    plugins(e) { showPlugs(e); },
    pasted(e) { if (e.data) addPic(e.data); },
    ideas(e) { next = e.items; },
    task(e) { starters?.remove(); next = []; put(e.id, { kind: "ask", title: e.text }); add(e.part ? make("div", { className: "vo-leg" }, make("small", { textContent: `Part ${e.part[0]} of ${e.part[1]}` }), make("b", { textContent: e.text })) : make("div", { className: "vo-me" }, ...(e.pictures ?? []).filter(Boolean).map(p => make("img", { src: p, alt: "Picture you sent" })), e.text)); steps = words = null; setBusy(true); draw(); follows = true; follow(e.id); cardFor.clear(); waved.clear(); },
    status(e) {
      clearInterval(wait);
      if (e.phase !== "load") { flowing("Reading", ["Your project and the talk so far"]); return spark() || status("Reading"); }
      flowing(e.again ? "Starting again" : "Loading the model", []);
      if (!e.again) began = Date.now();
      const tell = () => loading1((e.model && window.modelName?.(e.model)?.name) || e.model || "the model", Math.round((Date.now() - began) / 1000), e.last, e.again);
      tell();
      wait = setInterval(() => live.isConnected ? tell() : clearInterval(wait), 1000);
    },
    pace(e) {
      const what = e.phase === "think" ? "Thinking" : e.phase === "call" && e.name ? `Preparing ${e.name}` : "Writing";
      flowing(what, [e.rate ? `${e.rate.toFixed(1)} tok/s` : "", `${count(e.tokens)} tokens`]);
      if (e.phase === "write" && words) return;
      status(e.seconds > 2 ? `${what}, ${e.seconds} s` + (e.phase === "think" && e.seconds > 45 ? ". That is long for one step, it may be overthinking." : "") : what);
      const early = live.querySelector("button"); // stays the same button, else a click between two updates is lost
      if (e.phase !== "think") early?.remove();
      else if (e.seconds > 8 && !early) live.append(make("button", { type: "button", className: "small", textContent: "Answer now", title: "Ends the thinking for this order", onclick: v => { v.target.remove(); status("Answering"); send({ op: "hurry" }); } }));
    },
    chose(e) { words = steps = null; add(make("div", { className: "vo-chose" }, make("span", { textContent: e.question }), make("b", { textContent: e.text }))); },
    plan(e) {
      const old = plans.get(e.id), box = old ?? make("ol", { className: "vo-plan" });
      box.setAttribute("aria-label", "Parts of this order");
      box.replaceChildren(...e.parts.map((p, i) => make("li", { className: i < e.done ? "done" : i === e.done && busy ? "now" : "" }, p)));
      if (!old) { plans.set(e.id, box); add(box); words = steps = null; }
    },
    // A long order as a route on the water: every part is a buoy, the water fills up to where Volta is.
    proposal(e) {
      const old = routes.get(e.id), open = e.state === "wait" || e.state === "stopped", done = e.parts.filter(p => p.state === "done" || p.state === "skipped").length, n = e.parts.length;
      const card = make("section", { className: `vo-route ${e.state}` });
      card.setAttribute("aria-label", "Plan");
      const says = { wait: `${n} part${n === 1 ? "" : "s"}. Change what you like, then start.`, run: `${done} of ${n} finished`, stopped: `Stopped after ${done} of ${n}`, done: "Arrived. Every part is finished." }[e.state];
      const water = make("div", { className: "vo-water", innerHTML: `<svg viewBox="0 0 1200 12" preserveAspectRatio="none" aria-hidden="true"><path d="M-60 7q15-8 30 0t30 0${" 30 0".repeat(40)}v6H-60z"/></svg>` });
      water.style.setProperty("--way", `${100 * done / n}%`);
      const list = make("ol"), field1 = (tag, label, value, props = {}) => { const f = make(tag, { value, spellcheck: false, ...props }); f.setAttribute("aria-label", label); return f; };
      const row = (p, i) => {
        const li = make("li", { className: p.state });
        if (!open || p.state === "done" || p.state === "skipped") {
          li.append(make("div", {}, make("b", { textContent: p.title }), ...(p.note ? [make("small", { textContent: p.note })] : p.state === "skipped" ? [make("small", { textContent: "Left out" })] : [])));
          return li;
        }
        const title = field1("input", "Part", p.title, { type: "text", maxLength: 120, placeholder: "What stands at the end of this part" }), todo = field1("textarea", "What to do", p.todo, { rows: 4, placeholder: "What to do" });
        const check = field1("input", "Check", p.check, { type: "text", maxLength: 500, placeholder: "No check" });
        li.read = () => ({ title: title.value, todo: todo.value, check: check.value });
        li.append(make("div", {}, title, make("details", { open: p.open === true }, make("summary", { textContent: p.check ? `Checked with ${p.check}` : "Without a check" }), todo, make("label", {}, "Check", check))),
          make("button", { type: "button", className: "vo-x", title: "Remove this part", innerHTML: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>', onclick: () => { li.remove(); full(); } }));
        li.lastChild.setAttribute("aria-label", "Remove this part");
        return li;
      };
      list.append(...e.parts.map(row));
      card.append(make("header", {}, make("b", { textContent: "Plan" }), make("span", { textContent: says })), water, list);
      const parts = () => [...list.children].filter(l => l.read).map(l => l.read()).filter(p => p.title.trim() || p.todo.trim());
      const go = (how, more = {}) => {
        if (busy) return window.toast?.("Volta is still working.");
        if (!more.skip && !parts().length) return window.toast?.("The plan is empty.");
        mode.value = how; setBusy(true);
        send({ op: "task", text: "", plan: more.skip ? { skip: true } : { parts: parts() }, model: model.value, mode: how, think: LEVELS[wave.level].v });
      };
      const full = () => { addPart.disabled = list.children.length >= 12; };
      const addPart = make("button", { type: "button", className: "ghost", textContent: "Add a part", onclick: () => { const li = list.appendChild(row({ title: "", todo: "", check: "", state: "open", open: true })); li.querySelector("input").focus(); full(); } });
      if (open) {
        full();
        const again = e.state === "stopped";
        card.append(make("footer", {}, make("button", { type: "button", className: "primary", textContent: again ? "Go on" : "Start", title: "Changes files and runs commands by itself. Asks when a command looks dangerous", onclick: () => go("auto") }),
          make("button", { type: "button", textContent: again ? "Go on, ask me first" : "Start, ask me first", title: "Shows you every change and command first", onclick: () => go("ask") }),
          ...(again ? [make("button", { type: "button", className: "ghost", textContent: "Leave out the next part", onclick: () => go("auto", { skip: true }) })] : []), addPart));
      }
      routes.set(e.id, card);
      if (old && e.state !== "stopped" && e.state !== "done") return old.replaceWith(card);
      old?.remove(); add(card); words = steps = null; // the end of the talk is where the user looks
    },
    changed(e) {
      const n = e.count ?? e.files.length;
      const b = make("button", { type: "button", className: "link", textContent: "Undo this order", title: "Puts these files back as they were before the order, also those a command changed", onclick: () => {
        if (busy) return window.toast?.("Volta is still working.");
        if (b.dataset.sure) return send({ op: "undo_order", id: e.id });
        b.dataset.sure = 1; b.textContent = `Really put ${n === 1 ? "it" : "them"} back?`; setTimeout(() => { delete b.dataset.sure; b.textContent = "Undo this order"; }, 4000); } });
      const p = make("p", { className: "vo-changed" }, make("span", { textContent: `${n} file${n === 1 ? "" : "s"} changed`, title: e.files.join("\n") }), b);
      orders.set(e.id, p); add(p); words = steps = null;
    },
    undone(e) { orders.get(e.id)?.replaceChildren(`Taken back: ${e.files.length} file${e.files.length === 1 ? " is" : "s are"} as before this order`); listDocs(); stale(); },
    call(e) {
      words = null; status(); flowing(e.name.includes("__") ? `Waiting for ${e.name.split("__")[0]}` : "Working", [about1(e.name)[1]]);
      steps ??= add(make("div", { className: "vo-steps" }));
      const c = { ...e, row: make("button", { type: "button", onclick: () => c.step && pick(c.step) }) };
      calls.set(e.id, c); calling = c; steps.append(c.row); drawCall(c); down();
    },
    used(e) {
      uses.push(e); const m = toolsB.querySelector("em"); m.hidden = false; m.textContent = uses.length > 99 ? "99+" : uses.length; showTools();
      const c = calls.get(e.id);
      if (c) { Object.assign(c, e); drawCall(c); }
      const shots = (e.pictures ?? []).filter(Boolean);
      if (shots.length) { add(make("div", { className: "vo-shots" }, ...shots.map(p => make("img", { src: p, alt: `Picture from ${e.name}`, onload: down })))); steps = null; }
      down();
      calling = null;
    },
    spent(e) { status(); total.orders++; total.tokens += e.tokens; total.seconds += e.seconds ?? 0; total.full = e.full ?? total.full; if (e.rate) { total.wrote += e.tokens; total.timed += e.tokens / e.rate; } add(make("p", { className: "vo-spent", textContent: (e.rate ? `${e.rate.toFixed(1)} tok/s · ` : "") + `${count(e.tokens)} tokens` })); words = steps = null; },
    say(e) { status(); if (!words) { words = add(make("div", { className: "vo-say md" })); steps = null; } words.replaceChildren(...window.markdown(e.text, { lines: true, link: follow1 })); down(); },
    step(e) {
      words = null; status();
      const before = nodes.get(e.id)?.state, n = put(e.id, e);
      if (!n.row && calling) { n.row = calling.row; n.call = calling; }
      if (!n.row) { steps ??= add(make("div", { className: "vo-steps" })); n.row = make("button", { type: "button", onclick: () => pick(e.id) }); steps.append(n.row); }
      if (n.call) { if (calling === n.call) { n.call.step = e.id; n.call.say = n.sub; drawCall(n.call); } }
      else n.row.replaceChildren(icon(n.kind), make("b", { textContent: `${said(n)} ${n.title}` }), make("span", { textContent: n.sub }));
      draw(); down(); follow(e.id);
      if (n.state !== "run" && (n.kind === "change" || n.kind === "check" || n.kind === "commit")) stale();
      if (isDoc(n) && n.state !== before) wrote(n);
    },
    tail(e) { const n = nodes.get(e.id); if (n?.row && n.state === "run") { n.row.querySelector(n.call ? "small" : "span").textContent = e.text; const s = n.el.querySelector("small"); if (s) s.textContent = e.text; } },
    ask(e) {
      words = steps = null; status();
      let card = null;
      const answer = v => { card.remove(); send({ op: "answer", id: e.id, value: v }); };
      if (e.open) {
        const own = make("input", { type: "text", maxLength: 1000, placeholder: "Or your own answer", autocomplete: "off" });
        own.setAttribute("aria-label", "Your own answer");
        card = make("form", { className: "vo-ask vo-q", onsubmit: v => { v.preventDefault(); if (own.value.trim()) answer(own.value.trim()); } }, make("p", { textContent: e.text }),
          make("div", { className: "vo-choices" }, ...e.choices.map(c => make("button", { type: "button", textContent: c, onclick: () => answer(c) }))),
          make("div", {}, own, make("button", { type: "submit", className: "primary", textContent: "Answer" }), make("button", { type: "button", className: "ghost", textContent: "You decide", onclick: () => answer("") })));
        return add(card);
      }
      if (e.wait) {
        card = make("div", { className: "vo-ask" }, make("p", { textContent: e.text }), make("div", {}, make("button", { type: "button", className: "primary", textContent: "Keep waiting", onclick: () => answer("yes") }), make("button", { type: "button", className: "ghost", textContent: "Give up", onclick: () => answer("no") })));
        card.dataset.ask = e.id;
        return add(card);
      }
      card = make("div", { className: "vo-ask" }, make("p", { textContent: e.text }), ...(e.diff ? [diff(e.diff)] : []),
        make("div", {}, make("button", { type: "button", className: "primary", textContent: "Allow", onclick: () => answer("yes") }),
          ...(e.once ? [] : [make("button", { type: "button", textContent: "Allow for this session", onclick: () => answer("always") })]),
          make("button", { type: "button", className: "ghost", textContent: "No", onclick: () => answer("no") })));
      add(card);
    },
    settled(e) { log.querySelector(`[data-ask="${e.id}"]`)?.remove(); },
    error(e) { status(); add(make("div", { className: "vo-say vo-err", textContent: e.message })); words = steps = null; },
    idle() {
      status(); setBusy(false); words = steps = null; draw(); stale(); showPics();
      if (!next.length) return;
      starters?.remove();
      starters = add(make("div", { className: "eu-chips vo-next" }, ...next.map(h => make("button", { type: "button", textContent: h, title: "Send this to Volta", onclick: () => { const own = text.value; text.value = h; box.requestSubmit(); if (own.trim() && own !== h) text.value = own; } }))));
      starters.setAttribute("aria-label", "Ideas for your next message");
      next = []; down();
    },
  };
  box.addEventListener("submit", e => {
    e.preventDefault();
    let t = text.value.trim() || (pics.length && !busy ? "Look at this picture and tell me what you see." : "");
    const c = command(t), long = /^\/plan\s+([\s\S]+)/i.exec(t); // "/plan build me …" is the order itself
    if (c) return act1(c);
    if (long && !busy) { mode.value = "plan"; t = long[1].trim(); }
    if (/^\/[\w-]+$/i.test(t) && !skills.some(s => `/${s.name}` === t.toLowerCase())) return window.toast?.(`There is no command ${t}. Type /help to see all.`);
    if (busy && !(notes && t)) return send({ op: "stop" });
    if (busy) { text.value = ""; text.style.height = ""; face(); return send({ op: "note", text: t }); }
    if (!t) return text.focus();
    if (pics.length && model.item?.sees === false) return showPics();
    if (start && !start(t)) return;
    const with1 = pics; pics = []; showPics();
    text.value = ""; text.style.height = "";
    send({ op: "task", text: t, model: model.value, mode: mode.value, think: LEVELS[wave.level].v, ...(with1.length ? { pictures: with1 } : {}) });
  });
  text.addEventListener("input", () => { text.style.height = "auto"; text.style.height = text.scrollHeight + "px"; face(); look1(); });
  text.addEventListener("blur", closeOffer);
  text.addEventListener("keydown", e => {
    if (!offer.hidden && !e.isComposing) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); return mark1(at1 + (e.key === "ArrowDown" ? 1 : -1)); }
      if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) { e.preventDefault(); return choose1(found[at1]); }
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); return closeOffer(); }
    }
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); if (!busy || (notes && text.value.trim())) box.requestSubmit(); } });
  new ResizeObserver(draw).observe(flow);
  let atEnd = true; // the wave opens below the talk: its last line stays visible, unless the user reads further up
  log.addEventListener("scroll", () => { atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 40; }, { passive: true });
  new ResizeObserver(() => { if (atEnd) down(); }).observe(log);
  listDocs(); stale();
  if (hints.length) starters = add(make("div", { className: "eu-chips" }, ...hints.map(h => make("button", { type: "button", textContent: h, onclick: () => { text.value = h; box.requestSubmit(); } }))));
  return { on: e => on[e.event]?.(e), leave: unpile, left: unpiled, pick, setModels: (list, best) => { model.set(list, best); thinkable(); }, use: name => { model.value = name; thinkable(); }, focus: () => text.focus(), get busy() { return busy; } };
};
