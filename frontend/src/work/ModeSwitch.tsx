import { useRef } from "react";
import { BRAND } from "./brand";
import type { WorkMode } from "./api";

const ORDER: WorkMode[] = ["autonomous", "together"];

export default function ModeSwitch({ value, onChange, busy, scope }: {
  value: WorkMode; onChange: (mode: WorkMode) => void; busy?: boolean; scope: "default" | "run";
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const index = ORDER.indexOf(value);
  const onKey = (event: React.KeyboardEvent) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const next = ORDER[(index + (event.key === "ArrowRight" ? 1 : ORDER.length - 1)) % ORDER.length];
    onChange(next);
    refs.current[ORDER.indexOf(next)]?.focus();
  };
  return (
    <div className="fw-mode">
      <div className="fw-mode-track" role="radiogroup"
           aria-label={scope === "run" ? "How Falcon works on this run" : "How Falcon works on new tasks"}
           data-value={value} aria-busy={busy || undefined} onKeyDown={onKey}>
        <span className="fw-mode-thumb" aria-hidden />
        {ORDER.map((mode, i) => (
          <button key={mode} ref={el => { refs.current[i] = el; }} type="button" role="radio"
                  aria-checked={value === mode} aria-label={BRAND.modes[mode].label} tabIndex={value === mode ? 0 : -1}
                  disabled={busy} onClick={() => value !== mode && onChange(mode)}>
            <span className="fw-mode-long" aria-hidden>{BRAND.modes[mode].label}</span>
            <span className="fw-mode-short" aria-hidden>{BRAND.modes[mode].short}</span>
          </button>
        ))}
      </div>
      <p className="fw-mode-scope">{scope === "run" ? "Applies to this run, from the next step" : "Applies to new tasks"}</p>
    </div>
  );
}
