// Saker for Chrome: runs the steps a Saker task asks for, in tabs Saker opened (the "Saker" tab group).
// It holds no secrets but its own device token, and it only ever touches tabs it opened itself.
import { snapshot, clickRef, typeRef } from "./page.js";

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
chrome.alarms.onAlarm.addListener(a => { if (a.name === "saker-poll") void loop(); });
chrome.runtime.onStartup.addListener(() => void loop());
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
}

// The side panel asks the worker to start, check and stop tasks (the device token never leaves the worker).
chrome.runtime.onMessage.addListener((message, _sender, reply) => {
  const kinds = { start: 1, status: 1, stop: 1 };
  if (!kinds[message?.type]) return false;
  (async () => {
    try {
      if (message.type === "start") {
        let tab = null;
        if (message.tab) { await shareTab(message.tab.id); tab = message.tab; }
        const time_zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
        reply({ ok: true, task: await api("/tasks", { method: "POST", body: JSON.stringify({ goal: message.goal, tab, time_zone }) }) });
        void loop();
      } else if (message.type === "status") {
        reply({ ok: true, task: await api(`/tasks/${encodeURIComponent(message.id)}`) });
      } else {
        reply({ ok: true, task: await api(`/tasks/${encodeURIComponent(message.id)}/stop`, { method: "POST" }) });
      }
    } catch (e) { reply({ ok: false, error: String(e?.message || e) }); }
  })();
  return true;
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
