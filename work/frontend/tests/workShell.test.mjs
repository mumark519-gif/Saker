import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

const read = path => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const walk = dir => readdirSync(dir, { withFileTypes: true }).flatMap(entry =>
  entry.isDirectory() ? walk(join(dir, entry.name)) : [join(dir, entry.name)]);

test("one brand file names both products and both ways of working", () => {
  const brand = read("src/work/brand.ts");
  assert.match(brand, /ai: "Saker"/);
  assert.match(brand, /codeName: "Saker Code"/);
  assert.match(brand, /label: "On its own"/);
  assert.match(brand, /label: "Ask first"/);
  assert.doesNotMatch(brand, /Cowork|Falcon/);
});

test("the sidebar is New task, the five sections and recent tasks; the top bar has no mode switch", () => {
  const shell = read("src/work/WorkApp.tsx");
  for (const label of ["Projects", "Automations", "Library", "Scheduled", "Customize"]) {
    assert.match(shell, new RegExp(`label: "${label}"`));
  }
  assert.match(shell, /New task/);
  assert.match(shell, /Recents/);
  assert.doesNotMatch(shell, /<ModeSwitch/);
  assert.doesNotMatch(shell, /proven<br \/>success/);
  // Older links still land somewhere sensible.
  assert.match(shell, /first === "connections"\) return \{ name: "customize"/);
  assert.match(shell, /first === "routines"\) return \{ name: "scheduled" \}/);
});

test("Auto or Ask first is chosen right in the message bar, next to the model", () => {
  const composer = read("src/work/Composer.tsx");
  assert.match(composer, /className="sk-mode"/);
  assert.match(composer, /role="menuitemradio" aria-checked=\{mode === "together"\}/);
  assert.doesNotMatch(composer, /Ask before acting/);
});

test("the message bar picks a model and an effort level", () => {
  const composer = read("src/work/Composer.tsx");
  // Claude-style menu: effort and more models are side menus, and the menu always fits in the window.
  assert.match(composer, /<ModelMenu models=\{menuModels\}/);
  const menu = read("src/components/ModelMenu.tsx");
  assert.match(menu, /aria-label=\{side === "effort" \? "Effort" : "More models"\}/);
  assert.match(menu, /const up = height > below && above > below/);
  assert.match(composer, /`\$\{current\.id\}:\$\{currentEffort\.id\}`/);
  assert.match(composer, /stored\("saker_model_v2", "auto"\)/);  // Auto is the default
  // Each model shows its logo (Claude, GPT, Gemini), in the list and on the button, and Max-only models say so.
  assert.match(menu, /<ModelLogo brand=\{m\.brand\} size=\{16\} \/>/);
  assert.match(menu, /<ModelLogo brand=\{current\?\.brand\} size=\{14\} \/>/);
  assert.match(composer, /brand: m\.provider/);
  assert.match(composer, /tag: m\.plan_locked \? \(m\.plan_needed === "pro" \? "Pro" : "Max"\) : undefined/);
  // The same menu file in Saker Code (when the whole repository is checked out).
  const codeMenu = new URL("../../../code/apps/web/src/components/ModelMenu.tsx", import.meta.url);
  if (existsSync(codeMenu)) assert.equal(menu, readFileSync(codeMenu, "utf8"));
});

test("home greets by time of day with the Saker mark", () => {
  const home = read("src/work/Home.tsx");
  assert.match(home, /<SakerMark size=\{34\}/);
  assert.match(home, /greeting\(displayName\(username, name\)\)/);
  const greet = read("src/work/greeting.ts");
  for (const part of ["dawn", "morning", "afternoon", "evening", "night"]) assert.match(greet, new RegExp(`${part}: \\[`));
});

test("runs send their mode and can be switched or steered mid-run", () => {
  const api = read("src/work/api.ts");
  assert.match(api, /\{ project_id: projectId, goal, mode,/);
  assert.match(api, /\/mode`, \{ mode \}/);
  assert.match(api, /\/guidance`, \{ text \}/);
});

test("removed products leave no trace in the Work frontend", () => {
  const files = walk(new URL("../src", import.meta.url).pathname).filter(f => /\.(tsx?|css)$/.test(f));
  for (const file of files) {
    const text = readFileSync(file, "utf8");
    assert.doesNotMatch(text, /\/(finance|news|maps|code)\//, file);
  }
});

test("proof is shown only when verification passed", () => {
  const run = read("src/work/RunView.tsx");
  assert.match(run, /job\.proof_available && proof\s*\?\s*<ProofReceipt/);
  assert.match(run, /Done, not proven|did not pass verification/);
});

test("Auto / Ask first lives in the message bar; Saker | Code is a separate app switch, like Claude's", () => {
  const bar = read("src/work/Composer.tsx");
  assert.match(bar, /onMode\("autonomous"\)/);
  assert.match(bar, /onMode\("together"\)/);
  assert.match(bar, /Ask first/);
  const apps = read("src/work/AppSwitch.tsx");
  assert.match(apps, /aria-current="page"/);
  assert.match(apps, /href=\{BRAND\.codeUrl\}/);
  const shell = read("src/work/WorkApp.tsx");
  assert.match(shell, /<AppSwitch compact=\{collapsed\} \/>/); // collapses with the sidebar, like Code
  assert.match(shell, /saker_rail_width/);
  assert.match(shell, /mode=together/); // Saker Code can deep-link into Cowork
});

test("settings and the account menu cover account, security, data and theme", () => {
  const settings = read("src/work/Settings.tsx");
  for (const id of ["general", "personalization", "appearance", "notifications", "security", "connections", "billing", "privacy"]) {
    assert.match(settings, new RegExp(`id: "${id}"`));
  }
  assert.match(settings, /mfaEnable/);
  assert.match(settings, /revokeOtherSessions/);
  assert.match(settings, /exportData/);
  const menu = read("src/work/AccountMenu.tsx");
  assert.match(menu, /role="menu"/);
  assert.match(menu, /"system"/);
  assert.match(read("src/work/WorkApp.tsx"), /#\/settings|name: "settings"/);
});

test("both themes are defined and the choice is remembered", () => {
  const css = read("src/work/work.css");
  assert.match(css, /\[data-theme="dark"\] \{/);
  assert.match(read("src/work/WorkApp.tsx"), /saker_theme/);
});

test("verified receipts can be shared publicly and the link can be turned off", () => {
  const receipt = read("src/work/ProofReceipt.tsx");
  assert.match(receipt, /Share receipt/);
  assert.match(receipt, /Turn off link/);
  const app = read("src/app/App.tsx");
  // The public receipt renders before the sign-in check.
  assert.match(app, /if \(receipt\) return <PublicReceipt[\s\S]*if \(!authed\)/);
  assert.match(read("src/work/api.ts"), /\/work\/receipts\//);
});

test("Ctrl/Cmd+K opens a command palette over runs, pages and actions", () => {
  const palette = read("src/work/CommandPalette.tsx");
  assert.match(palette, /role="listbox"/);
  assert.match(palette, /ArrowDown/);
  assert.match(read("src/work/WorkApp.tsx"), /e\.key\.toLowerCase\(\) === "k"/);
});

test("the message bar has one + menu, voice input and the usage dial", () => {
  const composer = read("src/work/Composer.tsx");
  assert.match(composer, /aria-label="Add files, photos and more"/);
  assert.match(composer, /Add files or photos/);
  assert.match(composer, /useDictation/);
  assert.match(composer, /<UsageDial/);
  assert.match(read("src/work/api.ts"), /document_ids: documentIds/);
  // Plan and usage live in the message bar and account menu, not the sidebar.
  assert.doesNotMatch(read("src/work/WorkApp.tsx"), /route: "plan"/);
});

test("a finished run shows the answer itself, with a copy button", () => {
  const run = read("src/work/RunView.tsx");
  assert.match(run, /job\.status === "completed" && <ResultCard/);
  assert.match(run, /read\(synthesis\?\.result, "answer"\)/);
  assert.match(run, /"analysis"/);
  assert.match(run, /navigator\.clipboard\.writeText/);
});

test("a task that ran out of time offers Run again instead of a Resume that can't work", () => {
  const run = read("src/work/RunView.tsx");
  assert.match(run, /canResume = \[[^\]]+\]\.includes\(job\.status\) && !outOfTime/);
  assert.match(run, /Run again/);
  assert.match(run, /ran out of time/);
});

test("new tasks run on the agent and open as a conversation", () => {
  const home = read("src/work/Home.tsx");
  assert.match(home, /workApi\.create\(project\.id, text, mode, docs, model, "agent", \{ \.\.\.extras, incognito \}\)/);
  const page = read("src/work/TaskPage.tsx");
  assert.match(page, /kind === "agent"\s*\?\s*<AgentRun/);
  const run = read("src/work/AgentRun.tsx");
  assert.match(run, /workApi\.agentDecide\(job\.id, approve, note\)/);
  assert.match(run, /workApi\.agentReply\(job\.id, text, \{ model, mode/);
  assert.match(run, /agent\.draft/);
  assert.match(run, /Approve<\/button>/);
});

test("answers render as sanitized markdown with safe links", () => {
  const md = read("src/work/Markdown.tsx");
  assert.match(md, /DOMPurify\.sanitize/);
  assert.match(md, /rel", "noopener noreferrer"/);
  assert.match(md, /FORBID_TAGS: \["style", "iframe", "form", "input", "img"\]/);
});

test("finished answers have copy, read aloud, rating, retry and share", () => {
  const actions = read("src/work/AnswerActions.tsx");
  for (const label of ["Copy", "Read aloud", "Good answer", "Not helpful", "Try again", "Share"]) assert.match(actions, new RegExp(label));
  assert.match(actions, /speechSynthesis/);
  const run = read("src/work/AgentRun.tsx");
  assert.match(run, /<AnswerActions/);
  assert.match(run, /agentRetry/);
  assert.match(read("src/app/App.tsx"), /SharedConversation/);
});

test("Saker and Saker Code share the same conversation styles and chat rows", () => {
  const same = [["src/work/conversation.css", "../../code/apps/web/src/styles/conversation.css"],
                ["src/work/ChatRow.tsx", "../../code/apps/web/src/components/ChatRow.tsx"],
                ["src/work/FollowLatest.tsx", "../../code/apps/web/src/components/FollowLatest.tsx"],
                ["src/work/YouMessage.tsx", "../../code/apps/web/src/components/YouMessage.tsx"]];
  for (const [a, b] of same) assert.equal(read(a), read(b), `${a} and ${b} must stay identical`);
  const composer = read("src/work/Composer.tsx");
  assert.match(composer, /sk-stop/);          // Send turns into Stop while working
  assert.match(composer, /Ask first/);        // mode sits in the bar, not hidden in a menu
  assert.match(read("src/work/AgentRun.tsx"), /<Composer/); // same bar in a conversation
  assert.match(read("src/work/Settings.tsx"), /MemorySettings/);
});
