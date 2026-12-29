// Saker's side panel, like Claude in Chrome: one chat at a time on the page you're on. Watch Saker work step by
// step, approve what needs your OK right here, ask follow-ups, go back to recent chats, save shortcuts, record a
// workflow and run shortcuts on a schedule.
import { markdown } from "./md.js";

const $ = (id) => document.getElementById(id);
const DONE = new Set(["completed", "failed", "cancelled"]);
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const HISTORY = 30;
let timer = null;
let slashIndex = 0;
let shown = "";        // the last chat drawn, so polling only redraws when something changed
let chat = null;       // the open chat's latest status
const openSteps = new Set(); // turns whose steps the person opened

async function stored() {
  return chrome.storage.local.get(["token", "paused", "server", "panelTasks", "shortcuts", "prefs", "goals", "notify", "current"]);
}
const send = (message) => chrome.runtime.sendMessage(message);
const uid = () => Math.random().toString(36).slice(2, 10);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
const svg = (path, size = 14) => {
  const n = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  n.setAttribute("width", size); n.setAttribute("height", size); n.setAttribute("viewBox", "0 0 24 24"); n.setAttribute("fill", "none");
  n.setAttribute("stroke", "currentColor"); n.setAttribute("stroke-width", "2"); n.setAttribute("stroke-linecap", "round"); n.setAttribute("stroke-linejoin", "round");
  n.setAttribute("aria-hidden", "true");
  n.innerHTML = path; // fixed icon paths from this file, never page or answer text
  return n;
};
const ICON = {
  check: '<path d="M20 6 9 17l-5-5"/>', x: '<path d="M18 6 6 18M6 6l12 12"/>', copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  bolt: '<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/>', open: '<path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  chevron: '<path d="m9 18 6-6-6-6"/>',
  down: '<path d="m6 9 6 6 6-6"/>', globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.7 5.6 3.7 9s-1.2 6.4-3.7 9c-2.5-2.6-3.7-5.6-3.7-9S9.5 5.6 12 3Z"/>',
  tabs: '<rect x="3" y="8" width="14" height="12" rx="2"/><path d="M7 8V6a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2"/>', tab: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/>',
  record: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3.5"/>', lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  bell: '<path d="M6 9a6 6 0 0 1 12 0c0 6 2.5 7 2.5 7h-17S6 15 6 9Z"/><path d="M10 20a2.2 2.2 0 0 0 4 0"/>', pause: '<path d="M9 5v14M15 5v14"/>', play: '<path d="M7 5v14l11-7Z"/>',
  out: '<path d="M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4M15 16l4-4-4-4M19 12H9"/>', file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 3v5h5"/>', arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  retry: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
};

// The turning S beside live steps: the logo's S in green, without its tile.
const mark = (size) => { const n = document.querySelector(".hello .logo").cloneNode(true); n.querySelector("rect").remove(); n.querySelector("g").setAttribute("fill", "currentColor"); n.setAttribute("class", "mark"); n.setAttribute("viewBox", "5 5 22 22"); n.setAttribute("width", size); n.setAttribute("height", size); return n; };
const site = (s) => (s.server || "https://work.saker.llc").replace(/\/$/, "") + "/";

// What the message box is set to (remembered between chats).
const MODES = [
  { id: "act", label: "Act", detail: "Works on its own and asks before anything important" },
  { id: "plan", label: "Plan first", detail: "Shows you the plan before it starts" },
  { id: "ask", label: "Ask first", detail: "Asks before every step" },
];
const SCOPES = [
  { id: "tab", label: "This tab", detail: "The page you're on", icon: "tab" },
  { id: "window", label: "All tabs in this window", detail: "Up to 12 tabs", icon: "tabs" },
  { id: "none", label: "No tab", detail: "Saker opens its own", icon: "globe" },
];
const choice = { mode: "act", scope: "tab", model: "auto" };
let models = [{ id: "auto", label: "Auto", description: "Picks the right model for each task", available: true }];

// ---------------------------------------------------------------- menus

let popFor = null;
function closePop(focus = false) {
  if (!popFor) return;
  $("pop").hidden = true; popFor.setAttribute("aria-expanded", "false");
  if (focus) popFor.focus();
  popFor = null;
}

/** Opens a menu at a button. Items: { label, detail, icon, on, locked, href, run }, or null for a line. */
function openPop(button, items) {
  if (popFor === button) { closePop(); return; }
  closePop();
  const box = $("pop");
  box.replaceChildren(...items.map((item) => {
    if (!item) return el("hr");
    const row = el(item.href ? "a" : "button", item.locked ? "locked" : "");
    if (item.href) { row.href = item.href; row.target = "_blank"; row.rel = "noopener"; } else row.type = "button";
    row.setAttribute("role", item.on === undefined ? "menuitem" : "menuitemradio");
    if (item.on !== undefined) row.setAttribute("aria-checked", String(!!item.on));
    if (item.icon) row.append(svg(ICON[item.icon], 16));
    const label = el("span", "label", item.label);
    if (item.detail) label.append(el("small", null, item.detail));
    row.append(label);
    if (item.on) { const tick = svg(ICON.check, 16); tick.classList.add("on"); row.append(tick); }
    if (item.locked) row.append(svg(ICON.lock, 15));
    row.addEventListener("click", () => { closePop(true); item.run?.(); });
    return row;
  }));
  box.hidden = false; popFor = button; button.setAttribute("aria-expanded", "true");
  const at = button.getBoundingClientRect(); const size = box.getBoundingClientRect(); const wide = document.documentElement.clientWidth;
  box.style.left = `${Math.max(12, Math.min(at.left, wide - size.width - 12))}px`;
  box.style.top = at.top > innerHeight / 2 ? `${Math.max(12, at.top - size.height - 6)}px` : `${at.bottom + 4}px`;
  (box.querySelector('[aria-checked="true"]') || box.querySelector("button, a"))?.focus();
}
$("pop").addEventListener("keydown", (e) => {
  const rows = [...$("pop").querySelectorAll("button, a")];
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (step) { e.preventDefault(); rows[(rows.indexOf(document.activeElement) + step + rows.length) % rows.length].focus(); }
  else if (e.key === "Tab") closePop();
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closePop(true); hideSlash(); } });
document.addEventListener("click", (e) => { if (popFor && !$("pop").contains(e.target) && !popFor.contains(e.target)) closePop(); });
window.addEventListener("resize", () => closePop());

// ---------------------------------------------------------------- linking and views

async function render() {
  const s = await stored();
  const linked = !!s.token;
  $("unlinked").hidden = linked;
  $("top").hidden = !linked;
  $("pausedBar").hidden = !linked || !s.paused;
  $("server").value = s.server || "";
  show(linked ? "chat" : "none");
  if (linked) {
    applyPrefs(s.prefs || {});
    await Promise.all([showTab(), loadModels(), showRecording(), takeDraft()]);
    await refresh(true);
  }
}

function show(view) {
  $("linked").hidden = view !== "chat";
  $("composer").hidden = view !== "chat";
  $("historyView").hidden = view !== "history";
  $("shortcutsView").hidden = view !== "shortcuts";
}

// Like Claude in Chrome: sign in on Saker's site, which links this Chrome for you. No code to copy.
function signInWaiting(on) {
  $("signIn").textContent = on ? "Open the sign-in page again" : "Sign in to Saker";
  $("signInWait").hidden = !on; $("signInHint").hidden = on;
}
$("signIn").addEventListener("click", async () => {
  $("pairError").hidden = true;
  const reply = await send({ type: "sign-in", server: $("server").value.trim() || undefined });
  if (!reply?.ok) { $("pairError").textContent = reply?.error || "Couldn't open Saker. Check your connection and try again."; $("pairError").hidden = false; return; }
  signInWaiting(true);
});
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.token) {
    signInWaiting(false);
    void render();
  }
});

$("pair").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("pairError").hidden = true;
  const button = e.submitter; button.disabled = true; button.textContent = "Linking…";
  const name = `Chrome on ${navigator.userAgentData?.platform || navigator.platform || "this computer"}`;
  const reply = await send({ type: "pair", code: $("code").value.trim(), server: $("server").value.trim() || undefined, name });
  button.disabled = false; button.textContent = "Link";
  if (!reply?.ok) { $("pairError").textContent = reply?.error || "That didn't work."; $("pairError").hidden = false; return; }
  await render();
});

// ---------------------------------------------------------------- menu

$("menuBtn").addEventListener("click", async () => {
  const s = await stored();
  openPop($("menuBtn"), [
    { label: "Shortcuts and schedules", icon: "bolt", run: () => void openShortcuts() },
    { label: s.notify === false ? "Turn on notifications" : "Turn off notifications", icon: "bell", run: () => void chrome.storage.local.set({ notify: s.notify === false }) },
    { label: s.paused ? "Resume Saker" : "Pause Saker in this Chrome", icon: s.paused ? "play" : "pause", run: () => void pause(!s.paused) },
    { label: "Open Saker", icon: "open", href: site(s) },
    null,
    { label: "Sign out", icon: "out", run: () => $("outDialog").showModal() },
  ]);
});
const pause = (paused) => chrome.storage.local.set({ paused }); // the change redraws the panel
$("resume").addEventListener("click", () => void pause(false));
$("outCancel").addEventListener("click", () => $("outDialog").close());
$("unlink").addEventListener("click", async () => {
  await send({ type: "sign-out" });
  $("outDialog").close();
  await render();
});
$("historyBtn").addEventListener("click", () => { if ($("historyView").hidden) void openHistory(); else show("chat"); });
$("historyBack").addEventListener("click", () => show("chat"));
$("newChat").addEventListener("click", () => void newChat());

async function newChat() {
  await chrome.storage.local.set({ current: null });
  openSteps.clear();
  show("chat");
  await refresh(true);
  $("goal").focus();
}

// ---------------------------------------------------------------- choices (remembered)

function applyPrefs(prefs) {
  for (const key of ["mode", "scope", "model"]) if (prefs[key]) choice[key] = prefs[key];
  showChoices();
}
function showChoices() {
  $("modeBtn").firstElementChild.textContent = (MODES.find((m) => m.id === choice.mode) || MODES[0]).label;
  $("modelBtn").firstElementChild.textContent = (models.find((m) => m.id === choice.model) || models[0]).label;
}
async function choose(key, value) {
  choice[key] = value;
  showChoices();
  if (key === "scope") void showTab();
  await chrome.storage.local.set({ prefs: { ...choice } });
}

$("modeBtn").addEventListener("click", () => openPop($("modeBtn"), MODES.map((m) => ({ ...m, on: m.id === choice.mode, run: () => void choose("mode", m.id) }))));
$("scopeBtn").addEventListener("click", () => openPop($("scopeBtn"), SCOPES.map((m) => ({ ...m, on: m.id === choice.scope, run: () => void choose("scope", m.id) }))));
$("modelBtn").addEventListener("click", async () => {
  const { server } = await stored();
  // Models a bigger plan opens are shown with a lock; ones this server can't run are left out.
  openPop($("modelBtn"), models.filter((m) => m.available || m.plan_locked).map((m) => (m.available
    ? { label: m.label, detail: m.description, on: m.id === choice.model, run: () => void choose("model", m.id) }
    : { label: m.label, detail: m.reason || "On a bigger plan", locked: true, href: `${site({ server })}#/settings/billing` })));
});
$("plusBtn").addEventListener("click", () => openPop($("plusBtn"), [
  { label: "Use a shortcut", detail: "Prompts you saved", icon: "bolt", run: () => { $("goal").value = "/"; $("goal").focus(); void updateSlash(); sendButton(); } },
  { label: "Record a workflow", detail: "Do it once and Saker can repeat it", icon: "record", run: () => void record() },
  { label: "Manage shortcuts and schedules", icon: "tabs", run: () => void openShortcuts() },
]));

async function loadModels() {
  const reply = await send({ type: "models" });
  const list = reply?.ok ? reply.models.models || [] : [];
  if (list.length) models = list;
  if (!models.some((m) => m.id === choice.model && m.available)) choice.model = "auto";
  showChoices();
}

// ---------------------------------------------------------------- the tab(s) you're on

async function currentTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab && /^https?:/.test(tab.url || "") ? tab : null;
}

async function windowTabs() {
  const tabs = await chrome.tabs.query({ currentWindow: true });
  return tabs.filter((t) => /^https?:/.test(t.url || "")).slice(0, 12);
}

async function showTab() {
  const icon = $("tabFavicon");
  const say = (text, kind) => { $("tabTitle").textContent = text; icon.replaceChildren(svg(ICON[kind], 14)); };
  if (choice.scope === "none") { say("No tab", "globe"); void suggest(null); return; }
  if (choice.scope === "window") { const n = (await windowTabs()).length; say(n ? `${n} tab${n === 1 ? "" : "s"} in this window` : "No web pages open", "tabs"); void suggest(null); return; }
  const tab = await currentTab();
  say(tab ? (tab.title || new URL(tab.url).hostname) : "This page can't be shared", "tab");
  if (tab?.favIconUrl && /^https?:|^data:image\//.test(tab.favIconUrl)) {
    const img = el("img"); img.alt = "";
    img.addEventListener("load", () => { if ($("tabTitle").textContent === (tab.title || new URL(tab.url).hostname)) icon.replaceChildren(img); });
    img.src = tab.favIconUrl;
  }
  void suggest(tab);
}
chrome.tabs.onActivated.addListener(() => void showTab());
chrome.tabs.onUpdated.addListener((_id, info) => { if (info.title || info.url || info.favIconUrl) void showTab(); });

// What to try on this kind of page, when there's no chat yet.
async function suggest(tab) {
  const url = tab?.url || "";
  const host = (() => { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; } })();
  let ideas;
  if (/mail\.google|outlook|mail\./.test(host)) ideas = ["Summarize my unread emails", "Draft replies to the emails that need one", "Find my latest invoice"];
  else if (/amazon|daraz|ebay|aliexpress|shop|store|cart/.test(host + url)) ideas = ["Compare this with two other stores", "Summarize the reviews", "Is this a good price?"];
  else if (/docs\.google|notion|confluence/.test(host)) ideas = ["Summarize this document", "List the action items", "Improve the writing"];
  else if (/youtube/.test(host)) ideas = ["Summarize this video's page", "Find the key points in the comments", "Find similar videos"];
  else if (/linkedin|indeed|careers|jobs/.test(host + url)) ideas = ["Summarize this job", "How well do I fit this role?", "Fill this application from my details"];
  else if (tab) ideas = ["Summarize this page", "Explain this simply", "Find what I need on this site"];
  else ideas = ["Research a topic and give me sources", "Plan a trip for next weekend", "Compare three laptops under $800"];
  $("suggestions").replaceChildren(...ideas.map((text) => {
    const b = el("button", "chip"); b.type = "button"; b.append(svg(ICON.arrow, 15), el("span", null, text));
    b.addEventListener("click", () => { $("goal").value = text; grow(); sendButton(); $("goal").focus(); });
    return b;
  }));
  const hour = new Date().getHours();
  $("greeting").textContent = hour < 5 ? "Working late?" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}

// A right-click "Ask Saker" left a draft for the message box.
async function takeDraft() {
  const { draft } = await chrome.storage.session.get("draft");
  if (!draft) return;
  await chrome.storage.session.remove("draft");
  $("goal").value = draft; grow(); sendButton(); $("goal").focus();
}
chrome.storage.session.onChanged?.addListener((changes) => { if (changes.draft?.newValue) void takeDraft(); });

// ---------------------------------------------------------------- the message box

function grow() { const t = $("goal"); t.style.height = "auto"; t.style.height = `${Math.min(180, t.scrollHeight)}px`; }

$("goal").addEventListener("keydown", (e) => {
  if (!$("slash").hidden) {
    const items = [...$("slash").querySelectorAll("button")];
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); slashIndex = (slashIndex + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length; markSlash(); return; }
    if ((e.key === "Enter" || e.key === "Tab") && items[slashIndex]) { e.preventDefault(); items[slashIndex].click(); return; }
  }
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("composer").requestSubmit(); }
});
$("goal").addEventListener("input", () => { grow(); sendButton(); void updateSlash(); });

async function sharedTabs(scope) {
  let tab = null; let tabs = [];
  if (scope === "tab") { const t = await currentTab(); if (t) tab = { id: t.id, url: t.url, title: t.title || "" }; }
  if (scope === "window") {
    const active = await currentTab();
    const all = await windowTabs();
    const ordered = active ? [active, ...all.filter((t) => t.id !== active.id)] : all;
    tabs = ordered.map((t) => ({ id: t.id, url: t.url, title: t.title || "" }));
    tab = tabs[0] || null;
  }
  return { tab, tabs };
}

function working(t) { return t && !DONE.has(t.status) && !t.waiting; }

function sendButton() {
  const busy = working(chat);
  $("send").dataset.mode = busy ? "stop" : "send";
  $("send").dataset.empty = String(!$("goal").value.trim());
  $("send").setAttribute("aria-label", busy ? "Stop" : "Send");
  $("send").title = busy ? "Stop Saker" : "Send";
  $("goal").placeholder = !chat ? "How can I help?"
    : chat.waiting?.kind === "question" ? "Answer Saker…" : busy ? "Saker is working…" : "Reply…";
}

$("composer").addEventListener("submit", async (e) => {
  e.preventDefault();
  if ($("send").dataset.mode === "stop" && chat) {
    $("send").disabled = true;
    await send({ type: "stop", id: chat.id });
    $("send").disabled = false;
    await refresh(true);
    return;
  }
  const text = $("goal").value.trim();
  if (!text) return;
  $("sendError").hidden = true; $("send").disabled = true;
  const { scope } = choice;
  let reply;
  if (chat && !working(chat)) {
    const { tab } = await sharedTabs(scope === "none" ? "none" : "tab");
    reply = await send({ type: "reply", id: chat.id, text, tab, model: choice.model });
  } else {
    const { tab, tabs } = await sharedTabs(scope);
    reply = await send({ type: "start", goal: text, tab, tabs, mode: choice.mode, model: choice.model });
    if (reply?.ok) await chrome.storage.local.set({ current: reply.task.id });
  }
  $("send").disabled = false;
  if (!reply?.ok) { $("sendError").textContent = reply?.error || "That didn't send. Check your connection and try again."; $("sendError").hidden = false; return; }
  $("goal").value = ""; grow(); sendButton(); hideSlash();
  await refresh(true);
  scrollDown(true);
});

// ---------------------------------------------------------------- the chat

function scrollDown(force) {
  const box = $("linked");
  if (force || box.scrollHeight - box.scrollTop - box.clientHeight < 120) box.scrollTop = box.scrollHeight;
}

function stepIcon(status) {
  const span = el("span", "step-icon");
  span.dataset.status = status || "done";
  if (status === "running" || status === "waiting") span.append(el("span", "spin"));
  else span.append(svg(status === "declined" || status === "failed" ? ICON.x : ICON.check, 14));
  return span;
}

function stepsBlock(turn, index, live) {
  if (!turn.steps.length && !live) return null;
  const box = el("details", "steps");
  const key = `${chat.id}:${index}`;
  box.open = live || openSteps.has(key);
  box.addEventListener("toggle", () => { if (box.open) openSteps.add(key); else openSteps.delete(key); });
  const summary = el("summary");
  const last = turn.steps[turn.steps.length - 1];
  if (live) { summary.classList.add("live-row"); summary.append(mark(15), el("span", "shimmer", last ? last.label : "Getting started…")); }
  else summary.append(el("span", null, `Did ${turn.steps.length} step${turn.steps.length === 1 ? "" : "s"}`));
  if (turn.steps.length) summary.append(svg(ICON.chevron, 13));
  box.append(summary);
  const list = el("ol");
  for (const step of turn.steps) {
    const li = el("li");
    li.append(stepIcon(step.status), el("span", null, step.label));
    list.append(li);
  }
  box.append(list);
  return box;
}

function sourcesOf(turn) {
  const seen = new Map();
  for (const step of turn.steps) for (const s of step.sources || []) if (!seen.has(s.url)) seen.set(s.url, s);
  return [...seen.values()].slice(0, 8);
}

function sourcesBlock(list) {
  if (!list.length) return null;
  const box = el("div", "sources");
  list.filter((s) => /^https?:\/\//i.test(s.url)).forEach((s) => {
    const a = el("a", "source"); a.href = s.url; a.target = "_blank"; a.rel = "noopener";
    let host = ""; try { host = new URL(s.url).hostname.replace(/^www\./, ""); } catch { /* bad url */ }
    a.append(el("span", "src-title", s.title || host));
    if (s.title && s.title !== host) a.append(el("span", "src-host", host));
    a.title = s.url;
    box.append(a);
  });
  return box;
}

function actionButton(label, icon, onClick) {
  const b = el("button", "act"); b.type = "button"; b.title = label; b.setAttribute("aria-label", label);
  b.append(svg(icon, 15));
  b.addEventListener("click", () => onClick(b));
  return b;
}

function answerActions(t, turn, last) {
  const row = el("div", "answer-actions");
  row.append(actionButton("Copy", ICON.copy, async (b) => {
    try { await navigator.clipboard.writeText(turn.answer); b.replaceChildren(svg(ICON.check, 15)); setTimeout(() => b.replaceChildren(svg(ICON.copy, 15)), 1400); } catch { /* blocked */ }
  }));
  if (last && t.status === "completed") {
    row.append(actionButton("Save as shortcut", ICON.bolt, async () => {
      const { goals = {} } = await stored();
      editShortcut({ id: null, name: t.title.slice(0, 60), prompt: goals[t.id] || turn.user || t.title, mode: "act", schedule: null });
    }));
  }
  const open = el("a", "act"); open.href = t.url; open.target = "_blank"; open.rel = "noopener"; open.title = "Open in Saker"; open.setAttribute("aria-label", "Open in Saker");
  open.append(svg(ICON.open, 15));
  row.append(open);
  return row;
}

function askCard(title, text, ...buttons) {
  const card = el("div", "ask");
  card.append(el("b", null, title), el("p", null, text));
  if (buttons.length) { const row = el("div", "ask-actions"); row.append(...buttons); card.append(row); }
  return card;
}
function askButton(label, cls, onClick) { const b = el("button", cls, label); b.type = "button"; b.addEventListener("click", onClick); return b; }
function openLink(t, label) { const a = el("a", "ghost", label); a.href = t.url; a.target = "_blank"; a.rel = "noopener"; return a; }
function fail(reply) { if (reply?.ok) return; $("sendError").textContent = reply?.error || "That didn't work. Try again."; $("sendError").hidden = false; }

function waitingCard(t) {
  if (t.waiting.kind === "approval") {
    const decide = async (approve) => {
      allow.disabled = deny.disabled = true;
      fail(await send({ type: "decide", id: t.id, approve }));
      await refresh(true);
    };
    const allow = askButton("Allow", "primary", () => void decide(true));
    const deny = askButton("Don't allow", "ghost", () => void decide(false));
    return askCard("Saker needs your OK", t.waiting.text || "Saker wants to go on with the next step.", allow, deny);
  }
  if (t.waiting.kind === "question") return askCard("Saker has a question", t.waiting.text || "Answer in the message box.");
  return askCard("Saker needs something from you", t.waiting.text || "Open the chat in Saker to go on.", openLink(t, "Open in Saker"));
}

function failedCard(t, turn) {
  const again = askButton("Try again", "primary", async () => {
    again.disabled = true;
    const { tab } = await sharedTabs(choice.scope === "none" ? "none" : "tab");
    fail(await send({ type: "reply", id: t.id, text: "Try again.", tab, model: choice.model }));
    await refresh(true);
  });
  return askCard("That didn't work", t.error || "Saker couldn't finish this.", ...(turn.user ? [again] : []), openLink(t, "Open in Saker"));
}

function filesBlock(t, files) {
  return files.map((name) => {
    const a = el("a", "file"); a.href = t.url; a.target = "_blank"; a.rel = "noopener"; a.title = "Open in Saker";
    a.append(svg(ICON.file, 17), el("span", null, name), svg(ICON.open, 14));
    return a;
  });
}

function draw(t) {
  const box = $("chat");
  if (!t) { box.replaceChildren(); $("empty").hidden = false; $("headTitle").textContent = "Saker"; return; }
  $("empty").hidden = true;
  $("headTitle").textContent = t.title || "Saker";
  const turns = t.turns?.length ? t.turns : [{ user: t.title, steps: (t.activity || []).map((label) => ({ label, status: "done" })), answer: t.answer }];
  const nodes = [];
  turns.forEach((turn, i) => {
    const last = i === turns.length - 1;
    const live = last && working(t);
    if (turn.user) { const u = el("div", "msg-user"); u.append(el("div", "bubble", turn.user)); nodes.push(u); }
    const saker = el("div", "msg-saker");
    const steps = stepsBlock(turn, i, live);
    if (steps) saker.append(steps);
    const text = turn.answer || (live ? t.draft : "");
    if (text) {
      const answer = el("div", "answer md");
      answer.innerHTML = markdown(text); // markdown() escapes everything and only allows http(s) links
      if (live) answer.classList.add("streaming");
      saker.append(answer);
    }
    if (turn.files?.length) saker.append(...filesBlock(t, [...new Set(turn.files)]));
    if (last && t.waiting) saker.append(waitingCard(t));
    if (last && t.status === "failed") saker.append(failedCard(t, turn));
    if (last && t.status === "cancelled" && !text) saker.append(el("p", "quiet", "You stopped this."));
    const sources = sourcesBlock(sourcesOf(turn));
    if (sources && text) saker.append(sources);
    if (turn.answer && !live && !(last && t.waiting)) saker.append(answerActions(t, turn, last));
    nodes.push(saker);
  });
  box.replaceChildren(...nodes);
}

async function refresh(force = false) {
  clearTimeout(timer);
  const { current, token } = await stored();
  if (!token) return;
  if (!current) { chat = null; shown = ""; draw(null); sendButton(); return; }
  const reply = await send({ type: "status", id: current });
  if (!reply?.ok) {
    if (/not found/i.test(reply?.error || "")) { await chrome.storage.local.set({ current: null }); return refresh(true); }
    timer = setTimeout(() => void refresh(), 4000);
    return;
  }
  chat = reply.task;
  const key = JSON.stringify(chat);
  if (force || key !== shown) {
    const atBottom = $("linked").scrollHeight - $("linked").scrollTop - $("linked").clientHeight < 120;
    shown = key; draw(chat);
    if (atBottom || force) scrollDown(true);
  }
  sendButton();
  if (!DONE.has(chat.status)) timer = setTimeout(() => void refresh(), chat.waiting ? 3000 : 1200);
}

// ---------------------------------------------------------------- recent chats

async function openHistory() {
  show("history");
  $("noHistory").hidden = true;
  $("historyList").replaceChildren(...[1, 2, 3].map(() => el("div", "skeleton")));
  const { panelTasks = [], current } = await stored();
  const results = await Promise.all(panelTasks.slice(0, HISTORY).map((id) => send({ type: "status", id })));
  const tasks = results.filter((r) => r?.ok).map((r) => r.task);
  $("noHistory").hidden = tasks.length > 0;
  $("historyList").replaceChildren(...tasks.map((t) => {
    const b = el("button", "history-item"); b.type = "button";
    if (t.id === current) b.setAttribute("aria-current", "true");
    const state = t.waiting ? "Needs you" : t.status === "failed" ? "Didn't finish" : t.status === "cancelled" ? "Stopped" : DONE.has(t.status) ? "" : "Working";
    const line = el("span", "quiet");
    if (state) { const tag = el("span", "state", state); tag.dataset.state = t.status; line.append(tag); }
    const text = (t.turns?.[t.turns.length - 1]?.answer || t.answer || "").replace(/[#*`>|_]|-{2,}/g, "").replace(/\s+/g, " ").trim().slice(0, 90);
    if (text) line.append(state ? ` · ${text}` : text);
    b.append(el("strong", null, t.title), line);
    b.addEventListener("click", async () => { await chrome.storage.local.set({ current: t.id }); openSteps.clear(); show("chat"); await refresh(true); });
    return b;
  }));
}

// ---------------------------------------------------------------- "/" shortcuts in the message box

function hideSlash() { $("slash").hidden = true; }
function markSlash() { [...$("slash").querySelectorAll("button")].forEach((b, i) => b.setAttribute("aria-selected", String(i === slashIndex))); }

async function updateSlash() {
  const value = $("goal").value;
  if (!value.startsWith("/")) return hideSlash();
  const q = value.slice(1).toLowerCase().trim();
  const { shortcuts = [] } = await stored();
  const found = shortcuts.filter((s) => !q || s.name.toLowerCase().includes(q)).slice(0, 8);
  const box = $("slash");
  if (!found.length) {
    const empty = el("p", "quiet", shortcuts.length ? "No shortcut by that name." : "No shortcuts yet. Save one from a finished chat, or record a workflow.");
    box.replaceChildren(empty); box.hidden = false; return;
  }
  slashIndex = 0;
  box.replaceChildren(...found.map((s) => {
    const b = el("button"); b.type = "button"; b.setAttribute("role", "option");
    b.append(`/${s.name}`);
    b.append(el("span", null, s.prompt.split("\n")[0]));
    b.addEventListener("click", () => {
      $("goal").value = s.prompt; if (s.mode) void choose("mode", s.mode);
      hideSlash(); grow(); sendButton(); $("goal").focus();
    });
    return b;
  }));
  markSlash();
  box.hidden = false;
}

// ---------------------------------------------------------------- shortcuts view and editor

function describe(s) {
  if (!s.schedule) return "Runs when you choose";
  const at = s.schedule.time || "09:00";
  if (s.schedule.freq === "daily") return `Every day at ${at}`;
  if (s.schedule.freq === "weekdays") return `Weekdays at ${at}`;
  return `Every ${DAYS[Number(s.schedule.day ?? 1)]} at ${at}`;
}

async function openShortcuts() {
  show("shortcuts");
  const { shortcuts = [] } = await stored();
  $("noShortcuts").hidden = shortcuts.length > 0;
  $("shortcutsHelp").hidden = !shortcuts.length;
  $("shortcutList").replaceChildren(...shortcuts.map((s) => {
    const node = $("scTpl").content.firstElementChild.cloneNode(true);
    node.querySelector(".sc-name").textContent = s.name;
    node.querySelector(".sc-when").textContent = describe(s);
    node.querySelector(".sc-run").addEventListener("click", async (e) => {
      e.target.disabled = true;
      const reply = await send({ type: "run-shortcut", goal: s.prompt, mode: s.mode || "act", model: s.model || null });
      e.target.disabled = false;
      if (!reply?.ok) { show("chat"); fail(reply); return; }
      { if (reply.task?.id) await chrome.storage.local.set({ current: reply.task.id }); show("chat"); await refresh(true); }
    });
    node.querySelector(".sc-edit").addEventListener("click", () => editShortcut(s));
    return node;
  }));
}

$("backBtn").addEventListener("click", () => show("chat"));
$("newShortcut").addEventListener("click", () => editShortcut({ id: null, name: "", prompt: $("goal").value.trim(), mode: choice.mode, schedule: null }));

let editing = null;
function editShortcut(s) {
  editing = s;
  $("scTitle").textContent = s.id ? "Edit shortcut" : "New shortcut";
  $("scName").value = s.name || "";
  $("scPrompt").value = s.prompt || "";
  $("scMode").value = s.mode || "act";
  $("scFreq").value = s.schedule?.freq || "";
  $("scDay").value = String(s.schedule?.day ?? 1);
  $("scTime").value = s.schedule?.time || "09:00";
  $("scDelete").hidden = !s.id;
  showWhen();
  $("scDialog").showModal();
}
function showWhen() {
  const freq = $("scFreq").value;
  $("scWhen").hidden = !freq;
  $("scDayWrap").hidden = freq !== "weekly";
}
$("scFreq").addEventListener("change", showWhen);
$("scCancel").addEventListener("click", () => $("scDialog").close());
$("scDelete").addEventListener("click", async () => {
  const { shortcuts = [] } = await stored();
  await chrome.storage.local.set({ shortcuts: shortcuts.filter((x) => x.id !== editing.id) });
  await send({ type: "schedules-changed" });
  $("scDialog").close();
  await openShortcuts();
});
$("scForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = $("scName").value.trim().replace(/^\//, "");
  const prompt = $("scPrompt").value.trim();
  if (!name || !prompt) return;
  const freq = $("scFreq").value;
  const item = {
    id: editing?.id || uid(), name, prompt, mode: $("scMode").value,
    schedule: freq ? { freq, time: $("scTime").value || "09:00", ...(freq === "weekly" ? { day: Number($("scDay").value) } : {}) } : null,
  };
  const { shortcuts = [] } = await stored();
  const next = editing?.id ? shortcuts.map((x) => (x.id === item.id ? item : x)) : [item, ...shortcuts];
  await chrome.storage.local.set({ shortcuts: next.slice(0, 100) });
  // A changed schedule needs a fresh alarm.
  if (editing?.id) await chrome.alarms.clear(`sc:${item.id}`);
  await send({ type: "schedules-changed" });
  $("scDialog").close();
  if (!$("shortcutsView").hidden) await openShortcuts();
});

// ---------------------------------------------------------------- record a workflow

async function showRecording() {
  const reply = await send({ type: "rec-state" });
  const rec = reply?.recording;
  $("recBanner").hidden = !rec;
  if (rec) $("recText").textContent = `Recording: ${rec.steps.length} step${rec.steps.length === 1 ? "" : "s"}. Do the steps in this tab.`;
}
chrome.storage.session.onChanged?.addListener((changes) => { if (changes.recording) void showRecording(); });

async function record() {
  const tab = await currentTab();
  if (!tab) { $("sendError").textContent = "Open the web page where the workflow starts, then start recording."; $("sendError").hidden = false; return; }
  $("sendError").hidden = true;
  await send({ type: "rec-start", tab: { id: tab.id, url: tab.url } });
  await showRecording();
}

$("recStop").addEventListener("click", async () => {
  const reply = await send({ type: "rec-stop" });
  await showRecording();
  const steps = reply?.steps || [];
  if (steps.length < 2) { $("sendError").textContent = "Nothing was recorded. Start recording, then do the steps in the page."; $("sendError").hidden = false; return; }
  const prompt = `Repeat this workflow I recorded, step by step, in my Chrome. If a page looks different, find the matching button or field. Ask me before anything that sends, posts, buys or deletes.\n\n${steps.map((s, i) => `${i + 1}. ${s}`).join("\n")}`;
  let host = "";
  try { host = new URL(steps[0].replace(/^Go to /, "")).hostname.replace(/^www\./, ""); } catch { /* not a URL */ }
  editShortcut({ id: null, name: host ? `Workflow on ${host}` : "Recorded workflow", prompt, mode: "act", schedule: null });
});

chrome.storage.onChanged.addListener((changes) => {
  if (changes.token || changes.paused) void render();
  else if (changes.current && changes.current.newValue !== chat?.id) { openSteps.clear(); void refresh(true); }
});
void render();
