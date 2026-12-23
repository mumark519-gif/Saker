import { afterEach, describe, expect, it, vi } from "vitest";
import { latestRelease } from "./releases";

describe("where the installers are", () => {
  afterEach(() => vi.unstubAllGlobals());
  const serve = (byRepo: Record<string, string>) => vi.stubGlobal("fetch", async (url: string) => {
    const tag = Object.entries(byRepo).find(([repo]) => url.includes(`/repos/${repo}/`))?.[1];
    return { ok: !!tag, json: async () => (tag ? { tag_name: tag } : { message: "Not Found" }) };
  });
  it("uses the first repository with a release, and the next one until then", async () => {
    serve({ "a/new": "v2.0.0", "a/old": "v1.0.0" });
    expect((await latestRelease(["a/new", "a/old"]))?.tag_name).toBe("v2.0.0");
    serve({ "a/old": "v1.0.0" });
    expect((await latestRelease(["a/new", "a/old"]))?.tag_name).toBe("v1.0.0");
    serve({});
    expect(await latestRelease(["a/new", "a/old"])).toBeNull();
  });
});
