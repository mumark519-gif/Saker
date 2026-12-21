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

describe("page descriptions", () => {
  afterEach(() => { document.head.innerHTML = ""; });
  const content = (sel: string) => document.head.querySelector(sel)?.getAttribute("content") ?? null;

  it("switches the description and preview tags as people move between pages", () => {
    applySearchMeta("/pricing");
    expect(content('meta[name="description"]')).toMatch(/Pro \$20/);
    expect(content('meta[property="og:title"]')).toBe("Pricing · Saker");
    applySearchMeta("/code");
    expect(content('meta[name="description"]')).toMatch(/pull request/);
    applySearchMeta("/app/agents");
    expect(content('meta[property="og:title"]')).toBe("Saker: the AI that does the work for you");
    expect(document.head.querySelectorAll('meta[name="description"]').length).toBe(1);
  });
});
