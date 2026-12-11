// Saker's side panel: start tasks on the page you're on, watch them work, stop them, see the answer.
const $ = (id) => document.getElementById(id);
const DONE = new Set(["completed", "failed", "cancelled"]);
const MAX_TASKS = 8;
let timer = null;

async function stored() {
  return chrome.storage.local.get(["token", "paused", "server", "panelTasks"]);
}

function send(message) {
  return chrome.runtime.sendMessage(message);
}

// ---------------------------------------------------------------- linking

async function render() {
  const s = await stored();
  const linked = !!s.token;
  $("unlinked").hidden = linked;
  $("linked").hidden = !linked;
  $("composer").hidden = !linked;
  $("menuBtn").hidden = !linked;
  $("server").value = s.server || "";
  $("state").textContent = !linked ? "Not linked yet" : s.paused ? "Paused" : "Ready in this Chrome";
  $("pause").textContent = s.paused ? "Resume" : "Pause Saker in this Chrome";
  $("openSaker").href = (s.server || "https://work.saker.llc").replace(/\/$/, "") + "/";
  if (linked) { await showTab(); await refresh(); }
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
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });
document.addEventListener("click", (e) => { if (!$("menu").contains(e.target) && e.target !== $("menuBtn") && !$("menuBtn").contains(e.target)) closeMenu(); });
$("pause").addEventListener("click", async () => {
  const { paused } = await stored();
  await chrome.storage.local.set({ paused: !paused });
  closeMenu(); await render();
});
$("unlink").addEventListener("click", async () => {
  await chrome.storage.local.remove(["token", "tabs", "group", "panelTasks"]);
  closeMenu(); await render();
});

// ---------------------------------------------------------------- the tab you're on

async function currentTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab && /^https?:/.test(tab.url || "") ? tab : null;
}

async function showTab() {
  const tab = await currentTab();
  $("share").disabled = !tab;
  $("share").checked = !!tab && $("share").checked;
  $("tabTitle").textContent = tab ? (tab.title || new URL(tab.url).hostname) : "not available on this page";
}
chrome.tabs.onActivated.addListener(() => void showTab());
chrome.tabs.onUpdated.addListener((_id, info) => { if (info.title || info.url) void showTab(); });

// ---------------------------------------------------------------- tasks

$("goal").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("composer").requestSubmit(); }
});
$("goal").addEventListener("input", () => { const t = $("goal"); t.style.height = "auto"; t.style.height = `${Math.min(160, t.scrollHeight)}px`; });

$("composer").addEventListener("submit", async (e) => {
  e.preventDefault();
  const goal = $("goal").value.trim();
  if (!goal) return;
  $("sendError").hidden = true; $("send").disabled = true;
  const tab = $("share").checked ? await currentTab() : null;
  const reply = await send({ type: "start", goal, tab: tab ? { id: tab.id, url: tab.url, title: tab.title || "" } : null });
  $("send").disabled = false;
  if (!reply?.ok) { $("sendError").textContent = reply?.error || "Saker couldn't start that."; $("sendError").hidden = false; return; }
  $("goal").value = ""; $("goal").style.height = "auto";
  const { panelTasks = [] } = await stored();
  await chrome.storage.local.set({ panelTasks: [reply.task.id, ...panelTasks.filter((id) => id !== reply.task.id)].slice(0, MAX_TASKS) });
  await refresh();
});

function stateOf(t) {
  if (t.waiting) return "waiting";
  if (t.status === "completed") return "completed";
  if (t.status === "failed") return "failed";
  if (t.status === "cancelled") return "cancelled";
  return "running";
}

function card(t) {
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
  return node;
}

async function refresh() {
  clearTimeout(timer);
  const { panelTasks = [], token } = await stored();
  if (!token) return;
  const results = await Promise.all(panelTasks.map((id) => send({ type: "status", id })));
  const tasks = results.filter((r) => r?.ok).map((r) => r.task);
  const box = $("tasks");
  box.replaceChildren(...tasks.map(card));
  $("empty").hidden = tasks.length > 0;
  if (tasks.some((t) => !DONE.has(t.status))) timer = setTimeout(() => void refresh(), 2000);
}

chrome.storage.onChanged.addListener((changes) => { if (changes.token || changes.paused) void render(); });
void render();
