import { useId } from "react";

const TOP = "M16 6.5A9.5 9.5 0 0 0 6.5 16h4.7a4.8 4.8 0 0 1 4.8-4.8h9.5V6.5z";
const BOTTOM = "M16 25.5A9.5 9.5 0 0 0 25.5 16h-4.7a4.8 4.8 0 0 1-4.8 4.8H6.5v4.7z";

// Saker's logo: the cream S on its green tile. Same drawing as brand/build.py; small sizes crop closer so the S stays clear.
export function SakerMark({ size = 22, className }: { size?: number; className?: string }) {
  const id = `saker${useId().replace(/\W/g, "")}`;
  const inset = size <= 24 ? 3 : 0;
  const box = 32 - inset * 2;
  return (
    <svg width={size} height={size} viewBox={`${inset} ${inset} ${box} ${box}`} aria-hidden className={className ? `saker-mark ${className}` : "saker-mark"}>
      <defs>
        <radialGradient id={id} gradientUnits="userSpaceOnUse" cx="13.8" cy="12.8" r="27.7">
          <stop stopColor="#35af88" /><stop offset=".28" stopColor="#2fa982" /><stop offset=".58" stopColor="#259f78" /><stop offset="1" stopColor="#1e9871" />
        </radialGradient>
      </defs>
      <rect x={inset} y={inset} width={box} height={box} rx={box / 4} fill={`url(#${id})`} />
      <g fill="#f8f7ec"><path d={TOP} /><path d={BOTTOM} /></g>
    </svg>
  );
}

// Just the S in green, with no tile: the turning "Thinking…" sign.
export function SakerGlyph({ size = 16, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="5.5 5.5 21 21" aria-hidden className={className}>
      <g fill="var(--saker-accent, #20b486)"><path d={TOP} /><path d={BOTTOM} /></g>
    </svg>
  );
}

export default SakerMark;
