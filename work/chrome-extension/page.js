// These run inside the page (chrome.scripting.executeScript serialises each function on its own,
// so each one must be self-contained). Refs live in window.__sakerRefs in the extension's own (isolated) world.

/**
 * The page as Saker reads it: title, address, where it's scrolled, the visible text, then every link, button and
 * field in page order with a number (ref), its state, and the headings they sit under. Looks inside open shadow
 * roots and frames from the same site, like the accessibility tree does. A frame from another site can't be reached
 * from the page, so the worker runs this inside it too: its refs then start after `base`, and its text is shorter.
 */
export function snapshot(maxItems = 400, base = 0) {
  const LIMIT = maxItems;
  const interactive = "a[href], button, input:not([type=hidden]), textarea, select, summary, [contenteditable=''], [contenteditable=true], "
    + "[role=button], [role=link], [role=tab], [role=menuitem], [role=menuitemcheckbox], [role=menuitemradio], [role=option], "
    + "[role=checkbox], [role=radio], [role=switch], [role=combobox], [role=textbox], [role=searchbox], [role=slider], [role=treeitem], [tabindex]:not([tabindex='-1'])";
  const heading = "h1, h2, h3, [role=heading]";
  const refs = (window.__sakerRefs = [null]);
  const lines = [];
  const vh = window.innerHeight; const vw = window.innerWidth;
  const clean = (s) => String(s || "").replace(/\s+/g, " ").trim();
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    const s = getComputedStyle(el);
    return s.visibility !== "hidden" && s.display !== "none" && Number(s.opacity) !== 0;
  };
  const labelOf = (el) => {
    const by = el.getAttribute("aria-labelledby");
    if (by) { const t = by.split(/\s+/).map((id) => el.getRootNode().getElementById?.(id)?.innerText || "").join(" "); if (clean(t)) return clean(t); }
    // A <label> around a field also holds the field's own text (a dropdown's options): leave that out.
    const lab = el.labels && el.labels[0];
    const labText = lab ? [...lab.childNodes].filter((n) => n !== el && !(n.nodeType === 1 && n.matches?.("select, input, textarea")))
      .map((n) => n.textContent).join(" ") : "";
    const own = el.getAttribute("aria-label") || labText;
    const text = el.tagName === "SELECT" ? "" : el.innerText;
    const img = el.querySelector?.("img[alt]")?.alt;
    return clean(own || text || el.placeholder || el.title || img || el.alt || el.name || el.getAttribute("value") || "").slice(0, 120);
  };
  const kindOf = (el) => {
    const tag = el.tagName.toLowerCase(); const role = el.getAttribute("role");
    if (tag === "input") {
      const t = (el.type || "text").toLowerCase();
      if (t === "checkbox" || t === "radio") return t;
      if (t === "submit" || t === "button" || t === "reset" || t === "image") return "button";
      return `${t} field`;
    }
    if (tag === "textarea" || el.isContentEditable || role === "textbox" || role === "searchbox") return "text box";
    if (tag === "select" || role === "combobox") return "dropdown";
    if (tag === "a" || role === "link") return "link";
    if (role && role !== "button") return role.replace("menuitem", "menu item");
    return "button";
  };
  const stateOf = (el) => {
    const out = [];
    const tag = el.tagName;
    const sensitive = tag === "INPUT" && /password|cc-|card|cvc|cvv/i.test(`${el.type} ${el.autocomplete} ${el.name} ${el.id}`);
    if (tag === "INPUT" && /checkbox|radio/.test(el.type)) out.push(el.checked ? "checked" : "not checked");
    else if (tag === "INPUT" || tag === "TEXTAREA") { if (sensitive) out.push("private"); else if (el.value) out.push(`= "${String(el.value).slice(0, 80)}"`); }
    else if (el.isContentEditable && clean(el.innerText)) out.push(`= "${clean(el.innerText).slice(0, 80)}"`);
    if (tag === "SELECT") {
      out.push(`= "${clean(el.options[el.selectedIndex]?.text)}"`);
      const opts = [...el.options].slice(0, 12).map((o) => clean(o.text)).filter(Boolean);
      if (opts.length) out.push(`options: ${opts.join(" | ")}${el.options.length > 12 ? " | …" : ""}`);
    }
    const aria = (n) => el.getAttribute(n);
    if (aria("aria-checked") === "true" || aria("aria-pressed") === "true") out.push("on");
    if (aria("aria-checked") === "false" || aria("aria-pressed") === "false") out.push("off");
    if (aria("aria-expanded") === "true") out.push("open"); else if (aria("aria-expanded") === "false") out.push("closed");
    if (aria("aria-selected") === "true" || aria("aria-current")) out.push("current");
    if (el.required || aria("aria-required") === "true") out.push("required");
    if (el.disabled || aria("aria-disabled") === "true") out.push("disabled");
    if (aria("aria-invalid") === "true") out.push("invalid");
    if (el === document.activeElement) out.push("focused");
    return out;
  };
  const where = (r, dx, dy) => {
    const top = r.top + dy; const left = r.left + dx;
    if (top > vh) return "below"; if (top + r.height < 0) return "above";
    if (left > vw || left + r.width < 0) return "off to the side";
    return "";
  };
  const seen = new Set();
  const walk = (root, dx, dy, depth) => {
    if (depth > 4) return;
    const all = root.querySelectorAll("*");
    for (const el of all) {
      if (refs.length > LIMIT) return;
      if (el.shadowRoot) walk(el.shadowRoot, dx, dy, depth + 1);
      if (el.tagName === "IFRAME") {
        try {
          const doc = el.contentDocument;
          if (doc?.body) { const r = el.getBoundingClientRect(); walk(doc, dx + r.left, dy + r.top, depth + 1); }
        } catch { /* another site's frame: not readable */ }
        continue;
      }
      if (el.matches(heading) && visible(el)) {
        const t = clean(el.innerText).slice(0, 100);
        if (t) lines.push(`${el.tagName === "H1" ? "#" : el.tagName === "H3" ? "###" : "##"} ${t}`);
        continue;
      }
      if (!el.matches(interactive) || seen.has(el) || !visible(el)) continue;
      // A link wrapping a button (or the reverse) is one thing to use.
      if (el.parentElement?.closest("a[href], button") && el.parentElement.closest("a[href], button") !== el && refs.includes(el.parentElement.closest("a[href], button"))) continue;
      seen.add(el);
      const n = refs.length; refs.push(el);
      const r = el.getBoundingClientRect();
      const state = stateOf(el); const place = where(r, dx, dy);
      const href = el.tagName === "A" && el.href && !el.href.startsWith("javascript:") ? ` → ${el.href.slice(0, 140)}` : "";
      lines.push(`[${base + n}] ${kindOf(el)}: ${labelOf(el) || "(no label)"}${state.length ? ` (${state.join(", ")})` : ""}${href}${place ? ` [${place}]` : ""}`);
    }
  };
  walk(document, 0, 0, 0);
  const main = document.querySelector("main, [role=main], article") || document.body;
  const text = clean((main?.innerText || "").replace(/\n{2,}/g, " ¶ ")).replace(/ ¶ /g, "\n").slice(0, base ? 2500 : 16000);
  const max = Math.max(0, document.documentElement.scrollHeight - vh);
  const scrolled = max ? `${Math.round((window.scrollY / max) * 100)}% down the page` : "the whole page fits on screen";
  const dialog = [...document.querySelectorAll("dialog[open], [role=dialog], [aria-modal=true]")].find(visible);
  const head = `${document.title}\n${location.href}\n(${scrolled}${dialog ? "; a dialog is open on top" : ""})`;
  const more = refs.length > LIMIT ? `\n(Only the first ${LIMIT} are listed. Use find to look for something specific.)` : "";
  return {
    text: `${head}\n\n${text}\n\n--- Things you can use (ref), in page order ---\n${lines.join("\n")}${more}`,
    items: lines.filter((l) => l.startsWith("[")),
    words: text, things: lines.join("\n") + more,
  };
}

/** Runs in every frame: the ones from another site than the page around them, which the page itself can't see into. */
export function embedded() {
  if (window === window.top) return null;
  try { if (window.parent.document) return null; } catch { /* another site: that's what we're looking for */ }
  if (window.innerWidth < 40 || window.innerHeight < 20) return null;
  return { url: location.href };
}

/** Just the readable text of the page (articles, documents, threads), without the list of controls. */
export function pageText() {
  const pick = () => {
    const candidates = [...document.querySelectorAll("article, main, [role=main], #content, .content, .post, .article")];
    const best = candidates.sort((a, b) => (b.innerText || "").length - (a.innerText || "").length)[0];
    return best && (best.innerText || "").length > 600 ? best : document.body;
  };
  const text = (pick()?.innerText || "").replace(/[ \t]+/g, " ").replace(/\n{3,}/g, "\n\n").trim();
  return { text: `${document.title}\n${location.href}\n\n${text.slice(0, 60000)}${text.length > 60000 ? "\n\n(The page goes on; scroll and read again for more.)" : ""}` };
}

/** A green ring where Saker is about to act, so the person can follow along. */
export function flash(ref) {
  const el = window.__sakerRefs?.[ref];
  if (!el?.isConnected) return {};
  const r = el.getBoundingClientRect();
  const ring = document.createElement("div");
  ring.style.cssText = `position:fixed;left:${r.left - 4}px;top:${r.top - 4}px;width:${r.width + 8}px;height:${r.height + 8}px;`
    + "border:2px solid #20b486;border-radius:8px;box-shadow:0 0 0 4px rgba(32,180,134,.25);pointer-events:none;z-index:2147483647;"
    + "transition:opacity .5s;opacity:1";
  document.documentElement.append(ring);
  setTimeout(() => { ring.style.opacity = "0"; }, 700);
  setTimeout(() => ring.remove(), 1300);
  return {};
}

export function clickRef(ref) {
  const el = window.__sakerRefs?.[ref];
  if (!el || !el.isConnected) return { error: `Nothing has ref ${ref} now (the page changed). Read or find again.` };
  el.scrollIntoView({ block: "center", inline: "nearest" });
  const r = el.getBoundingClientRect();
  const x = r.left + r.width / 2; const y = r.top + r.height / 2;
  const base = { bubbles: true, cancelable: true, composed: true, clientX: x, clientY: y, button: 0, view: window };
  el.dispatchEvent(new PointerEvent("pointerdown", { ...base, buttons: 1, pointerType: "mouse", isPrimary: true }));
  el.dispatchEvent(new MouseEvent("mousedown", { ...base, buttons: 1 }));
  el.focus?.({ preventScroll: true });
  el.dispatchEvent(new PointerEvent("pointerup", { ...base, pointerType: "mouse", isPrimary: true }));
  el.dispatchEvent(new MouseEvent("mouseup", base));
  el.click();
  return {};
}

/**
 * What a step would act on (by ref, by point, or what has the focus), so the worker can tell whether it sends, buys,
 * deletes or submits something and needs the person's OK first (tools.js, commitLabel). Changes nothing on the page.
 */
export function describeTarget(ref, x, y) {
  let el = null;
  if (ref != null) {
    el = window.__sakerRefs?.[ref];
    if (!el || !el.isConnected) return { kind: "gone" };
  } else if (x != null) {
    el = document.elementsFromPoint(x, y).find((e) => e.id !== "saker-working") || null;
    let ox = x; let oy = y;
    for (let i = 0; i < 4 && el; i += 1) {
      if (el.shadowRoot) { const inner = el.shadowRoot.elementFromPoint(ox, oy); if (inner && inner !== el) { el = inner; continue; } }
      if (el.tagName === "IFRAME") {
        try { const r = el.getBoundingClientRect(); ox -= r.left; oy -= r.top; const inner = el.contentDocument?.elementFromPoint(ox, oy); if (inner) { el = inner; continue; } } catch { /* other site */ }
      }
      break;
    }
  } else {
    el = document.activeElement;
    for (let i = 0; i < 4 && el; i += 1) {
      if (el.shadowRoot?.activeElement) { el = el.shadowRoot.activeElement; continue; }
      if (el.tagName === "IFRAME") { try { const inner = el.contentDocument?.activeElement; if (inner) { el = inner; continue; } } catch { /* other site */ } }
      break;
    }
  }
  if (!el) return { kind: "none" };
  if (el.tagName === "IFRAME") return { kind: "frame", name: String(el.title || "").slice(0, 60) };
  const c = el.closest("a[href], button, input, select, textarea, summary, [role=button], [role=link], [role=menuitem], [role=tab], [contenteditable=''], [contenteditable=true], [role=textbox], [onclick], [tabindex]:not([tabindex='-1'])") || el;
  const role = c.getAttribute("role") || ""; const tag = c.tagName; const type = String(c.type || "").toLowerCase();
  const buttonInput = tag === "INPUT" && /^(submit|button|image|reset)$/.test(type);
  const editable = c.isContentEditable || role === "textbox" || role === "searchbox" || tag === "TEXTAREA" || (tag === "INPUT" && !buttonInput && !/^(checkbox|radio|range|color|file)$/.test(type));
  const form = c.form || c.closest("form");
  const about = `${type} ${role} ${c.getAttribute("name") || ""} ${c.id} ${c.getAttribute("placeholder") || ""} ${c.getAttribute("aria-label") || ""} ${editable && c.labels?.[0]?.innerText || ""} ${form?.getAttribute("role") || ""}`;
  const search = /search|\bquery\b|\bfind\b|\bfilter|(^|\s)q(\s|$)/i.test(about) || !!c.closest("[role=search]")
    || !!form?.querySelector("input[type=search], [role=searchbox], input[name=q]");
  const own = String(c.getAttribute("aria-label") || (buttonInput ? c.value : c.innerText) || c.title || c.querySelector?.("img[alt]")?.alt || "").replace(/\s+/g, " ").trim();
  const consent = !!c.closest("[id*=cookie i], [class*=cookie i], [id*=consent i], [class*=consent i], [id*=onetrust i], [id*=gdpr i]")
    || (window !== window.top && /consent|cookie|sp_message|onetrust|trustarc|didomi|usercentrics|privacy-mgmt/i.test(location.host + location.pathname));
  return {
    kind: editable ? "field" : tag === "A" && /^https?:/.test(c.href || "") && role !== "button" ? "link"
      : tag === "BUTTON" || buttonInput || role || tag === "A" || c !== el || c.hasAttribute("onclick") || c.hasAttribute("tabindex") ? "button" : "other",
    name: own.slice(0, 200), search, consent,
    submit: !!form && ((tag === "BUTTON" && type === "submit") || (tag === "INPUT" && /^(submit|image)$/.test(type))),
    choosing: role === "combobox" || c.getAttribute("aria-expanded") === "true" || !!c.getAttribute("aria-activedescendant"),
  };
}

/** Click a point (CSS pixels in the visible page), for maps, canvases and anything without a ref. */
export function clickPoint(x, y) {
  let el = document.elementsFromPoint(x, y).find((e) => e.id !== "saker-working") || null; // never Saker's own bar
  let ox = x; let oy = y;
  for (let i = 0; i < 4 && el; i += 1) {
    if (el.shadowRoot) { const inner = el.shadowRoot.elementFromPoint(ox, oy); if (inner && inner !== el) { el = inner; continue; } }
    if (el.tagName === "IFRAME") {
      try { const r = el.getBoundingClientRect(); ox -= r.left; oy -= r.top; const inner = el.contentDocument?.elementFromPoint(ox, oy); if (inner) { el = inner; continue; } } catch { /* other site */ }
    }
    break;
  }
  if (!el) return { error: `There's nothing at ${x}, ${y}. Take a screenshot to check where things are.` };
  if (el.tagName === "IFRAME") return { error: "That spot is inside a part of the page from another website. Read or find, then use its ref (1001 and up)." };
  const ring = document.createElement("div");
  ring.style.cssText = `position:fixed;left:${x - 14}px;top:${y - 14}px;width:28px;height:28px;border-radius:50%;border:2px solid #20b486;`
    + "background:rgba(32,180,134,.2);pointer-events:none;z-index:2147483647;transition:opacity .5s";
  document.documentElement.append(ring); setTimeout(() => { ring.style.opacity = "0"; }, 600); setTimeout(() => ring.remove(), 1200);
  const base = { bubbles: true, cancelable: true, composed: true, clientX: ox, clientY: oy, button: 0, view: el.ownerDocument.defaultView };
  el.dispatchEvent(new PointerEvent("pointerdown", { ...base, buttons: 1, pointerType: "mouse", isPrimary: true }));
  el.dispatchEvent(new MouseEvent("mousedown", { ...base, buttons: 1 }));
  el.focus?.({ preventScroll: true });
  el.dispatchEvent(new PointerEvent("pointerup", { ...base, pointerType: "mouse", isPrimary: true }));
  el.dispatchEvent(new MouseEvent("mouseup", base));
  el.dispatchEvent(new MouseEvent("click", base));
  const name = String(el.getAttribute("aria-label") || el.innerText || el.tagName).split("\n")[0].replace(/\s+/g, " ").trim().slice(0, 60);
  return { note: `Clicked ${name || el.tagName.toLowerCase()} at ${Math.round(x)}, ${Math.round(y)}.` };
}

export function hoverRef(ref) {
  const el = window.__sakerRefs?.[ref];
  if (!el || !el.isConnected) return { error: `Nothing has ref ${ref} now (the page changed). Read or find again.` };
  el.scrollIntoView({ block: "center", inline: "nearest" });
  const r = el.getBoundingClientRect();
  const base = { bubbles: true, cancelable: true, composed: true, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, view: window };
  for (const type of ["pointerover", "pointerenter"]) el.dispatchEvent(new PointerEvent(type, { ...base, pointerType: "mouse", bubbles: type === "pointerover" }));
  for (const type of ["mouseover", "mouseenter", "mousemove"]) el.dispatchEvent(new MouseEvent(type, { ...base, bubbles: type !== "mouseenter" }));
  el.focus?.({ preventScroll: true });
  return {};
}

export function typeRef(ref, text, submit) {
  const el = window.__sakerRefs?.[ref];
  if (!el || !el.isConnected) return { error: `Nothing has ref ${ref} now (the page changed). Read or find again.` };
  const tag = el.tagName;
  if (tag === "INPUT" && /password/i.test(el.type)) return { error: "Saker never types passwords. Ask the person to sign in themselves." };
  if (tag === "INPUT" && /cc-|card|cvc|cvv/i.test(`${el.autocomplete} ${el.name} ${el.id}`)) return { error: "Saker never types card numbers. Ask the person to pay themselves." };
  if (tag === "SELECT") return { error: "That's a dropdown: use select with the option's text." };
  el.scrollIntoView({ block: "center", inline: "nearest" });
  el.focus();
  if (el.isContentEditable || (!("value" in el) && el.getAttribute("role") === "textbox")) {
    const doc = el.ownerDocument;
    doc.execCommand("selectAll", false);
    doc.execCommand("insertText", false, text);
  } else {
    const proto = tag === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    el.dispatchEvent(new InputEvent("beforeinput", { bubbles: true, cancelable: true, inputType: "insertText", data: text }));
    if (setter) setter.call(el, text); else el.value = text; // works with React-controlled fields too
    el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: text }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }
  if (submit) {
    const opts = { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true, composed: true };
    const handled = !el.dispatchEvent(new KeyboardEvent("keydown", opts)); // the site's own Enter handling ran
    el.dispatchEvent(new KeyboardEvent("keypress", opts));
    el.dispatchEvent(new KeyboardEvent("keyup", opts));
    if (!handled && el.form) el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit();
  }
  return {};
}

/** Pick a dropdown option by its text (or value), or set a checkbox, radio or switch on or off. */
export function selectRef(ref, option) {
  const el = window.__sakerRefs?.[ref];
  if (!el || !el.isConnected) return { error: `Nothing has ref ${ref} now (the page changed). Read or find again.` };
  const want = String(option).trim().toLowerCase();
  el.scrollIntoView({ block: "center", inline: "nearest" });
  if (el.tagName === "SELECT") {
    const opts = [...el.options];
    const found = opts.find((o) => o.text.trim().toLowerCase() === want) || opts.find((o) => o.value.toLowerCase() === want)
      || opts.find((o) => o.text.trim().toLowerCase().includes(want));
    if (!found) return { error: `No option "${option}". The options are: ${opts.map((o) => o.text.trim()).filter(Boolean).slice(0, 30).join(" | ")}` };
    const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value")?.set;
    if (setter) setter.call(el, found.value); else el.value = found.value;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    return { note: `Picked "${found.text.trim()}".` };
  }
  const role = el.getAttribute("role");
  const toggle = (el.tagName === "INPUT" && /checkbox|radio/.test(el.type)) || ["checkbox", "radio", "switch", "menuitemcheckbox"].includes(role);
  if (toggle) {
    const on = el.tagName === "INPUT" ? el.checked : ["true", "mixed"].includes(el.getAttribute("aria-checked") || el.getAttribute("aria-pressed"));
    const wantOn = !/^(off|no|false|untick|uncheck|unchecked|0)$/.test(want);
    if (on !== wantOn) el.click();
    return { note: wantOn ? "Ticked." : "Unticked." };
  }
  if (role === "combobox" || role === "listbox" || el.getAttribute("aria-haspopup")) {
    el.click();
    return { note: "This is a custom list: it's open now. Use find to get the option's ref and click it." };
  }
  return { error: "That isn't a dropdown, checkbox or switch. Use click or type instead." };
}

/** Press keys, e.g. "Escape", "Tab", "shift+Tab", "ArrowDown", "Enter", "ctrl+a", "PageDown". */
export function pressKeys(keys, ref) {
  let el = null;
  if (ref != null) {
    el = window.__sakerRefs?.[ref];
    if (!el || !el.isConnected) return { error: `Nothing has ref ${ref} now (the page changed). Read or find again.` };
    el.focus?.();
  }
  el = el || document.activeElement || document.body;
  while (el?.shadowRoot?.activeElement) el = el.shadowRoot.activeElement;
  const parts = String(keys).split("+").map((p) => p.trim()).filter(Boolean);
  const keyName = parts.pop() || "";
  const mods = new Set(parts.map((p) => p.toLowerCase()));
  const names = { esc: "Escape", escape: "Escape", enter: "Enter", return: "Enter", tab: "Tab", space: " ", backspace: "Backspace", delete: "Delete",
    up: "ArrowUp", down: "ArrowDown", left: "ArrowLeft", right: "ArrowRight", arrowup: "ArrowUp", arrowdown: "ArrowDown", arrowleft: "ArrowLeft",
    arrowright: "ArrowRight", pageup: "PageUp", pagedown: "PageDown", home: "Home", end: "End" };
  const key = names[keyName.toLowerCase()] || (keyName.length === 1 ? keyName : keyName);
  const codes = { Enter: 13, Tab: 9, Escape: 27, " ": 32, Backspace: 8, Delete: 46, ArrowUp: 38, ArrowDown: 40, ArrowLeft: 37, ArrowRight: 39, PageUp: 33, PageDown: 34, Home: 36, End: 35 };
  const keyCode = codes[key] || (key.length === 1 ? key.toUpperCase().charCodeAt(0) : 0);
  const init = { key, code: key.length === 1 ? (/[a-z]/i.test(key) ? `Key${key.toUpperCase()}` : key === " " ? "Space" : "") : key, keyCode, which: keyCode,
    bubbles: true, cancelable: true, composed: true, ctrlKey: mods.has("ctrl") || mods.has("control"), shiftKey: mods.has("shift"),
    altKey: mods.has("alt") || mods.has("option"), metaKey: mods.has("meta") || mods.has("cmd") || mods.has("command") };
  const allowed = el.dispatchEvent(new KeyboardEvent("keydown", init));
  if (key.length === 1 && !init.ctrlKey && !init.metaKey) el.dispatchEvent(new KeyboardEvent("keypress", init));
  el.dispatchEvent(new KeyboardEvent("keyup", init));
  if (!allowed) return {}; // the page handled it
  // What the browser itself would do, since made-up key presses don't do it on their own.
  const field = el.tagName === "INPUT" || el.tagName === "TEXTAREA";
  const focusables = () => [...document.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea, [tabindex]:not([tabindex='-1']), [contenteditable=true]")]
    .filter((x) => !x.disabled && x.getClientRects().length);
  if (key === "Tab") {
    const list = focusables(); const i = list.indexOf(el);
    const next = list[(i + (init.shiftKey ? -1 : 1) + list.length) % list.length];
    next?.focus();
    const name = next && String(next.getAttribute("aria-label") || (next.tagName === "SELECT" ? "" : next.innerText) || next.placeholder || next.name || next.tagName.toLowerCase()).split("\n")[0].trim().slice(0, 60);
    return { note: next ? `Focus moved to ${name}.` : "" };
  }
  if (key === "Enter") {
    if (field && el.form && el.tagName === "INPUT") { el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit(); return {}; }
    if (el.tagName === "A" || el.tagName === "BUTTON" || el.getAttribute("role") === "button") { el.click(); return {}; }
  }
  if (key === " " && (el.tagName === "BUTTON" || /checkbox|radio/.test(el.type || "") || ["checkbox", "switch", "button"].includes(el.getAttribute("role")))) { el.click(); return {}; }
  if (field && (init.ctrlKey || init.metaKey) && key.toLowerCase() === "a") { el.select?.(); return {}; }
  if (field && (key === "Backspace" || key === "Delete")) {
    const setter = Object.getOwnPropertyDescriptor(el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, "value")?.set;
    const start = el.selectionStart ?? el.value.length; const end = el.selectionEnd ?? start;
    const value = start !== end ? el.value.slice(0, start) + el.value.slice(end) : key === "Backspace" ? el.value.slice(0, Math.max(0, start - 1)) + el.value.slice(end) : el.value.slice(0, start) + el.value.slice(end + 1);
    setter ? setter.call(el, value) : (el.value = value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    return {};
  }
  if (el.tagName === "SELECT" && (key === "ArrowDown" || key === "ArrowUp")) {
    el.selectedIndex = Math.max(0, Math.min(el.options.length - 1, el.selectedIndex + (key === "ArrowDown" ? 1 : -1)));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    return {};
  }
  if (!field) {
    const page = window.innerHeight * 0.85;
    const by = { PageDown: page, PageUp: -page, " ": init.shiftKey ? -page : page, ArrowDown: 60, ArrowUp: -60 }[key];
    if (by) window.scrollBy({ top: by });
    if (key === "Home") window.scrollTo({ top: 0 });
    if (key === "End") window.scrollTo({ top: document.documentElement.scrollHeight });
  }
  return {};
}

export function scrollPage(direction, ref) {
  if (ref != null) {
    const el = window.__sakerRefs?.[ref];
    if (!el || !el.isConnected) return { error: `Nothing has ref ${ref} now (the page changed). Read or find again.` };
    el.scrollIntoView({ block: "center", inline: "nearest" });
    return {};
  }
  // Scroll the biggest scrollable area if the page itself doesn't scroll (chat apps, mail, feeds).
  const page = document.scrollingElement;
  let box = page.scrollHeight > page.clientHeight + 10 ? null : [...document.querySelectorAll("*")]
    .filter((e) => e.scrollHeight > e.clientHeight + 40 && /auto|scroll/.test(getComputedStyle(e).overflowY))
    .sort((a, b) => b.clientHeight * b.clientWidth - a.clientHeight * a.clientWidth)[0];
  const by = (direction === "up" ? -0.85 : 0.85) * (box ? box.clientHeight : window.innerHeight);
  (box || window).scrollBy({ top: by });
  return {};
}

/** Runs in the page's own world: keeps errors, warnings and requests so Saker can read them (console and network). */
export function consoleHook() {
  if (window.__sakerConsole) return {};
  const log = (window.__sakerConsole = []);
  const net = (window.__sakerNet = []);
  const keep = (kind, text) => { log.push({ kind, text: String(text).slice(0, 500), at: Date.now() }); if (log.length > 200) log.shift(); };
  const request = (entry) => { net.push(entry); if (net.length > 150) net.shift(); };
  const show = (args) => args.map((a) => { try { return a instanceof Error ? `${a.name}: ${a.message}` : typeof a === "object" ? JSON.stringify(a) : String(a); } catch { return String(a); } }).join(" ");
  for (const kind of ["error", "warn"]) {
    const original = console[kind];
    console[kind] = function (...args) { keep(kind, show(args)); return original.apply(this, args); };
  }
  window.addEventListener("error", (e) => keep("error", e.message || "Script error"));
  window.addEventListener("unhandledrejection", (e) => keep("error", `Unhandled promise: ${show([e.reason])}`));
  const realFetch = window.fetch;
  window.fetch = async function (...args) {
    const started = performance.now();
    const method = String(args[1]?.method || args[0]?.method || "GET").toUpperCase();
    const url = String(args[0]?.url || args[0]).slice(0, 300);
    try {
      const res = await realFetch.apply(this, args);
      request({ method, url: res.url || url, status: res.status, ms: Math.round(performance.now() - started), type: "fetch" });
      if (!res.ok) keep("network", `${res.status} ${res.url}`);
      return res;
    } catch (err) {
      request({ method, url, status: 0, ms: Math.round(performance.now() - started), type: "fetch", error: String(err?.message || err).slice(0, 120) });
      keep("network", `Failed ${url}: ${err?.message || err}`); throw err;
    }
  };
  const open = XMLHttpRequest.prototype.open; const sendXhr = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) { this.__saker = { method: String(method).toUpperCase(), url: String(url).slice(0, 300) }; return open.call(this, method, url, ...rest); };
  XMLHttpRequest.prototype.send = function (...args) {
    const info = this.__saker; const started = performance.now();
    if (info) this.addEventListener("loadend", () => {
      request({ ...info, url: this.responseURL || info.url, status: this.status, ms: Math.round(performance.now() - started), type: "xhr" });
      if (this.status === 0 || this.status >= 400) keep("network", `${this.status || "Failed"} ${this.responseURL || info.url}`);
    });
    return sendXhr.apply(this, args);
  };
  return {};
}

/** Runs in the page's own world: what consoleHook kept. */
export function consoleRead() {
  const log = window.__sakerConsole;
  if (!log) return { text: "Nothing captured yet: Saker starts listening when it opens or is given a tab. Reload the page to see errors from the start." };
  if (!log.length) return { text: "No errors, warnings or failed requests so far." };
  return { text: log.map((e) => `[${e.kind}] ${e.text}`).join("\n").slice(-8000) };
}

/** Runs in the page's own world: the requests the page made since Saker started listening (newest last). */
export function networkRead() {
  const net = window.__sakerNet;
  if (!net) return { text: "Nothing captured yet: reload the page after Saker starts using the tab to see its requests." };
  if (!net.length) return { text: "No requests since Saker started listening." };
  return { text: net.slice(-80).map((r) => `${r.method} ${r.status || "failed"} ${r.ms}ms ${r.url}${r.error ? ` (${r.error})` : ""}`).join("\n") };
}

/**
 * While Saker works in a tab: a soft green glow around the page and a "Saker is working" bar with Stop, like
 * Claude in Chrome. Each step renews it; it fades by itself a few seconds after the last one.
 */
export function workingOverlay(job, label) {
  const HOLD = 9000;
  let host = document.getElementById("saker-working");
  if (!host) {
    host = document.createElement("div");
    host.id = "saker-working";
    host.style.cssText = "position:fixed;inset:0;pointer-events:none;z-index:2147483646";
    const root = host.attachShadow({ mode: "closed" });
    root.innerHTML = `<style>
      .glow{position:fixed;inset:0;border-radius:0;box-shadow:inset 0 0 0 2px rgba(32,180,134,.9),inset 0 0 28px 6px rgba(32,180,134,.35);animation:b 2.4s ease-in-out infinite;transition:opacity .4s}
      @keyframes b{50%{box-shadow:inset 0 0 0 2px rgba(32,180,134,.6),inset 0 0 18px 2px rgba(32,180,134,.2)}}
      .bar{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);display:flex;align-items:center;gap:10px;padding:7px 8px 7px 14px;
        background:#262624;color:#f2f0ea;border:1px solid #3d3c38;border-radius:999px;box-shadow:0 8px 28px rgba(0,0,0,.35);
        font:500 13px/1.2 system-ui,-apple-system,"Segoe UI",sans-serif;pointer-events:auto;transition:opacity .4s;max-width:min(560px,92vw)}
      .mark{flex:none;animation:p 2.6s cubic-bezier(.6,0,.3,1) infinite}
      @keyframes p{60%,100%{transform:rotate(180deg)}}
      .txt{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
      button{font:600 12.5px system-ui,sans-serif;border:0;border-radius:999px;padding:6px 12px;background:#3d3c38;color:#f2f0ea;cursor:pointer}
      button:hover{background:#c0532b}
      @media (prefers-reduced-motion:reduce){.glow,.mark{animation:none}}
    </style><div class="glow"></div><div class="bar" role="status"><svg class="mark" width="15" height="15" viewBox="5 5 22 22" fill="#20b486" aria-hidden="true"><path d="M16 6.5A9.5 9.5 0 0 0 6.5 16h4.7a4.8 4.8 0 0 1 4.8-4.8h9.5V6.5z"/><path d="M16 25.5A9.5 9.5 0 0 0 25.5 16h-4.7a4.8 4.8 0 0 1-4.8 4.8H6.5v4.7z"/></svg><span class="txt"></span><button type="button">Stop</button></div>`;
    root.querySelector("button").addEventListener("click", () => {
      try { chrome.runtime.sendMessage({ type: "page-stop", job: host.dataset.job || null }); } catch { /* extension reloaded */ }
      host.remove();
    });
    host.__root = root;
    document.documentElement.append(host);
  }
  host.dataset.job = job || "";
  host.__root.querySelector(".txt").textContent = label ? `Saker: ${label}` : "Saker is working on this page";
  clearTimeout(host.__timer);
  host.__timer = setTimeout(() => host.remove(), HOLD);
  return {};
}

export function hideOverlay() {
  document.getElementById("saker-working")?.remove();
  return {};
}

/** Records what the person does in this tab, for "Record a workflow". Sends each step to the extension. */
export function recorder() {
  if (window.__sakerRecorder) return {};
  window.__sakerRecorder = true;
  const label = (el) => (el.getAttribute("aria-label") || el.innerText || el.value || el.placeholder || el.title || el.alt || el.name || el.id || "")
    .replace(/\s+/g, " ").trim().slice(0, 80);
  const kind = (el) => {
    const tag = el.tagName.toLowerCase();
    if (tag === "a" || el.getAttribute("role") === "link") return "link";
    if (tag === "select") return "dropdown";
    if (tag === "input" && /checkbox|radio/.test(el.type)) return el.type;
    if (tag === "input" || tag === "textarea" || el.isContentEditable) return "field";
    return "button";
  };
  const send = (text) => { try { chrome.runtime.sendMessage({ type: "rec-step", text }); } catch { /* extension reloaded */ } };
  document.addEventListener("click", (e) => {
    const el = e.target.closest("a, button, input, select, textarea, summary, [role=button], [role=link], [role=tab], [role=menuitem], [role=checkbox], [contenteditable=true]");
    if (!el || (el.tagName === "INPUT" && /text|email|search|url|tel|number|password/.test(el.type))) return;
    const name = label(el);
    if (name) send(`Click the ${kind(el)} "${name}"`);
  }, true);
  document.addEventListener("change", (e) => {
    const el = e.target;
    if (!el || !el.tagName) return;
    const name = label(el.labels?.[0] || el) || label(el);
    const sensitive = el.tagName === "INPUT" && /password|cc-|card/i.test(`${el.type} ${el.autocomplete} ${el.name}`);
    if (el.tagName === "SELECT") send(`Choose "${el.options[el.selectedIndex]?.text || el.value}" in "${name}"`);
    else if (el.tagName === "INPUT" && /checkbox|radio/.test(el.type)) send(`${el.checked ? "Tick" : "Untick"} "${name}"`);
    else if (sensitive) send(`Ask me to fill in "${name}" myself (it's private)`);
    else if (el.value) send(`Type "${String(el.value).slice(0, 200)}" into "${name}"`);
  }, true);
  document.addEventListener("submit", () => send("Submit the form"), true);
  return {};
}
