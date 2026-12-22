// Google refuses to sign anyone in inside an app's built-in browser (Instagram, Facebook, TikTok and other
// "web views"): the person taps Continue with Google and gets Google's "disallowed_useragent" error page instead.
// Most visitors from social posts and ads arrive in exactly those browsers, so the sign-in screen spots them and
// offers to open Saker in the phone's real browser, or to continue with email, which works everywhere.

const APPS: Array<[RegExp, string]> = [
  [/Instagram/i, "Instagram"],
  [/FBAN|FBAV|FB_IAB|FB4A|FBIOS|MessengerForiOS|Messenger/, "Facebook"],
  [/musical_ly|TikTok|BytedanceWebview/i, "TikTok"],
  [/LinkedInApp/i, "LinkedIn"],
  [/Snapchat/i, "Snapchat"],
  [/Twitter/i, "X"],
  [/\bLine\//, "LINE"],
  [/MicroMessenger/i, "WeChat"],
  [/Pinterest/i, "Pinterest"],
];

/** The app whose built-in browser this is ("this app" for an unnamed one), or null in a real browser. */
export function inAppBrowser(ua: string): string | null {
  if (!ua) return null;
  for (const [pattern, name] of APPS) if (pattern.test(ua)) return name;
  // Android's embedded browser marks itself with "; wv)".
  if (/Android/.test(ua) && /; wv\)/.test(ua)) return "this app";
  // On iPhone and iPad, every real browser (Safari, Chrome, Firefox, Edge) says "Safari"; an app's built-in one doesn't.
  if (/iPhone|iPod|iPad/.test(ua) && /AppleWebKit/.test(ua) && !/Safari\//.test(ua)) return "this app";
  return null;
}

/** On Android, a link that opens this same page in Chrome. Null elsewhere. */
export function openInChromeLink(ua: string, href: string): string | null {
  if (!/Android/.test(ua)) return null;
  let url: URL;
  try { url = new URL(href); } catch { return null; }
  if (url.protocol !== "https:") return null;
  // The part after "#" can't ride along inside an intent link, so Chrome opens the page itself.
  const target = `${url.host}${url.pathname}${url.search}`;
  return `intent://${target}#Intent;scheme=https;package=com.android.chrome;S.browser_fallback_url=${encodeURIComponent(`https://${target}`)};end`;
}
