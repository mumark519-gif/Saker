import { describe, expect, it } from "vitest";
import shell from "../../index.html?raw";
import sitemap from "../../public/sitemap.xml?raw";
import { PUBLIC_PAGES, renderPageShell } from "./siteMeta";

describe("public page shells", () => {
  it("gives a shared /pricing link its own title, description, address and preview", () => {
    const html = renderPageShell(shell, "/pricing");
    expect(html).toContain("<title>Pricing · Saker</title>");
    expect(html).toContain(`<meta name="description" content="${PUBLIC_PAGES["/pricing"].description}" />`);
    expect(html).toContain('<meta property="og:title" content="Pricing · Saker" />');
    expect(html).toContain('<link rel="canonical" href="https://saker.llc/pricing" />');
    expect(html).toContain('<meta property="og:url" content="https://saker.llc/pricing" />');
    expect(html.match(/<title>/g)).toHaveLength(1);
    expect(html.match(/name="description"/g)).toHaveLength(1);
  });

  it("shows people and crawlers without JavaScript the page itself, with links to the rest of the site", () => {
    const html = renderPageShell(shell, "/work");
    const fallback = html.match(/<noscript>([\s\S]*?)<\/noscript>/)![1];
    expect(fallback).toContain("<h1>Give Saker the whole task.</h1>");
    expect(fallback).toContain('<a href="/pricing">Pricing</a>');
    expect(fallback).not.toContain('href="/work"');
    expect(html).toContain('<div id="root"></div>');
  });

  it("leaves the home shell without a canonical, because it's also what unknown pages and the app get", () => {
    const html = renderPageShell(shell, "/");
    expect(html).not.toContain('rel="canonical"');
    expect(html).toContain("<h1>Hand it off. Get it done.</h1>");
  });

  it("escapes text and keeps descriptions a sensible length", () => {
    for (const [path, page] of Object.entries(PUBLIC_PAGES)) {
      expect(page.description.length, path).toBeLessThanOrEqual(170);
      expect(page.description.length, path).toBeGreaterThan(30);
      expect(renderPageShell(shell, path)).not.toMatch(/content="[^"]*<[^"]*"/);
    }
  });

  it("lists every page in the sitemap", () => {
    for (const path of Object.keys(PUBLIC_PAGES)) {
      expect(sitemap, path).toContain(`<loc>https://saker.llc${path}</loc>`);
    }
  });
});
