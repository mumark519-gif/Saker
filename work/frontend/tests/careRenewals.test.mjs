import test from "node:test";
import assert from "node:assert/strict";

const { renewalParts } = await import("../src/work/careRenewals.ts");

// Saker Care: a site's domain and certificate dates, and a clear ask when one needs renewing.
test("quiet dates when nothing is close", () => {
  const parts = renewalParts({ domain: { name: "acme.shop", days: 210, expires: "2027-07-28T12:00:00+00:00", warn: false },
                               certificate: { days: 61, warn: false } });
  assert.deepEqual(parts.map(p => p.warn), [false, false]);
  assert.equal(parts[0].text, "acme.shop registered until Jul 28, 2027");
  assert.equal(parts[1].text, "Certificate good for 61 days");
});

test("a close date says what to do and where", () => {
  const parts = renewalParts({ domain: { name: "acme.shop", days: 6, expires: "2027-01-05T00:00:00Z", registrar: "Namecheap", warn: true },
                               certificate: { days: 1, warn: true } });
  assert.equal(parts[0].text, "acme.shop expires in 6 days: renew it at Namecheap and turn on auto-renew");
  assert.equal(parts[1].text, "Security certificate expires tomorrow: renew it at your host");
  assert.ok(parts.every(p => p.warn));
});

test("expired and unknown cases", () => {
  const [domain] = renewalParts({ domain: { name: "acme.shop", days: -3, warn: true } });
  assert.equal(domain.text, "acme.shop expired 3 days ago: renew it at your registrar and turn on auto-renew");
  assert.deepEqual(renewalParts(null), []);
  assert.deepEqual(renewalParts({ domain: null, certificate: { days: 0, warn: true } }).map(p => p.text),
                   ["Security certificate expires today: renew it at your host"]);
  assert.equal(renewalParts({ domain: { name: null, days: 40, expires: "bad", warn: false } })[0].text, "Domain registered for 40 more days");
});
