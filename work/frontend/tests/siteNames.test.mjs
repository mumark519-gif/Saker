import test from "node:test";
import assert from "node:assert/strict";
import { siteNames } from "../src/work/siteNames.ts";

test("sign-ins show each site once, by its own name", () => {
  assert.deepEqual(siteNames([".a1.api.bbc.com", "www.bbc.com", "accounts.google.co.uk"]), ["bbc.com", "google.co.uk"]);
});

test("an IP address or localhost is shown whole, not cut to its last two parts", () => {
  assert.deepEqual(siteNames(["127.0.0.1", "192.168.1.20", "localhost"]), ["127.0.0.1", "192.168.1.20", "localhost"]);
});

test("ad, analytics and CDN cookies are left out", () => {
  assert.deepEqual(siteNames([".doubleclick.net", "stats.g.doubleclick.net", "github.com"]), ["github.com"]);
});
