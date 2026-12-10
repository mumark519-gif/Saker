const $ = id => document.getElementById(id);

async function render() {
  const s = await chrome.storage.local.get(["token", "paused", "server"]);
  $("unlinked").hidden = !!s.token;
  $("linked").hidden = !s.token;
  $("server").value = s.server || "";
  if (s.token) {
    $("status").textContent = s.paused ? "Paused. Saker can't use this Chrome." : "Linked. Saker can use this Chrome when a task needs it.";
    $("status").className = s.paused ? "paused" : "";
    $("pause").textContent = s.paused ? "Resume" : "Pause";
  }
}

$("pair").addEventListener("submit", async e => {
  e.preventDefault();
  $("error").hidden = true;
  const button = e.submitter; button.disabled = true; button.textContent = "Linking…";
  const name = `Chrome on ${navigator.userAgentData?.platform || navigator.platform || "this computer"}`;
  const reply = await chrome.runtime.sendMessage({ type: "pair", code: $("code").value.trim(), server: $("server").value.trim() || undefined, name });
  button.disabled = false; button.textContent = "Link";
  if (!reply?.ok) { $("error").textContent = reply?.error || "That didn't work."; $("error").hidden = false; return; }
  await render();
});
$("pause").addEventListener("click", async () => {
  const { paused } = await chrome.storage.local.get("paused");
  await chrome.storage.local.set({ paused: !paused });
  await render();
});
$("unlink").addEventListener("click", async () => {
  await chrome.storage.local.remove(["token", "tabs", "group"]);
  await render();
});
void render();
