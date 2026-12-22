import { describe, expect, it, vi } from "vitest";

vi.mock("monaco-editor", () => ({}));
import { findByKeys, importKeybindings, pressed, showKeys, type Command } from "./commands";
import { score } from "./CommandPalette";
import { fillIn, parseJsonc } from "./dap";
import { findConflicts, lineDiff, resolveConflict } from "./lineDiff";
import { folderUri, relativeTo } from "./lsp";
import { findTasks, runFileCommand } from "./run";
import { fromVsCode } from "./useIdePrefs";

const key = (o: Partial<KeyboardEvent>) => pressed({ key: "", code: "", ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, ...o } as KeyboardEvent, false);
const apply = (a: string, b: string) => {
  const x = a.split("\n"), y = b.split("\n"), out = [...x];
  for (const h of [...lineDiff(a, b)].reverse()) out.splice(h.aStart, h.aEnd - h.aStart, ...y.slice(h.bStart, h.bEnd));
  return out.join("\n");
};

describe("shortcuts", () => {
  it("reads keys the same with Shift, and on other layouts", () => {
    expect(key({ key: "P", code: "KeyP", ctrlKey: true, shiftKey: true })).toBe("Mod+Shift+P");
    expect(key({ key: "~", code: "Backquote", ctrlKey: true, shiftKey: true })).toBe("Mod+Shift+`");
    expect(key({ key: "a", code: "KeyQ", ctrlKey: true })).toBe("Mod+A"); // AZERTY
    expect(key({ key: "Shift", code: "ShiftLeft", shiftKey: true })).toBe("");
    expect(showKeys("Mod+Shift+P", false)).toBe("Ctrl+Shift+P");
    expect(showKeys("Mod+Shift+P", true)).toBe("⌘⇧P");
  });
  it("lets a changed shortcut win over a default", () => {
    const c = [{ id: "a", label: "", keys: "Mod+K", run() {} }, { id: "b", label: "", keys: "Mod+L", run() {} }] as Command[];
    expect(findByKeys(c, { b: "Mod+K" }, "Mod+K")?.id).toBe("b");
    expect(findByKeys(c, { a: "" }, "Mod+K")).toBeUndefined();
  });
  it("imports VS Code's keybindings", () => {
    expect(importKeybindings([{ key: "ctrl+shift+t", command: "workbench.action.quickOpen" }, { key: "ctrl+k ctrl+s", command: "workbench.action.openSettings" }, { key: "f6", command: "workbench.action.debug.start" }]))
      .toEqual({ "go-file": "Mod+Shift+T", debug: "F6" });
  });
});

describe("comparing lines", () => {
  it("turns the old text into the new one", () => {
    for (const [a, b] of [["a\nb\nc", "a\nx\nc"], ["", "a\nb"], ["a\nb\nc\nd", "b\nd\ne"], ["1\n2\n3\n4\n5", "0\n1\n3\n4\n4.5\n5"], ["same", "same"]]) expect(apply(a, b)).toBe(b);
    expect(lineDiff("a\nb\nc", "a\nc")).toEqual([{ aStart: 1, aEnd: 2, bStart: 1, bEnd: 1 }]);
  });
  it("settles merge conflicts", () => {
    const text = "top\n<<<<<<< HEAD\nmine\n||||||| base\nold\n=======\ntheirs\n>>>>>>> other\nend";
    const [c] = findConflicts(text);
    expect(resolveConflict(text, c, "ours")).toBe("top\nmine\nend");
    expect(resolveConflict(text, c, "theirs")).toBe("top\ntheirs\nend");
    expect(resolveConflict(text, c, "both")).toBe("top\nmine\ntheirs\nend");
  });
});

describe("language servers and debugging", () => {
  it("matches file addresses however the server writes them", () => {
    expect(folderUri("/home/me/my app")).toBe("file:///home/me/my%20app");
    expect(relativeTo(folderUri("C:\\Users\\me\\app"), "file:///c:/Users/me/app/src/a.ts")).toBe("src/a.ts");
    expect(relativeTo(folderUri("\\\\?\\C:\\app"), "file:///c%3A/app/x.py")).toBe("x.py");
    expect(relativeTo("file:///home/me/app", "file:///home/me/app2/a.ts")).toBeNull();
  });
  it("reads launch.json with comments and trailing commas", () => {
    expect(parseJsonc('{ // hi\n "a": "x // not a comment", /* no */ "b": [1, 2,], }')).toEqual({ a: "x // not a comment", b: [1, 2] });
    expect(fillIn({ program: "${workspaceFolder}/a.js", args: ["${file}"] }, { root: "/p", file: "src/b.js" })).toEqual({ program: "/p/a.js", args: ["/p/src/b.js"] });
  });
});

describe("running and settings", () => {
  it("finds a project's scripts", async () => {
    const files: Record<string, string> = { "package.json": '{"scripts":{"dev":"vite"}}', "pnpm-lock.yaml": "", "apps/web/package.json": '{"scripts":{"test":"vitest"}}', Makefile: "build: x\n\techo\nX := 1\n" };
    const t = await findTasks(new Set(Object.keys(files)), async (f) => files[f]);
    expect(t.map((x) => [x.command, x.dir])).toEqual([["pnpm run dev", ""], ["pnpm run test", "apps/web"], ["make build", undefined]]);
  });
  it("quotes file names it runs", () => {
    expect(runFileCommand("my file$(x).py")).toBe('python3 "my file\\$(x).py"');
    expect(runFileCommand("notes.txt")).toBeNull();
  });
  it("takes over VS Code settings and ignores the rest", () => {
    expect(fromVsCode({ "editor.fontSize": 15, "editor.tabSize": "x", "files.autoSave": "afterDelay", "editor.rulers": [80, { column: 100 }], "workbench.sideBar": 1 })).toEqual({ fontSize: 15, autoSave: true, rulers: "80, 100" });
  });
  it("ranks a file's name above its folder", () => {
    expect(score("src/server.ts", "server")).toBeGreaterThan(score("server/index.ts", "server"));
    expect(score("src/server.ts", "srvts")).toBeGreaterThan(0);
    expect(score("src/server.ts", "zzz")).toBe(0);
  });
});
