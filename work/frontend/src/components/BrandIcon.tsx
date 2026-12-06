import { siClaude, siGithub, siGmail, siGooglecalendar, siGoogledrive, siGooglegemini, siJira, siLinear, siNotion } from "simple-icons";

// Brand icons for model providers and connected apps. Where a brand ships no
// public icon, a neutral letter tile stands in.
type Glyph = { path: string; hex: string };
const GLYPHS: Record<string, Glyph> = {
  anthropic: siClaude, gemini: siGooglegemini, gmail: siGmail, drive: siGoogledrive,
  calendar: siGooglecalendar, notion: siNotion, github: siGithub, linear: siLinear, jira: siJira,
};
const LETTERS: Record<string, string> = { openai: "O", xai: "x", slack: "S", google: "G" };
// Marks that are black need to flip in dark mode to stay visible.
const INK = new Set(["notion", "github"]);

export default function BrandIcon({ brand, size = 18, title }: { brand: string; size?: number; title?: string }) {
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
