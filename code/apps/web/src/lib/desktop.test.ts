import { afterEach, describe, expect, it, vi } from "vitest";
import { desktopUpdate, isNewer, linkFolder } from "./desktop";

const blocked = (cmd: string) => Promise.reject(`Command ${cmd} not allowed by ACL`);
afterEach(() => vi.unstubAllGlobals());

describe("an app that refuses Saker Code's commands", () => {
  it("says what to do instead of showing the raw error", async () => {
    vi.stubGlobal("window", { __TAURI__: { core: { invoke: blocked } }, location: { origin: "https://code.saker.llc" } });
    await expect(linkFolder("C:\\work", async () => "code")).rejects.toThrow(/saker\.llc\/download/);
  });
  it("still offers a newer release, and nothing when there is none", async () => {
    vi.stubGlobal("window", { __TAURI__: { core: { invoke: blocked } }, __SAKER_DESKTOP__: { version: "1.3.0" } });
    const release = (tag: string) => vi.stubGlobal("fetch", async () => ({ ok: true, json: async () => ({ tag_name: tag }) }));
    release("v1.4.1");
    expect(await desktopUpdate()).toMatchObject({ available: true, latest: "1.4.1" });
    release("v1.3.0");
    expect(await desktopUpdate()).toBeNull();
  });
  it("compares versions by number", () => {
    expect(isNewer("1.10.0", "1.9.3")).toBe(true);
    expect(isNewer("1.4.0", "1.4.0")).toBe(false);
  });
});
