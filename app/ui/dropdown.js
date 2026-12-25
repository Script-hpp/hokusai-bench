// Dropdowns in the look of the app: the list a <select> opens belongs to the desktop and cannot be styled. The <select> stays and keeps the value.
"use strict";

window.dropdown = sel => {
  const box = document.createElement("div"), b = document.createElement("button"), list = document.createElement("div"), text = document.createElement("span");
  box.className = "dd"; b.type = "button"; b.className = "dd-b"; list.className = "dd-l"; list.hidden = true;
  list.id = sel.id + "-list"; list.setAttribute("role", "listbox");
  const name = sel.getAttribute("aria-label") || sel.closest(".field")?.querySelector("span")?.textContent || "";
  b.title = sel.title; b.setAttribute("role", "combobox"); b.setAttribute("aria-haspopup", "listbox"); b.setAttribute("aria-controls", list.id);
  b.innerHTML = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2.500 4.500L6 8l3.500-3.500"/></svg>';
  b.prepend(text);
  sel.before(box); box.append(sel, b, list);
  let at = 0;
  const label = () => { text.textContent = sel.selectedOptions[0]?.textContent || ""; b.setAttribute("aria-label", `${name}: ${text.textContent}`); b.disabled = sel.disabled; };
  const mark = i => {
    at = Math.max(0, Math.min(sel.options.length - 1, i));
    [...list.children].forEach((o, k) => o.classList.toggle("at", k === at));
    b.setAttribute("aria-activedescendant", `${list.id}-${at}`);
    list.children[at]?.scrollIntoView({ block: "nearest" });
  };
  const close = () => { list.hidden = true; b.setAttribute("aria-expanded", "false"); b.removeAttribute("aria-activedescendant"); };
  const open = () => {
    list.replaceChildren(...[...sel.options].map((o, i) => {
      const d = document.createElement("div");
      d.id = `${list.id}-${i}`; d.textContent = o.textContent; d.setAttribute("role", "option"); d.setAttribute("aria-selected", i === sel.selectedIndex);
      return d;
    }));
    list.hidden = false;
    b.setAttribute("aria-expanded", "true");
    // Fixed, so a dialog or a scrolling page never cuts it off. Upwards when there is more room.
    const r = b.getBoundingClientRect(), under = innerHeight - r.bottom - 16, up = under < Math.min(list.scrollHeight, 200) && r.top > under;
    Object.assign(list.style, { minWidth: `${r.width}px`, maxWidth: `${innerWidth - 24}px`, maxHeight: `${Math.min(360, up ? r.top - 16 : under)}px`, top: up ? "" : `${r.bottom + 6}px`, bottom: up ? `${innerHeight - r.top + 6}px` : "" });
    list.style.left = `${Math.max(12, Math.min(r.left, innerWidth - list.offsetWidth - 12))}px`;
    mark(sel.selectedIndex);
  };
  const take = i => {
    close();
    if (i === sel.selectedIndex) return;
    sel.selectedIndex = i;
    label();
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  };
  b.addEventListener("click", () => (list.hidden ? open() : close()));
  list.addEventListener("mousedown", e => e.preventDefault());  // the button keeps the focus
  list.addEventListener("mousemove", e => { const i = [...list.children].indexOf(e.target); if (i >= 0 && i !== at) mark(i); });
  list.addEventListener("click", e => { const i = [...list.children].indexOf(e.target); if (i >= 0) take(i); });
  b.addEventListener("blur", close);
  b.addEventListener("keydown", e => {
    const step = { ArrowDown: 1, ArrowUp: -1, Home: -1e9, End: 1e9 }[e.key];
    if (list.hidden) { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); open(); } return; }
    if (step) { e.preventDefault(); mark(at + step); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); take(at); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
  });
  document.addEventListener("scroll", e => { if (!list.hidden && e.target !== list) close(); }, true);
  addEventListener("resize", close);
  // Options and selection also change from code (the duel dialog).
  new MutationObserver(label).observe(sel, { childList: true, attributes: true, attributeFilter: ["disabled"] });
  close();
  label();
};
