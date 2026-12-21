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
  chevron: '<path d="m9 18 6-6-6-6"/>', hand: '<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/>',
  retry: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
};

// ---------------------------------------------------------------- linking and views

async function render() {
  const s = await stored();
  const linked = !!s.token;
  $("unlinked").hidden = linked;
  for (const id of ["menuBtn", "shortcutsBtn", "historyBtn", "newChat"]) $(id).hidden = !linked;
  $("server").value = s.server || "";
  $("state").textContent = !linked ? "Not linked yet" : s.paused ? "Paused" : "Ready in this Chrome";
  $("pause").textContent = s.paused ? "Resume" : "Pause Saker in this Chrome";
  $("notifyToggle").textContent = s.notify === false ? "Turn on notifications" : "Turn off notifications";
  $("openSaker").href = (s.server || "https://work.saker.llc").replace(/\/$/, "") + "/";
  show(linked ? "chat" : "none");
  if (linked) {
    applyPrefs(s.prefs || {});
    await Promise.all([showTab(), loadModels(s.prefs || {}), showRecording(), takeDraft()]);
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
$("signIn").addEventListener("click", async () => {
  $("pairError").hidden = true;
  const reply = await send({ type: "sign-in", server: $("server").value.trim() || undefined });
  if (!reply?.ok) { $("pairError").textContent = reply?.error || "Couldn't open Saker."; $("pairError").hidden = false; return; }
  $("signIn").disabled = true;
  $("signIn").textContent = "Waiting for Saker…";
  $("signInWait").hidden = false;
});
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.token) {
    $("signIn").disabled = false;
    $("signIn").textContent = "Sign in to Saker";
    $("signInWait").hidden = true;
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

function closeMenu() { $("menu").hidden = true; $("menuBtn").setAttribute("aria-expanded", "false"); }
$("menuBtn").addEventListener("click", () => {
  const open = $("menu").hidden;
  $("menu").hidden = !open; $("menuBtn").setAttribute("aria-expanded", String(open));
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeMenu(); hideSlash(); } });
document.addEventListener("click", (e) => { if (!$("menu").contains(e.target) && e.target !== $("menuBtn") && !$("menuBtn").contains(e.target)) closeMenu(); });
$("pause").addEventListener("click", async () => {
  const { paused } = await stored();
  await chrome.storage.local.set({ paused: !paused });
  closeMenu(); await render();
});
$("notifyToggle").addEventListener("click", async () => {
  const { notify } = await stored();
  await chrome.storage.local.set({ notify: notify === false });
  closeMenu(); await render();
});
$("unlink").addEventListener("click", async () => {
  await chrome.storage.local.remove(["token", "tabs", "group", "panelTasks", "watched", "current"]);
  closeMenu(); await render();
});
$("menuShortcuts").addEventListener("click", () => { closeMenu(); void openShortcuts(); });
$("shortcutsBtn").addEventListener("click", () => { if ($("shortcutsView").hidden) void openShortcuts(); else show("chat"); });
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
  $("mode").value = prefs.mode || "act";
  $("scope").value = prefs.scope || "tab";
}

async function savePrefs() {
  const { prefs = {} } = await stored();
  await chrome.storage.local.set({ prefs: { ...prefs, mode: $("mode").value, scope: $("scope").value, model: $("model").value } });
}
for (const id of ["mode", "scope", "model"]) $(id).addEventListener("change", () => { void savePrefs(); if (id === "scope") void showTab(); });

async function loadModels(prefs) {
  const reply = await send({ type: "models" });
  const select = $("model");
  if (!reply?.ok) return;
  const models = (reply.models.models || []).filter((m) => m.available);
  select.replaceChildren(...models.map((m) => {
    const o = document.createElement("option");
    o.value = m.id; o.textContent = m.id === "auto" ? "Auto" : m.label;
    o.title = m.description || "";
    return o;
  }));
  if (!select.options.length) { const o = document.createElement("option"); o.value = "auto"; o.textContent = "Auto"; select.append(o); }
  select.value = [...select.options].some((o) => o.value === prefs.model) ? prefs.model : "auto";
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
  const scope = $("scope").value;
  const icon = $("tabFavicon");
  icon.replaceChildren();
  if (scope === "none") { $("tabTitle").textContent = "Saker uses its own tabs"; void suggest(null); return; }
  if (scope === "window") { const n = (await windowTabs()).length; $("tabTitle").textContent = n ? `${n} tab${n === 1 ? "" : "s"}` : "no web pages open"; void suggest(null); return; }
  const tab = await currentTab();
  $("tabTitle").textContent = tab ? (tab.title || new URL(tab.url).hostname) : "not available on this page";
  if (tab?.favIconUrl && /^https?:|^data:image\//.test(tab.favIconUrl)) { const img = el("img"); img.src = tab.favIconUrl; img.alt = ""; icon.append(img); }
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
    const b = el("button", "chip", text); b.type = "button";
    b.addEventListener("click", () => { $("goal").value = text; grow(); $("goal").focus(); });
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
  $("goal").value = draft; grow(); $("goal").focus();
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
$("goal").addEventListener("input", () => { grow(); void updateSlash(); });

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
  $("send").setAttribute("aria-label", busy ? "Stop" : "Send");
  $("send").title = busy ? "Stop Saker" : "Send";
  $("goal").placeholder = !chat ? "Tell Saker what to do…  (/ for shortcuts)"
    : chat.waiting?.kind === "question" ? "Answer Saker…" : busy ? "Saker is working…" : "Reply to Saker…";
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
  const scope = $("scope").value;
  let reply;
  if (chat && !working(chat)) {
    const { tab } = await sharedTabs(scope === "none" ? "none" : "tab");
    reply = await send({ type: "reply", id: chat.id, text, tab, model: $("model").value });
  } else {
    const { tab, tabs } = await sharedTabs(scope);
    reply = await send({ type: "start", goal: text, tab, tabs, mode: $("mode").value, model: $("model").value });
    if (reply?.ok) await chrome.storage.local.set({ current: reply.task.id });
  }
  $("send").disabled = false;
  if (!reply?.ok) { $("sendError").textContent = reply?.error || "Saker couldn't do that."; $("sendError").hidden = false; return; }
  $("goal").value = ""; grow(); hideSlash();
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
  else span.append(svg(status === "declined" || status === "failed" ? ICON.x : ICON.check, 11));
  return span;
}

function stepsBlock(turn, index, live) {
  if (!turn.steps.length && !live) return null;
  const box = el("details", "steps");
  const key = `${chat.id}:${index}`;
  box.open = live || openSteps.has(key);
  box.addEventListener("toggle", () => { if (box.open) openSteps.add(key); else openSteps.delete(key); });
  const summary = el("summary");
  summary.append(svg(ICON.chevron, 13));
  const last = turn.steps[turn.steps.length - 1];
  if (live) { summary.append(el("span", "shimmer", last ? last.label : "Getting started…")); }
  else summary.append(el("span", null, `${turn.steps.length} step${turn.steps.length === 1 ? "" : "s"}`));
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
  list.forEach((s, i) => {
    const a = el("a", "source"); a.href = s.url; a.target = "_blank"; a.rel = "noopener";
    let host = ""; try { host = new URL(s.url).hostname.replace(/^www\./, ""); } catch { /* bad url */ }
    a.append(el("span", "n", String(i + 1)), el("span", "src-title", s.title || host), el("span", "src-host", host));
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

function waitingCard(t) {
  const card = el("div", "waiting");
  card.dataset.kind = t.waiting.kind;
  const head = el("div", "waiting-head");
  head.append(svg(ICON.hand, 15), el("strong", null, t.waiting.kind === "approval" ? "Saker needs your OK" : t.waiting.kind === "question" ? "Saker has a question" : "Saker needs something from you"));
  card.append(head, el("p", null, t.waiting.text || "Open the chat in Saker to answer."));
  if (t.waiting.kind === "approval") {
    const row = el("div", "waiting-actions");
    const allow = el("button", null, "Allow"); allow.type = "button";
    const deny = el("button", "ghost", "Decline"); deny.type = "button";
    const decide = async (approve) => {
      allow.disabled = deny.disabled = true;
      const r = await send({ type: "decide", id: t.id, approve });
      if (!r?.ok) { $("sendError").textContent = r?.error || "That didn't work."; $("sendError").hidden = false; }
      await refresh(true);
    };
    allow.addEventListener("click", () => void decide(true));
    deny.addEventListener("click", () => void decide(false));
    row.append(allow, deny);
    card.append(row);
  } else if (t.waiting.kind === "question") {
    card.append(el("p", "quiet", "Answer in the box below."));
  } else {
    const a = el("a", "link", "Open in Saker"); a.href = t.url; a.target = "_blank"; a.rel = "noopener";
    card.append(a);
  }
  return card;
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
    } else if (live && !turn.steps.length) {
      saker.append(el("div", "thinking", "Thinking"));
    }
    if (last && t.waiting) saker.append(waitingCard(t));
    if (last && t.status === "failed") saker.append(el("p", "error", t.error ? `That didn't work: ${t.error}` : "That didn't work. Try again, or open the chat in Saker for details."));
    if (last && t.status === "cancelled" && !text) saker.append(el("p", "quiet", "Stopped."));
    const sources = sourcesBlock(sourcesOf(turn));
    if (sources && text) saker.append(sources);
    if (turn.answer && !live) saker.append(answerActions(t, turn, last));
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

const ago = (ms) => {
  const m = Math.round(ms / 60000);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
};

async function openHistory() {
  show("history");
  const { panelTasks = [], current } = await stored();
  const results = await Promise.all(panelTasks.slice(0, HISTORY).map((id) => send({ type: "status", id })));
  const tasks = results.filter((r) => r?.ok).map((r) => r.task);
  $("noHistory").hidden = tasks.length > 0;
  $("historyList").replaceChildren(...tasks.map((t) => {
    const b = el("button", "history-item"); b.type = "button";
    if (t.id === current) b.setAttribute("aria-current", "true");
    const dot = el("span", "dot"); dot.dataset.state = t.waiting ? "waiting" : DONE.has(t.status) ? t.status : "running";
    const main = el("span", "history-main");
    main.append(el("strong", null, t.title), el("span", "quiet", (t.turns?.[t.turns.length - 1]?.answer || t.answer || "").replace(/[#*`>|_-]/g, "").slice(0, 90) || (DONE.has(t.status) ? t.status : "working…")));
    b.append(dot, main);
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
    const empty = el("p", "quiet pad-x", shortcuts.length ? "No shortcut by that name." : "No shortcuts yet. Save one from a finished chat.");
    box.replaceChildren(empty); box.hidden = false; return;
  }
  slashIndex = 0;
  box.replaceChildren(...found.map((s) => {
    const b = el("button"); b.type = "button"; b.setAttribute("role", "option");
    b.append(`/${s.name}`);
    b.append(el("span", null, s.prompt.split("\n")[0]));
    b.addEventListener("click", () => {
      $("goal").value = s.prompt; if (s.mode) $("mode").value = s.mode;
      hideSlash(); grow(); $("goal").focus();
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
  $("shortcutList").replaceChildren(...shortcuts.map((s) => {
    const node = $("scTpl").content.firstElementChild.cloneNode(true);
    node.querySelector(".sc-name").textContent = s.name;
    node.querySelector(".sc-when").textContent = describe(s);
    node.querySelector(".sc-run").addEventListener("click", async (e) => {
      e.target.disabled = true;
      const reply = await send({ type: "run-shortcut", goal: s.prompt, mode: s.mode || "act", model: s.model || null });
      e.target.disabled = false;
      if (reply?.ok) { if (reply.task?.id) await chrome.storage.local.set({ current: reply.task.id }); show("chat"); await refresh(true); }
    });
    node.querySelector(".sc-edit").addEventListener("click", () => editShortcut(s));
    return node;
  }));
}

$("backBtn").addEventListener("click", () => show("chat"));
$("newShortcut").addEventListener("click", () => editShortcut({ id: null, name: "", prompt: $("goal").value.trim(), mode: $("mode").value, schedule: null }));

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
  $("recBtn").hidden = !!rec;
  if (rec) $("recText").textContent = `Recording: ${rec.steps.length} step${rec.steps.length === 1 ? "" : "s"}. Do the steps in this tab.`;
}
chrome.storage.session.onChanged?.addListener((changes) => { if (changes.recording) void showRecording(); });

$("recBtn").addEventListener("click", async () => {
  const tab = await currentTab();
  if (!tab) { $("sendError").textContent = "Open the web page where the workflow starts, then press record."; $("sendError").hidden = false; return; }
  $("sendError").hidden = true;
  await send({ type: "rec-start", tab: { id: tab.id, url: tab.url } });
  await showRecording();
});

$("recStop").addEventListener("click", async () => {
  const reply = await send({ type: "rec-stop" });
  await showRecording();
  const steps = reply?.steps || [];
  if (steps.length < 2) { $("sendError").textContent = "Nothing was recorded. Press record and do the steps in the page."; $("sendError").hidden = false; return; }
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
