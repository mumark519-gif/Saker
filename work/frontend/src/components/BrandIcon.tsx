import {
  siAirtable, siAsana, siClaude, siGithub, siGmail, siGoogle, siGooglecalendar, siGoogledrive, siGooglegemini,
  siJira, siLinear, siNotion, siSentry, siStripe,
  siBox, siBuildkite, siCalendly, siClickup, siCloudflare, siCloudinary, siFigma, siHuggingface, siIntercom, siMiro,
  siNeon, siNetlify, siPaypal, siPrisma, siRailway, siShopify, siSquare, siStackoverflow, siSupabase, siTodoist,
  siVercel, siWebflow, siWix, siZoom,
} from "simple-icons";
import { Sparkles } from "lucide-react";

// Brand icons for model providers and connected apps. Where a brand ships no
// public icon, a neutral letter tile stands in.
type Glyph = { path: string; hex: string };
const GLYPHS: Record<string, Glyph> = {
  anthropic: siClaude, gemini: siGooglegemini, gmail: siGmail, drive: siGoogledrive, calendar: siGooglecalendar,
  google: siGoogle, notion: siNotion, github: siGithub, linear: siLinear, jira: siJira, asana: siAsana,
  airtable: siAirtable, sentry: siSentry, stripe: siStripe,
  box: siBox, buildkite: siBuildkite, calendly: siCalendly, clickup: siClickup, cloudflare: siCloudflare,
  cloudinary: siCloudinary, figma: siFigma, huggingface: siHuggingface, intercom: siIntercom, miro: siMiro, neon: siNeon,
  netlify: siNetlify, paypal: siPaypal, prisma: siPrisma, railway: siRailway, shopify: siShopify, square: siSquare,
  stackoverflow: siStackoverflow, supabase: siSupabase, todoist: siTodoist, vercel: siVercel, webflow: siWebflow,
  wix: siWix, zoom: siZoom,
};
const LETTERS: Record<string, string> = { openai: "O", xai: "x", slack: "S" };
// Marks that are black (or nearly) need to follow the text colour to stay visible in dark mode.
const INK = new Set(["notion", "github", "sentry", "vercel", "railway", "netlify", "square", "prisma", "miro"]);

export function hasBrand(brand: string) { return brand in GLYPHS; }

export default function BrandIcon({ brand, size = 18, title }: { brand: string; size?: number; title?: string }) {
  if (brand === "auto") return <Sparkles size={size} className="sk-brand-auto" aria-label={title} aria-hidden={title ? undefined : true} />;
  const glyph = GLYPHS[brand];
  if (!glyph) {
    return (
      <span className="sk-brand-letter" style={{ width: size, height: size, fontSize: Math.round(size * 0.58) }} role={title ? "img" : undefined}
            aria-label={title} aria-hidden={title ? undefined : true}>
        {LETTERS[brand] ?? brand.slice(0, 1).toUpperCase()}
      </span>
    );
  }
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" role={title ? "img" : undefined} aria-label={title} aria-hidden={title ? undefined : true}
         className="sk-brand-icon" style={INK.has(brand) ? undefined : { color: `#${glyph.hex}` }} data-ink={INK.has(brand) || undefined}>
      <path d={glyph.path} fill="currentColor" />
    </svg>
  );
}
