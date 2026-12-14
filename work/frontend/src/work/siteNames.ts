// Cookies come from ads, analytics and CDNs too; those aren't sites anyone signed in to.
const NOT_SITES = /(^|\.)(3lift|adform|adsrvr|adnxs|doubleclick|googlesyndication|google-analytics|googletagmanager|googleadservices|optimizely|criteo|taboola|outbrain|scorecardresearch|quantserve|rubiconproject|pubmatic|openx|casalemedia|bidswitch|amazon-adsystem|facebook\.net|hotjar|segment|mixpanel|demdex|everesttech|krxd|rlcdn|agkn|tapad|bluekai|exelator|moatads|chartbeat|newrelic|nr-data|sentry|cloudfront|akamaihd|fastly|cdn|yieldmo|sharethrough|teads|smartadserver|lijit|sonobi|indexww|media\.net|zemanta|tiqcdn|cookielaw|onetrust|trustarc|consensu)(\.|$)/i;
const TWO_PART = /\.(co|com|org|net|ac|gov|edu)\.[a-z]{2}$/i;

// An IP address or a one-word host (localhost) is a site on its own; it has no registrable domain to cut down to.
const WHOLE = /^(\d{1,3}\.){3}\d{1,3}$|:|^[^.]+$/;

/** "a1.api.bbc.com" → "bbc.com"; "127.0.0.1" stays whole; ads and analytics are left out. */
export function siteNames(domains: string[]) {
  const out: string[] = [];
  for (const raw of domains) {
    const host = raw.replace(/^\./, "").toLowerCase();
    if (!host || NOT_SITES.test(host)) continue;
    const site = WHOLE.test(host) ? host : host.split(".").slice(TWO_PART.test(host) ? -3 : -2).join(".");
    if (!out.includes(site)) out.push(site);
  }
  return out;
}
