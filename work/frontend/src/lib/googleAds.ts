// Google Ads measurement for saker.llc.
//
// Loads Google's tag (gtag.js) on the public marketing site and on the Saker Work sign-in screen, and
// counts one conversion when someone creates an account, so ad campaigns can see their sign-ups.
// Nothing loads in development, in the desktop app, on self-hosted copies, for signed-in pages, or
// for people whose browser asks sites not to track them (Global Privacy Control or Do Not Track).
// In the EEA, the UK and Switzerland, ad cookies stay off (Google Consent Mode defaults to denied).
//
// The same file lives in work/frontend/src/lib and code/apps/web/src/lib. Keep the two identical.

type Env = Record<string, string | boolean | undefined>;
const env: Env = ((import.meta as unknown as { env?: Env }).env) ?? {};

/** The Google Ads account's tag. Set VITE_GOOGLE_ADS_ID to change it, or to "off" to turn the tag off. */
export const GOOGLE_ADS_TAG_ID = String(env.VITE_GOOGLE_ADS_ID || "AW-18623294036");
/** The conversion action that counts sign-ups. Empty means the tag loads but no sign-up is sent. */
export const SIGNUP_CONVERSION_LABEL = String(env.VITE_GOOGLE_ADS_SIGNUP_LABEL || "");

/** Only Saker's own public sites load the tag (not code.saker.llc, the desktop app or a self-hosted copy). */
export const TAG_HOSTS = ["saker.llc", "www.saker.llc", "work.saker.llc"];

/** Where ad cookies stay off until someone agrees: the EEA, the UK and Switzerland. */
export const CONSENT_DENIED_REGIONS = [
  "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU",
  "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "IS", "LI", "NO", "GB", "CH",
];

const TAG_ID = /^AW-\d{6,15}$/;
const LABEL = /^[A-Za-z0-9_-]{6,64}$/;

export type TagContext = {
  prod: boolean;
  hostname: string;
  tagId: string;
  globalPrivacyControl?: boolean;
  doNotTrack?: string | null;
};

/** Whether this page may load Google's tag. */
export function shouldLoadTag(ctx: TagContext): boolean {
  if (!ctx.prod || !TAG_ID.test(ctx.tagId)) return false;
  if (!TAG_HOSTS.includes(ctx.hostname.toLowerCase())) return false;
  if (ctx.globalPrivacyControl === true || ctx.doNotTrack === "1") return false;
  return true;
}

/** The send_to value for the sign-up conversion, or null when it isn't set up. */
export function signupTarget(tagId: string, label: string): string | null {
  if (!TAG_ID.test(tagId) || !LABEL.test(label)) return null;
  return `${tagId}/${label}`;
}

type Gtag = (...args: unknown[]) => void;
type AdsWindow = {
  location: { hostname: string };
  navigator: { globalPrivacyControl?: boolean; doNotTrack?: string | null };
  document: Document;
  dataLayer?: unknown[];
  gtag?: Gtag;
  __sakerAdsTag?: boolean;
};

function currentContext(win: AdsWindow): TagContext {
  return {
    prod: Boolean(env.PROD),
    hostname: win.location.hostname,
    tagId: GOOGLE_ADS_TAG_ID,
    globalPrivacyControl: win.navigator.globalPrivacyControl,
    doNotTrack: win.navigator.doNotTrack,
  };
}

/**
 * Loads Google's tag once. Returns true when the tag is (or already was) loaded.
 * `ctx` is for tests; pages use the defaults.
 */
export function loadGoogleAds(win: AdsWindow = window as unknown as AdsWindow, ctx: TagContext = currentContext(win)): boolean {
  if (win.__sakerAdsTag) return true;
  if (!shouldLoadTag(ctx)) return false;
  win.__sakerAdsTag = true;
  const dataLayer = (win.dataLayer = win.dataLayer || []);
  // gtag.js reads the `arguments` object itself, as in Google's own snippet.
  win.gtag = function gtag() {
    // eslint-disable-next-line prefer-rest-params
    dataLayer.push(arguments);
  };
  const off = { ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied", analytics_storage: "denied" };
  win.gtag("consent", "default", { ...off, region: CONSENT_DENIED_REGIONS });
  win.gtag("consent", "default", { ad_storage: "granted", ad_user_data: "granted", ad_personalization: "granted", analytics_storage: "denied" });
  win.gtag("js", new Date());
  win.gtag("config", ctx.tagId);
  const script = win.document.createElement("script");
  script.async = true;
  script.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(ctx.tagId)}`;
  win.document.head.appendChild(script);
  return true;
}

/**
 * Counts one sign-up conversion. Call it once, right after an account is created.
 * Resolves true once Google's tag has taken the conversion (or after `waitMs`, so a page can wait
 * before it moves on without ever getting stuck), and false when nothing was sent.
 */
export function trackSignUp(
  win: AdsWindow = window as unknown as AdsWindow,
  ctx: TagContext = currentContext(win),
  label: string = SIGNUP_CONVERSION_LABEL,
  waitMs = 1500,
): Promise<boolean> {
  const target = signupTarget(ctx.tagId, label);
  if (!target || !loadGoogleAds(win, ctx) || !win.gtag) return Promise.resolve(false);
  const gtag = win.gtag;
  return new Promise((resolve) => {
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      resolve(true);
    };
    gtag("event", "conversion", { send_to: target, event_callback: finish, event_timeout: waitMs });
    // gtag.js may be blocked or still loading; never hold the page longer than waitMs.
    globalThis.setTimeout(finish, waitMs);
  });
}
