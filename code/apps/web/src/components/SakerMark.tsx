// The Saker mark: two interlocking halves that make an S. Gold on any background.
export function SakerMark({ size = 22, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="5.5 5.5 21 21" aria-hidden className={className ? `saker-mark ${className}` : "saker-mark"}>
      <g fill="var(--saker-accent, #20b486)">
        <path d="M16 6.5A9.5 9.5 0 0 0 6.5 16h4.7a4.8 4.8 0 0 1 4.8-4.8h9.5V6.5z" />
        <path d="M16 25.5A9.5 9.5 0 0 0 25.5 16h-4.7a4.8 4.8 0 0 1-4.8 4.8H6.5v4.7z" />
      </g>
    </svg>
  );
}

// The app-icon form: the mark on a dark rounded tile.
export function SakerTile({ size = 28 }: { size?: number }) {
  return (
    <span className="saker-tile" style={{ width: size, height: size, borderRadius: size * 0.25, display: "inline-grid", placeItems: "center", background: "#1f1e1d", flex: "none" }}>
      <SakerMark size={Math.round(size * 0.62)} />
    </span>
  );
}

export default SakerMark;
