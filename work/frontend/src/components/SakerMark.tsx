import { useId } from "react";

// The Saker mark: a saker falcon's head with its hooked beak and the dark
// "tear" stripe under the eye. Gold on any background; the eye is cut out.
export function SakerMark({ size = 22, className }: { size?: number; className?: string }) {
  const mask = `saker-${useId().replace(/:/g, "")}`;
  return (
    <svg width={size} height={size} viewBox="5.5 5 25 25" aria-hidden className={className ? `saker-mark ${className}` : "saker-mark"}>
      <defs>
        <mask id={mask}>
          <rect x="0" y="0" width="32" height="32" fill="#fff" />
          <circle cx="21.2" cy="11.4" r="1.7" fill="#000" />
          <path fill="#000" d="M20 12.3C19.9 14.6 19.4 16.4 18.4 17.8C18.1 18.3 18.6 18.7 19 18.3C20.6 16.8 21.6 14.8 22 12.6Z" />
        </mask>
      </defs>
      <path fill="var(--saker-gold, #f0b323)" mask={`url(#${mask})`}
            d="M8 28C6.8 19.5 8.6 11.4 14.6 8.3C17.4 6.9 21.6 7 24.2 8.6C25.6 9.4 26.6 10.2 27.6 11.2C29.4 12.9 29.6 15.6 28.1 17.6C27.8 18 27.3 17.9 27.3 17.4C27.3 16.2 26.6 15.3 25.4 15.2L24.2 15.2C22.6 17.6 19.6 18.9 17.8 21.4C16.8 23.2 16.4 25.6 16.4 28Z" />
    </svg>
  );
}

// The app-icon form: the mark on a dark rounded tile.
export function SakerTile({ size = 28 }: { size?: number }) {
  return (
    <span className="saker-tile" style={{ width: size, height: size, borderRadius: size * 0.25, display: "inline-grid", placeItems: "center", background: "#1f1e1d", flex: "none" }}>
      <SakerMark size={Math.round(size * 0.78)} />
    </span>
  );
}

export default SakerMark;
