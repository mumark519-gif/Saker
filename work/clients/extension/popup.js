import { buildRunGoal, normalizeApiOrigin, permissionPattern } from "./context.js";

const $ = id => document.getElementById(id);
let apiOrigin = "";
let token = "";
let challenge = "";
let page = null;
let busy = false;

function message(error = "", status = "") {
  $("error").textContent = error;
  $("error").hidden = !error;
  $("status").textContent = status;
}

function show() {
  $("setup").hidden = !!apiOrigin;
  $("auth").hidden = !apiOrigin || !!token;
  $("workspace").hidden = !apiOrigin || !token;
  $("login").hidden = !!challenge;
  $("mfa").hidden = !challenge;
}

async function request(path, options = {}) {
  const response = await fetch(`${apiOrigin}${path}`, { ...options, headers: {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.body instanceof URLSearchParams ? { "Content-Type": "application/x-www-form-urlencoded" }
      : options.body ? { "Content-Type": "application/json" } : {}),
  } });
  if (response.status === 401 && token) {
    token = "";
    await chrome.storage.session.remove("falconToken");
    show();
  }
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try { const body = await response.json(); detail = String(body.detail || detail); } catch { /* keep status */ }
    throw new Error(detail);
  }
  return response.json();
}

async function refresh() {
  const [hubs, result] = await Promise.all([request("/projects"), request("/work/jobs")]);
  const select = $("hub");
  const prior = select.value;
  select.replaceChildren();
  for (const hub of hubs) {
    const option = document.createElement("option"); option.value = hub.id; option.textContent = hub.name;
    select.append(option);
  }
  if (hubs.some(hub => hub.id === prior)) select.value = prior;
  const list = $("runs"); list.replaceChildren();
  for (const run of result.jobs.slice(0, 10)) {
    const item = document.createElement("li");
    const title = document.createElement("strong"); title.textContent = run.title || run.goal?.slice(0, 100) || run.id;
    const status = document.createElement("span"); status.textContent = `${run.status} · ${run.id.slice(0, 8)}`;
    item.append(title, status); list.append(item);
  }
  if (!result.jobs.length) {
    const item = document.createElement("li"); item.textContent = "No Runs yet."; list.append(item);
  }
}

async function guarded(action) {
  if (busy) return;
  busy = true; message();
  for (const button of document.querySelectorAll("button")) button.disabled = true;
  try { await action(); }
  catch (cause) { message(cause instanceof Error ? cause.message : String(cause)); }
  finally { busy = false; for (const button of document.querySelectorAll("button")) button.disabled = false; }
}

$("connect").addEventListener("click", () => {
  void guarded(async () => {
    const origin = normalizeApiOrigin($("api-origin").value);
    const granted = await chrome.permissions.request({ origins: [permissionPattern(origin)] });
    if (!granted) throw new Error("API host access was not granted.");
    if (origin !== apiOrigin) {
      token = "";
      await chrome.storage.session.remove("falconToken");
    }
    apiOrigin = origin;
    await chrome.storage.local.set({ falconApiOrigin: origin });
    show(); message("", `Connected to ${origin}. Sign in to continue.`);
  });
});

$("login").addEventListener("submit", event => {
  event.preventDefault();
  void guarded(async () => {
    const data = await request("/login", { method: "POST", body: new URLSearchParams({
      username: $("username").value.trim(), password: $("password").value,
    }) });
    $("password").value = "";
    if (data.mfa_required && data.mfa_challenge) { challenge = data.mfa_challenge; show(); return; }
    if (!data.access_token) throw new Error("Sign-in returned no session token.");
    token = data.access_token;
    await chrome.storage.session.set({ falconToken: token });
    show(); await refresh();
  });
});

$("mfa").addEventListener("submit", event => {
  event.preventDefault();
  void guarded(async () => {
    const data = await request("/account/mfa/login", { method: "POST", body: JSON.stringify({
      challenge_token: challenge, code: $("mfa-code").value.trim(),
    }) });
    if (!data.access_token) throw new Error("MFA verification returned no session token.");
    token = data.access_token; challenge = ""; $("mfa-code").value = "";
    await chrome.storage.session.set({ falconToken: token });
    show(); await refresh();
  });
});

$("signout").addEventListener("click", () => {
  void guarded(async () => {
    let serverFailed = false;
    try { if (token) await request("/account/logout", { method: "POST" }); }
    catch { serverFailed = true; }
    token = ""; challenge = ""; page = null;
    await chrome.storage.session.remove("falconToken");
    $("page-preview").hidden = true; show();
    message(serverFailed ? "Local session cleared, but server revocation could not be confirmed. Review sessions in Falcon Settings." : "",
      serverFailed ? "" : "Signed out and revoked the extension session.");
  });
});

$("capture").addEventListener("click", () => {
  void guarded(async () => {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id || !/^https?:\/\//.test(tab.url || "")) throw new Error("Open an ordinary web page, then try again.");
    const [result] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: () => ({
      title: document.title.slice(0, 300),
      url: `${location.origin}${location.pathname}`.slice(0, 2000),
      selection: (window.getSelection()?.toString() || "").slice(0, 3000),
    }) });
    if (!result?.result) throw new Error("Could not read this page.");
    page = result.result;
    $("page-title").textContent = page.title;
    $("page-url").textContent = page.url;
    $("selection").value = page.selection;
    $("page-preview").hidden = false;
    message("", "Review the page context and outcome before creating a Run.");
  });
});

$("create").addEventListener("click", () => {
  void guarded(async () => {
    const hubId = $("hub").value;
    if (!hubId) throw new Error("Create a Hub in Falcon before adding a Run.");
    const goal = buildRunGoal($("outcome").value, page);
    const job = await request("/work/jobs", { method: "POST", body: JSON.stringify({
      project_id: hubId, goal, kind: "general", permissions: [],
    }) });
    await refresh();
    message("", `Pending Work Run ${job.id.slice(0, 8)} created. It has not been started.`);
  });
});

$("refresh").addEventListener("click", () => void guarded(refresh));

void (async () => {
  try {
    const saved = await chrome.storage.local.get("falconApiOrigin");
    const session = await chrome.storage.session.get("falconToken");
    if (saved.falconApiOrigin) {
      apiOrigin = normalizeApiOrigin(saved.falconApiOrigin);
      const allowed = await chrome.permissions.contains({ origins: [permissionPattern(apiOrigin)] });
      if (!allowed) { apiOrigin = ""; await chrome.storage.session.remove("falconToken"); }
    }
    token = apiOrigin ? session.falconToken || "" : "";
    $("api-origin").value = apiOrigin;
    show();
    if (apiOrigin && token) await refresh();
  } catch (cause) { message(cause instanceof Error ? cause.message : String(cause)); show(); }
})();
