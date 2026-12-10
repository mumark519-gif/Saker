// These run inside the page (chrome.scripting.executeScript serialises each function on its own,
// so each one must be self-contained).

/** The page as text Saker can read: visible text, then every link, button and field with a number (ref). */
export function snapshot() {
  const visible = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none";
  };
  const label = el => (el.getAttribute("aria-label") || el.innerText || el.value || el.placeholder || el.title || el.alt || el.name || "")
    .replace(/\s+/g, " ").trim().slice(0, 120);
  document.querySelectorAll("[data-saker-ref]").forEach(el => el.removeAttribute("data-saker-ref"));
  const items = [];
  const selector = "a[href], button, input:not([type=hidden]), textarea, select, [role=button], [role=link], [role=tab], [role=menuitem], [role=checkbox], [role=switch], [contenteditable=true], summary";
  let n = 0;
  for (const el of document.querySelectorAll(selector)) {
    if (!visible(el) || n >= 300) continue;
    n += 1;
    el.setAttribute("data-saker-ref", String(n));
    const tag = el.tagName.toLowerCase();
    const type = tag === "input" ? `${el.type || "text"} field` : tag === "textarea" || el.isContentEditable ? "text box" : tag === "select" ? "dropdown"
      : tag === "a" || el.getAttribute("role") === "link" ? "link" : "button";
    const sensitive = tag === "input" && /password|cc-|card/i.test(`${el.type} ${el.autocomplete} ${el.name}`);
    const value = tag === "input" || tag === "textarea" ? (sensitive ? " (hidden)" : el.value ? ` = "${String(el.value).slice(0, 60)}"` : "") : "";
    const href = tag === "a" && el.href && !el.href.startsWith("javascript:") ? ` → ${el.href.slice(0, 120)}` : "";
    items.push(`[${n}] ${type}: ${label(el) || "(no label)"}${value}${href}${el.disabled ? " (disabled)" : ""}`);
  }
  const text = (document.body?.innerText || "").replace(/\n{3,}/g, "\n\n").trim().slice(0, 20000);
  const where = `${Math.round(window.scrollY)} of ${Math.max(0, document.documentElement.scrollHeight - window.innerHeight)} px scrolled`;
  return { text: `${document.title}\n${location.href}\n(${where})\n\n${text}\n\n--- Things you can use (ref) ---\n${items.join("\n")}` };
}

export function clickRef(ref) {
  const el = document.querySelector(`[data-saker-ref="${ref}"]`);
  if (!el) return { error: `Nothing has ref ${ref} now. Read the page again.` };
  el.scrollIntoView({ block: "center" });
  el.focus?.();
  el.click();
  return {};
}

export function typeRef(ref, text, submit) {
  const el = document.querySelector(`[data-saker-ref="${ref}"]`);
  if (!el) return { error: `Nothing has ref ${ref} now. Read the page again.` };
  if (el.tagName === "INPUT" && /password/i.test(el.type)) return { error: "Saker never types passwords. Ask the person to sign in themselves." };
  if (el.tagName === "INPUT" && /cc-|card/i.test(`${el.autocomplete} ${el.name}`)) return { error: "Saker never types card numbers. Ask the person to pay themselves." };
  el.scrollIntoView({ block: "center" });
  el.focus();
  if (el.isContentEditable) {
    document.execCommand("selectAll", false);
    document.execCommand("insertText", false, text);
  } else {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    if (setter) setter.call(el, text); else el.value = text; // works with React-controlled fields too
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }
  if (submit) {
    const opts = { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true };
    const handled = !el.dispatchEvent(new KeyboardEvent("keydown", opts)); // the site's own Enter handling ran
    el.dispatchEvent(new KeyboardEvent("keypress", opts));
    el.dispatchEvent(new KeyboardEvent("keyup", opts));
    if (!handled && el.form) el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit();
  }
  return {};
}
