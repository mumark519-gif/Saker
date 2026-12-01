import { useRef } from "react";
import { BRAND } from "./brand";
import type { WorkMode } from "./api";

// Work and Cowork: the two ways Saker works on a task. Lives at the top center.
const ORDER: WorkMode[] = ["autonomous", "together"];

export default function ModeSwitch({ value, onChange, busy, scope }: {
  value: WorkMode; onChange: (mode: WorkMode) => void; busy?: boolean; scope: "default" | "run";
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (event: React.KeyboardEvent) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const next = ORDER[(ORDER.indexOf(value) + 1) % ORDER.length];
    onChange(next);
    refs.current[ORDER.indexOf(next)]?.focus();
  };
  return (
    <div className="fw-mode">
      <div className="fw-mode-track" role="radiogroup" data-value={value} aria-busy={busy || undefined} onKeyDown={onKey}
           aria-label={scope === "run" ? `How ${BRAND.ai} works on this run` : `How ${BRAND.ai} works on new tasks`}>
        <span className="fw-mode-thumb" aria-hidden />
        {ORDER.map((mode, i) => (
          <button key={mode} ref={el => { refs.current[i] = el; }} type="button" role="radio"
                  aria-checked={value === mode} tabIndex={value === mode ? 0 : -1}
                  disabled={busy} onClick={() => value !== mode && onChange(mode)}
                  title={BRAND.modes[mode].explain}>{BRAND.modes[mode].label}</button>
        ))}
      </div>
      <p className="fw-mode-scope">{scope === "run" ? "Applies to this run, from the next step" : BRAND.modes[value].explain.split(".")[0] + "."}</p>
    </div>
  );
}
