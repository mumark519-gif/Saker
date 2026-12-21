import { describe, expect, it } from "vitest";
import { GOOGLE_ADS_TAG_ID, loadGoogleAds, shouldLoadTag } from "./googleAds";

const live = { prod: true, hostname: "saker.llc", tagId: "AW-18623294036" };

describe("Google Ads tag", () => {
  it("is Saker's Google Ads account", () => {
    expect(GOOGLE_ADS_TAG_ID).toBe("AW-18623294036");
  });

  it("loads on the marketing site but not in Saker Code or locally", () => {
    expect(shouldLoadTag(live)).toBe(true);
    expect(shouldLoadTag({ ...live, hostname: "www.saker.llc" })).toBe(true);
    expect(shouldLoadTag({ ...live, hostname: "code.saker.llc" })).toBe(false);
    expect(shouldLoadTag({ ...live, hostname: "localhost" })).toBe(false);
    expect(shouldLoadTag({ ...live, prod: false })).toBe(false);
    expect(shouldLoadTag({ ...live, globalPrivacyControl: true })).toBe(false);
  });

  it("does nothing in tests and development", () => {
    expect(loadGoogleAds()).toBe(false);
    expect(document.querySelector('script[src*="googletagmanager"]')).toBeNull();
  });
});
