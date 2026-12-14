import { afterEach, describe, expect, it } from "vitest";
import { applySearchMeta, searchMeta } from "./pageTitle";

const canonical = () => document.head.querySelector('link[rel="canonical"]')?.getAttribute("href") ?? null;
const ogUrl = () => document.head.querySelector('meta[property="og:url"]')?.getAttribute("content") ?? null;
const robots = () => document.head.querySelector('meta[name="robots"]')?.getAttribute("content") ?? null;

describe("search tags", () => {
  afterEach(() => { document.head.innerHTML = ""; });

  it("gives each public page its own canonical address on saker.llc", () => {
    expect(searchMeta("/")).toEqual({ canonical: "https://saker.llc/", noindex: false });
    expect(searchMeta("/pricing")).toEqual({ canonical: "https://saker.llc/pricing", noindex: false });
    expect(searchMeta("/pricing/")).toEqual({ canonical: "https://saker.llc/pricing", noindex: false });
    expect(searchMeta("/refunds").canonical).toBe("https://saker.llc/refunds");
  });

  it("keeps sign-in, checkout, shared chats, the app and missing pages out of search", () => {
    for (const path of ["/login", "/signup", "/checkout", "/share/abc", "/app/agents", "/no-such-page"]) {
      expect(searchMeta(path)).toEqual({ canonical: null, noindex: true });
    }
  });

  it("updates the head tags as the page changes", () => {
    applySearchMeta("/pricing");
    expect(canonical()).toBe("https://saker.llc/pricing");
    expect(ogUrl()).toBe("https://saker.llc/pricing");
    expect(robots()).toBeNull();

    applySearchMeta("/no-such-page");
    expect(canonical()).toBeNull();
    expect(ogUrl()).toBeNull();
    expect(robots()).toBe("noindex");

    applySearchMeta("/");
    expect(canonical()).toBe("https://saker.llc/");
    expect(robots()).toBeNull();
    expect(document.head.querySelectorAll('link[rel="canonical"]').length).toBe(1);
  });
});
