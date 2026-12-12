// Saker's side panel: start tasks on the page you're on (or every tab in the window), watch them work, stop them,
// save prompts as shortcuts, record a workflow, and run shortcuts on a schedule.
const $ = (id) => document.getElementById(id);
const DONE = new Set(["completed", "failed", "cancelled"]);
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
let timer = null;
let slashIndex = 0;

async function stored() {
  return chrome.storage.local.get(["token", "paused", "server", "panelTasks", "shortcuts", "prefs", "goals", "notify"]);
}

function send(message) {
  return chrome.runtime.sendMessage(message);
}

const uid = () => Math.random().toString(36).slice(2, 10);

// ---------------------------------------------------------------- linking

async function render() {
  const s = await stored();
  const linked = !!s.token;
  $("unlinked").hidden = linked;
  $("linked").hidden = !linked;
  $("composer").hidden = !linked;
  $("menuBtn").hidden = !linked;
  $("shortcutsBtn").hidden = !linked;
  $("shortcutsView").hidden = true;
  $("server").value = s.server || "";
  $("state").textContent = !linked ? "Not linked yet" : s.paused ? "Paused" : "Ready in this Chrome";
  $("pause").textContent = s.paused ? "Resume" : "Pause Saker in this Chrome";
  $("notifyToggle").textContent = s.notify === false ? "Turn on notifications" : "Turn off notifications";
  $("openSaker").href = (s.server || "https://work.saker.llc").replace(/\/$/, "") + "/";
  if (linked) {
    applyPrefs(s.prefs || {});
    await Promise.all([showTab(), loadModels(s.prefs || {}), showRecording(), takeDraft()]);
    await refresh();
  }
}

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
  await chrome.storage.local.remove(["token", "tabs", "group", "panelTasks", "watched"]);
  closeMenu(); await render();
});
$("menuShortcuts").addEventListener("click", () => { closeMenu(); void openShortcuts(); });
$("shortcutsBtn").addEventListener("click", () => {
  if ($("shortcutsView").hidden) void openShortcuts(); else closeShortcuts();
});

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
  if (scope === "none") { $("tabTitle").textContent = "Saker uses its own tabs"; return; }
  if (scope === "window") { const n = (await windowTabs()).length; $("tabTitle").textContent = n ? `${n} tab${n === 1 ? "" : "s"}` : "no web pages open"; return; }
  const tab = await currentTab();
  $("tabTitle").textContent = tab ? (tab.title || new URL(tab.url).hostname) : "not available on this page";
}
chrome.tabs.onActivated.addListener(() => void showTab());
chrome.tabs.onUpdated.addListener((_id, info) => { if (info.title || info.url) void showTab(); });

// A right-click "Ask Saker" left a draft for the message box.
async function takeDraft() {
  const { draft } = await chrome.storage.session.get("draft");
  if (!draft) return;
  await chrome.storage.session.remove("draft");
  $("goal").value = draft; grow(); $("goal").focus();
}
chrome.storage.session.onChanged?.addListener((changes) => { if (changes.draft?.newValue) void takeDraft(); });

// ---------------------------------------------------------------- tasks

function grow() { const t = $("goal"); t.style.height = "auto"; t.style.height = `${Math.min(160, t.scrollHeight)}px`; }

$("goal").addEventListener("keydown", (e) => {
  if (!$("slash").hidden) {
    const items = [...$("slash").querySelectorAll("button")];
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); slashIndex = (slashIndex + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length; markSlash(); return; }
    if ((e.key === "Enter" || e.key === "Tab") && items[slashIndex]) { e.preventDefault(); items[slashIndex].click(); return; }
  }
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("composer").requestSubmit(); }
});
$("goal").addEventListener("input", () => { grow(); void updateSlash(); });

async function startWith({ goal, mode, model, scope }) {
  let tab = null; let tabs = [];
  if (scope === "tab") { const t = await currentTab(); if (t) tab = { id: t.id, url: t.url, title: t.title || "" }; }
  if (scope === "window") {
    const active = await currentTab();
    const all = await windowTabs();
    const ordered = active ? [active, ...all.filter((t) => t.id !== active.id)] : all;
    tabs = ordered.map((t) => ({ id: t.id, url: t.url, title: t.title || "" }));
    tab = tabs[0] || null;
  }
  return send({ type: "start", goal, tab, tabs, mode, model });
}

$("composer").addEventListener("submit", async (e) => {
  e.preventDefault();
  const goal = $("goal").value.trim();
  if (!goal) return;
  $("sendError").hidden = true; $("send").disabled = true;
  const reply = await startWith({ goal, mode: $("mode").value, model: $("model").value, scope: $("scope").value });
  $("send").disabled = false;
  if (!reply?.ok) { $("sendError").textContent = reply?.error || "Saker couldn't start that."; $("sendError").hidden = false; return; }
  $("goal").value = ""; grow();
  await refresh();
});

function stateOf(t) {
  if (t.waiting) return "waiting";
  if (t.status === "completed") return "completed";
  if (t.status === "failed") return "failed";
  if (t.status === "cancelled") return "cancelled";
  return "running";
}

function card(t, goals) {
  const node = $("taskTpl").content.firstElementChild.cloneNode(true);
  const state = stateOf(t);
  node.dataset.state = state;
  node.querySelector(".title").textContent = t.title;
  const list = node.querySelector(".activity");
  const lines = state === "running" && !t.activity.length ? ["Getting started…"] : t.activity;
  for (const line of lines) { const li = document.createElement("li"); li.textContent = line; list.append(li); }
  if (t.waiting) {
    const w = node.querySelector(".waiting");
    w.hidden = false;
    w.textContent = (t.waiting.kind === "question" ? "Saker has a question: " : "Saker needs your OK: ") + (t.waiting.text || "open the task to answer.");
  }
  const answer = t.answer || (state === "running" ? t.draft : "");
  node.querySelector(".answer").textContent = answer || (state === "cancelled" ? "Stopped." : "");
  node.querySelector(".open").href = t.url;
  const stop = node.querySelector(".stop");
  stop.hidden = DONE.has(t.status);
  stop.addEventListener("click", async () => { stop.disabled = true; await send({ type: "stop", id: t.id }); await refresh(); });
  const save = node.querySelector(".save");
  save.hidden = state !== "completed";
  save.addEventListener("click", () => editShortcut({ id: null, name: t.title.slice(0, 60), prompt: goals[t.id] || t.title, mode: "act", schedule: null }));
  return node;
}

async function refresh() {
  clearTimeout(timer);
  const { panelTasks = [], token, goals = {} } = await stored();
  if (!token) return;
  const results = await Promise.all(panelTasks.map((id) => send({ type: "status", id })));
  const tasks = results.filter((r) => r?.ok).map((r) => r.task);
  $("tasks").replaceChildren(...tasks.map((t) => card(t, goals)));
  $("empty").hidden = tasks.length > 0;
  if (tasks.some((t) => !DONE.has(t.status))) timer = setTimeout(() => void refresh(), 2000);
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
    const empty = document.createElement("p"); empty.className = "quiet pad-x";
    empty.textContent = shortcuts.length ? "No shortcut by that name." : "No shortcuts yet. Save one from a finished task.";
    box.replaceChildren(empty); box.hidden = false; return;
  }
  slashIndex = 0;
  box.replaceChildren(...found.map((s) => {
    const b = document.createElement("button");
    b.type = "button"; b.setAttribute("role", "option");
    b.append(`/${s.name}`);
    const span = document.createElement("span"); span.textContent = s.prompt.split("\n")[0]; b.append(span);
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
  $("linked").hidden = true; $("composer").hidden = true; $("shortcutsView").hidden = false;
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
      if (reply?.ok) { closeShortcuts(); await refresh(); }
    });
    node.querySelector(".sc-edit").addEventListener("click", () => editShortcut(s));
    return node;
  }));
}

function closeShortcuts() {
  $("shortcutsView").hidden = true; $("linked").hidden = false; $("composer").hidden = false;
}
$("backBtn").addEventListener("click", closeShortcuts);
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

chrome.storage.onChanged.addListener((changes) => { if (changes.token || changes.paused) void render(); });
void render();
