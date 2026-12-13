// Saker for Chrome: runs the steps a Saker task asks for, in tabs Saker opened (the "Saker" tab group).
// It holds no secrets but its own device token, and it only ever touches tabs it opened itself.
import { snapshot, clickRef, typeRef, consoleHook, consoleRead, recorder } from "./page.js";
import { nextRun } from "./schedule.js";

const DEFAULT_SERVER = "https://work.saker.llc";
let running = false;

async function settings() {
  const s = await chrome.storage.local.get(["server", "token", "paused", "tabs", "group"]);
  return { server: s.server || DEFAULT_SERVER, token: s.token || "", paused: !!s.paused, tabs: s.tabs || [], group: s.group ?? null };
}

async function api(path, init = {}) {
  const { server, token } = await settings();
  const response = await fetch(`${server.replace(/\/$/, "")}/api/v1/chrome${path}`, {
    ...init, headers: { "Content-Type": "application/json", "X-Saker-Chrome": token, ...(init.headers || {}) },
  });
  if (response.status === 401) { await chrome.storage.local.remove("token"); throw new Error("unlinked"); }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === "string" ? data.detail : `Saker answered ${response.status}.`);
  }
  return response.json();
}

// ---------------------------------------------------------------- tabs Saker owns

async function ownTabs() {
  const { tabs } = await settings();
  const alive = [];
  for (const id of tabs) { try { alive.push(await chrome.tabs.get(id)); } catch { /* closed */ } }
  if (alive.length !== tabs.length) await chrome.storage.local.set({ tabs: alive.map(t => t.id) });
  return alive;
}

async function ownTab(id) {
  const tabs = await ownTabs();
  const tab = id == null ? tabs[tabs.length - 1] : tabs.find(t => t.id === id);
  if (!tab) throw new Error(id == null ? "No Saker tab is open. Use open first." : `Tab ${id} isn't one of Saker's tabs. Use tabs to see them.`);
  return tab;
}

async function waitForLoad(tabId, ms = 15000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const tab = await chrome.tabs.get(tabId);
    if (tab.status === "complete") return tab;
    await new Promise(r => setTimeout(r, 250));
  }
  return chrome.tabs.get(tabId);
}

async function run(tabId, func, args = []) {
  const [result] = await chrome.scripting.executeScript({ target: { tabId }, func, args, world: "ISOLATED" });
  if (result?.result?.error) throw new Error(result.result.error);
  return result?.result;
}

const summary = tab => ({ tab: tab.id, title: tab.title || "", url: tab.url || "" });

/** Start keeping the page's errors and failed requests, so the console step has something to show. */
async function hookConsole(tabId) {
  try { await chrome.scripting.executeScript({ target: { tabId }, func: consoleHook, world: "MAIN" }); } catch { /* e.g. the Web Store */ }
}

const actions = {
  async tabs() {
    return { tabs: (await ownTabs()).map(t => ({ id: t.id, title: t.title || "", url: t.url || "" })) };
  },
  async open({ url }) {
    const tab = await chrome.tabs.create({ url, active: false });
    const { tabs, group } = await settings();
    await chrome.storage.local.set({ tabs: [...tabs, tab.id] });
    try {
      let groupId = group;
      try { if (groupId != null) await chrome.tabGroups.get(groupId); } catch { groupId = null; }
      groupId = await chrome.tabs.group({ tabIds: [tab.id], ...(groupId != null ? { groupId } : {}) });
      await chrome.tabGroups.update(groupId, { title: "Saker", color: "green" });
      await chrome.storage.local.set({ group: groupId });
    } catch { /* tab groups unavailable */ }
    const loaded = await waitForLoad(tab.id);
    await hookConsole(tab.id);
    return { ...summary(loaded), text: (await run(tab.id, snapshot)).text };
  },
  async read({ tab }) {
    const t = await ownTab(tab);
    return { ...summary(t), text: (await run(t.id, snapshot)).text };
  },
  async click({ tab, ref }) {
    const t = await ownTab(tab);
    await run(t.id, clickRef, [ref]);
    await new Promise(r => setTimeout(r, 600));
    const loaded = await waitForLoad(t.id);
    return { ...summary(loaded), text: (await run(t.id, snapshot)).text };
  },
  async type({ tab, ref, text, submit }) {
    const t = await ownTab(tab);
    await run(t.id, typeRef, [ref, text, !!submit]);
    await new Promise(r => setTimeout(r, submit ? 800 : 150));
    const loaded = await waitForLoad(t.id);
    return { ...summary(loaded), text: (await run(t.id, snapshot)).text };
  },
  async scroll({ tab, direction }) {
    const t = await ownTab(tab);
    await run(t.id, d => { window.scrollBy({ top: (d === "up" ? -0.85 : 0.85) * window.innerHeight }); return {}; }, [direction]);
    return { ...summary(t), text: (await run(t.id, snapshot)).text };
  },
  async screenshot({ tab }) {
    const t = await ownTab(tab);
    // A tab must be visible to be captured: bring Saker's tab forward for a moment.
    await chrome.tabs.update(t.id, { active: true });
    await chrome.windows.update(t.windowId, { focused: true });
    await new Promise(r => setTimeout(r, 300));
    const image = await chrome.tabs.captureVisibleTab(t.windowId, { format: "jpeg", quality: 70 });
    return { ...summary(t), image };
  },
  async back({ tab }) {
    const t = await ownTab(tab);
    await chrome.tabs.goBack(t.id);
    const loaded = await waitForLoad(t.id);
    return { ...summary(loaded), text: (await run(t.id, snapshot)).text };
  },
  async console({ tab }) {
    const t = await ownTab(tab);
    const [result] = await chrome.scripting.executeScript({ target: { tabId: t.id }, func: consoleRead, world: "MAIN" });
    return { ...summary(t), text: result?.result?.text || "" };
  },
  async close({ tab }) {
    const t = await ownTab(tab);
    await chrome.tabs.remove(t.id);
    return { note: `Closed tab ${t.id}.` };
  },
};

// ---------------------------------------------------------------- the loop

async function loop() {
  if (running) return;
  running = true;
  try {
    for (;;) {
      const { token, paused } = await settings();
      if (!token || paused) break;
      let next;
      try { next = await api("/next"); }
      catch (e) { await setBadge(e.message === "unlinked" ? "" : "!"); break; }
      await setBadge("on");
      const step = next.command;
      if (!step) continue; // nothing to do yet: ask again
      await setBadge("…");
      let body;
      try {
        const handler = actions[step.action];
        if (!handler) throw new Error("Unknown step.");
        body = { id: step.id, ok: true, result: await handler(step.args || {}) };
      } catch (e) {
        body = { id: step.id, ok: false, result: { error: String(e?.message || e).slice(0, 500) } };
      }
      try { await api("/result", { method: "POST", body: JSON.stringify(body) }); } catch { /* the task times out and says so */ }
      await setBadge("on");
    }
  } finally {
    running = false;
  }
}

async function setBadge(state) {
  const text = state === "on" ? "" : state;
  await chrome.action.setBadgeText({ text });
  await chrome.action.setBadgeBackgroundColor({ color: state === "!" ? "#b4441c" : "#20b486" });
}

// Wake up every 30 seconds (service workers sleep), and right away on install, start-up and any settings change.
chrome.alarms.create("saker-poll", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(a => {
  if (a.name === "saker-poll") { void loop(); void watchTasks(); }
  else if (a.name.startsWith("sc:")) void runScheduled(a.name.slice(3));
});
chrome.runtime.onStartup.addListener(() => { void loop(); void syncSchedules(); });
chrome.runtime.onInstalled.addListener(() => void loop());
chrome.storage.onChanged.addListener(changes => { if (changes.token || changes.paused) void loop(); });
chrome.tabs.onRemoved.addListener(async id => {
  const { tabs } = await settings();
  if (tabs.includes(id)) await chrome.storage.local.set({ tabs: tabs.filter(t => t !== id) });
});

// The toolbar button opens Saker's side panel.
chrome.sidePanel?.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => undefined);

/** The person shared this tab with Saker from the side panel: it joins Saker's tabs (and its green group). */
async function shareTab(tabId) {
  const { tabs, group } = await settings();
  if (!tabs.includes(tabId)) await chrome.storage.local.set({ tabs: [...tabs, tabId] });
  try {
    let groupId = group;
    try { if (groupId != null) await chrome.tabGroups.get(groupId); } catch { groupId = null; }
    groupId = await chrome.tabs.group({ tabIds: [tabId], ...(groupId != null ? { groupId } : {}) });
    await chrome.tabGroups.update(groupId, { title: "Saker", color: "green" });
    await chrome.storage.local.set({ group: groupId });
  } catch { /* tab groups unavailable */ }
  await hookConsole(tabId);
}

// The side panel asks the worker to start, check and stop tasks (the device token never leaves the worker).
chrome.runtime.onMessage.addListener((message, _sender, reply) => {
  const kinds = { start: 1, status: 1, stop: 1, models: 1 };
  if (!kinds[message?.type]) return false;
  (async () => {
    try {
      if (message.type === "start") {
        reply({ ok: true, task: await startTask(message) });
      } else if (message.type === "models") {
        reply({ ok: true, models: await api("/models") });
      } else if (message.type === "status") {
        reply({ ok: true, task: await api(`/tasks/${encodeURIComponent(message.id)}`) });
      } else {
        reply({ ok: true, task: await api(`/tasks/${encodeURIComponent(message.id)}/stop`, { method: "POST" }) });
      }
    } catch (e) { reply({ ok: false, error: String(e?.message || e) }); }
  })();
  return true;
});

/** Start a task: from the panel, a shortcut, a schedule or the right-click menu. Remembered for notifications. */
async function startTask({ goal, tab = null, tabs = [], mode = "act", model = null, source = "panel" }) {
  if (tab) await shareTab(tab.id);
  for (const t of tabs) await shareTab(t.id);
  const time_zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const body = { goal, tab, tabs, time_zone, mode, ...(model && model !== "auto" ? { model } : {}) };
  const task = await api("/tasks", { method: "POST", body: JSON.stringify(body) });
  const { panelTasks = [], watched = {}, goals = {} } = await chrome.storage.local.get(["panelTasks", "watched", "goals"]);
  watched[task.id] = { state: "running", title: task.title, url: task.url, source };
  goals[task.id] = goal;
  const keep = Object.keys(goals).slice(-40);
  await chrome.storage.local.set({
    panelTasks: [task.id, ...panelTasks.filter((id) => id !== task.id)].slice(0, 8),
    watched, goals: Object.fromEntries(keep.map((k) => [k, goals[k]])),
  });
  void loop();
  return task;
}

// ---------------------------------------------------------------- notifications (like Claude in Chrome)

function stateOf(t) {
  if (t.waiting) return "waiting";
  return ["completed", "failed", "cancelled"].includes(t.status) ? t.status : "running";
}

/** Check the tasks this Chrome started; tell the person when one needs them or is done. */
async function watchTasks() {
  const { watched = {}, token, notify = true } = await chrome.storage.local.get(["watched", "token", "notify"]);
  if (!token) return;
  let changed = false;
  for (const [id, before] of Object.entries(watched)) {
    if (["completed", "failed", "cancelled"].includes(before.state)) continue;
    let task;
    try { task = await api(`/tasks/${encodeURIComponent(id)}`); } catch { continue; }
    const now = stateOf(task);
    if (now === before.state) continue;
    watched[id] = { ...before, state: now };
    changed = true;
    if (!notify || now === "cancelled") continue;
    const message = now === "waiting" ? (task.waiting?.kind === "question" ? "Saker has a question." : "Saker needs your OK to continue.")
      : now === "completed" ? (task.answer || "Done.").slice(0, 180) : now === "failed" ? "Saker couldn't finish this." : "";
    if (message) chrome.notifications?.create(`task:${id}`, { type: "basic", iconUrl: "icons/icon-128.png", title: task.title || "Saker", message, priority: now === "waiting" ? 2 : 0 });
  }
  const ids = Object.keys(watched);
  if (ids.length > 30) { for (const id of ids.slice(0, ids.length - 30)) delete watched[id]; changed = true; }
  if (changed) await chrome.storage.local.set({ watched });
}

chrome.notifications?.onClicked.addListener(async (id) => {
  const [kind, rest] = id.split(/:(.*)/);
  const { watched = {} } = await chrome.storage.local.get("watched");
  if (kind === "task" && watched[rest]?.url) await chrome.tabs.create({ url: watched[rest].url });
  chrome.notifications.clear(id);
});

// ---------------------------------------------------------------- shortcuts on a schedule

async function syncSchedules() {
  const { shortcuts = [] } = await chrome.storage.local.get("shortcuts");
  const alarms = await chrome.alarms.getAll();
  for (const a of alarms) if (a.name.startsWith("sc:") && !shortcuts.some((s) => `sc:${s.id}` === a.name && s.schedule)) await chrome.alarms.clear(a.name);
  for (const s of shortcuts) {
    if (!s.schedule) continue;
    const existing = alarms.find((a) => a.name === `sc:${s.id}`);
    if (!existing) chrome.alarms.create(`sc:${s.id}`, { when: nextRun(s.schedule) });
  }
}

async function runScheduled(id) {
  const { shortcuts = [], paused, token } = await chrome.storage.local.get(["shortcuts", "paused", "token"]);
  const s = shortcuts.find((x) => x.id === id);
  if (!s || !s.schedule) return;
  chrome.alarms.create(`sc:${id}`, { when: nextRun(s.schedule) });
  if (!token || paused) return;
  try {
    await startTask({ goal: s.prompt, mode: s.mode || "act", model: s.model || null, source: "schedule" });
  } catch (e) {
    chrome.notifications?.create(`sc-fail:${id}`, { type: "basic", iconUrl: "icons/icon-128.png", title: `Couldn't run "${s.name}"`, message: String(e?.message || e).slice(0, 180) });
  }
}

// ---------------------------------------------------------------- record a workflow

// Steps arrive close together (a click, then the form's submit): handle them one at a time so none is lost.
let recQueue = Promise.resolve();
const inOrder = (fn) => (recQueue = recQueue.then(fn, fn));

async function recordingState() {
  return (await chrome.storage.session.get("recording")).recording || null;
}

async function startRecording(tab) {
  const rec = { tabId: tab.id, steps: [`Go to ${tab.url}`], lastUrl: tab.url };
  await chrome.storage.session.set({ recording: rec });
  try { await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: recorder }); } catch { /* not a web page */ }
  await chrome.action.setBadgeText({ text: "REC" });
  await chrome.action.setBadgeBackgroundColor({ color: "#c0532b" });
  return rec;
}

async function addStep(text) {
  const rec = await recordingState();
  if (!rec) return;
  if (rec.steps[rec.steps.length - 1] === text) return;
  // Typing in a field fires once per change: keep only the last value for the same field.
  const prev = rec.steps[rec.steps.length - 1] || "";
  const field = (t) => (t.match(/^Type ".*" into (".*")$/) || [])[1];
  if (field(text) && field(prev) === field(text)) rec.steps.pop();
  rec.steps.push(text);
  await chrome.storage.session.set({ recording: rec });
}

chrome.tabs.onUpdated.addListener((tabId, info, tab) => { if (info.status === "complete") void inOrder(() => pageLoaded(tabId, tab)); });

async function pageLoaded(tabId, tab) {
  const rec = await recordingState();
  if (!rec || rec.tabId !== tabId) return;
  {
    if (tab.url && tab.url !== rec.lastUrl) {
      const last = rec.steps[rec.steps.length - 1] || "";
      // A page opened by a click doesn't need its own "Go to" step.
      if (!/^(Click|Submit)/.test(last)) rec.steps.push(`Go to ${tab.url}`);
      rec.lastUrl = tab.url;
      await chrome.storage.session.set({ recording: rec });
    }
    try { await chrome.scripting.executeScript({ target: { tabId }, func: recorder }); } catch { /* not a web page */ }
  }
}

async function stopRecording() {
  await recQueue;
  const rec = await recordingState();
  await chrome.storage.session.remove("recording");
  await setBadge("on");
  return rec ? rec.steps : [];
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  const kinds = { "rec-start": 1, "rec-stop": 1, "rec-state": 1, "rec-step": 1, "schedules-changed": 1, "run-shortcut": 1 };
  if (!kinds[message?.type]) return false;
  (async () => {
    try {
      if (message.type === "rec-step") {
        const rec = await recordingState();
        if (rec && sender.tab?.id === rec.tabId) await inOrder(() => addStep(String(message.text).slice(0, 300)));
        reply({ ok: true });
      } else if (message.type === "rec-start") {
        reply({ ok: true, recording: await startRecording(message.tab) });
      } else if (message.type === "rec-stop") {
        reply({ ok: true, steps: await stopRecording() });
      } else if (message.type === "rec-state") {
        reply({ ok: true, recording: await recordingState() });
      } else if (message.type === "run-shortcut") {
        reply({ ok: true, task: await startTask({ ...message, source: "shortcut" }) });
      } else {
        await syncSchedules();
        reply({ ok: true });
      }
    } catch (e) { reply({ ok: false, error: String(e?.message || e) }); }
  })();
  return true;
});

// ---------------------------------------------------------------- right-click: ask Saker

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus?.removeAll(() => {
    chrome.contextMenus.create({ id: "ask-page", title: "Ask Saker about this page", contexts: ["page"] });
    chrome.contextMenus.create({ id: "ask-selection", title: "Ask Saker about \"%s\"", contexts: ["selection"] });
  });
  void syncSchedules();
});

chrome.contextMenus?.onClicked.addListener(async (info, tab) => {
  if (tab?.id != null) await chrome.sidePanel.open({ tabId: tab.id }).catch(() => undefined);
  const draft = info.menuItemId === "ask-selection" ? `About this: "${(info.selectionText || "").slice(0, 1500)}"\n\n` : "Summarise this page.";
  await chrome.storage.session.set({ draft });
});

// The side panel asks the worker to link with a code.
chrome.runtime.onMessage.addListener((message, _sender, reply) => {
  if (message?.type !== "pair") return false;
  (async () => {
    try {
      const server = (message.server || DEFAULT_SERVER).replace(/\/$/, "");
      const response = await fetch(`${server}/api/v1/chrome/pair`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: message.code, name: message.name || "Chrome" }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "That code didn't work.");
      await chrome.storage.local.set({ server, token: data.token, paused: false });
      reply({ ok: true });
    } catch (e) { reply({ ok: false, error: String(e?.message || e) }); }
  })();
  return true;
});

void loop();
