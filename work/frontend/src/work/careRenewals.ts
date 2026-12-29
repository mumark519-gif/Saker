// Saker Care: when a site's domain registration and HTTPS certificate run out, in plain words for the Care page.
// The server looks these up once a day (RDAP for domains) and warns ahead; this is the line under each site.

export type Renewals = {
  domain?: { name?: string | null; days: number; expires?: string | null; registrar?: string | null; warn: boolean } | null;
  certificate?: { days: number; warn: boolean } | null;
} | null | undefined;

export type RenewalPart = { key: "domain" | "certificate"; text: string; warn: boolean };

function inDays(days: number): string {
  if (days < 0) return `expired ${-days} day${days === -1 ? "" : "s"} ago`;
  if (days === 0) return "expires today";
  if (days === 1) return "expires tomorrow";
  return `expires in ${days} days`;
}

function dateOf(iso?: string | null): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

export function renewalParts(r: Renewals): RenewalPart[] {
  const parts: RenewalPart[] = [];
  if (r?.domain) {
    const { days, warn, registrar } = r.domain;
    const name = r.domain.name || "Domain";
    const until = dateOf(r.domain.expires);
    parts.push(warn
      ? { key: "domain", warn: true, text: `${name} ${inDays(days)}: renew it ${registrar ? `at ${registrar}` : "at your registrar"} and turn on auto-renew` }
      : { key: "domain", warn: false, text: `${name} registered${until ? ` until ${until}` : ` for ${days} more days`}` });
  }
  if (r?.certificate) {
    const { days, warn } = r.certificate;
    parts.push(warn
      ? { key: "certificate", warn: true, text: `Security certificate ${inDays(days)}: renew it at your host` }
      : { key: "certificate", warn: false, text: `Certificate good for ${days} days` });
  }
  return parts;
}
