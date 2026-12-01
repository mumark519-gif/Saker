import { useRef } from "react";
import { BRAND } from "./brand";
import type { WorkMode } from "./api";

// One switcher for the whole Saker family, like Chat | Cowork | Code in Claude:
// Work and Cowork are the two ways Saker works on a task; Code opens Saker Code.
type Option = WorkMode | "code";
const ORDER: Option[] = ["autonomous", "together", "code"];
const LABEL: Record<Option, string> = { autonomous: BRAND.modes.autonomous.label, together: BRAND.modes.together.label, code: "Code" };

export default function ModeSwitch({ value, onChange, busy, scope }: {
  value: WorkMode; onChange: (mode: WorkMode) => void; busy?: boolean; scope: "default" | "run";
}) {
  const refs = useRef<(HTMLElement | null)[]>([]);
  const choose = (option: Option) => {
    if (option === "code") window.location.assign(BRAND.codeUrl);
    else if (option !== value) onChange(option);
  };
  const onKey = (event: React.KeyboardEvent) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const index = ORDER.indexOf(value);
    const next = ORDER[(index + (event.key === "ArrowRight" ? 1 : ORDER.length - 1)) % ORDER.length];
    refs.current[ORDER.indexOf(next)]?.focus();
    if (next !== "code") choose(next);
  };
  return (
    <div className="fw-mode">
      <div className="fw-mode-track" role="radiogroup" data-value={value} aria-busy={busy || undefined} onKeyDown={onKey}
           aria-label={scope === "run" ? `How ${BRAND.ai} works on this run` : `How ${BRAND.ai} works on new tasks`}>
        <span className="fw-mode-thumb" aria-hidden />
        {ORDER.map((option, i) => option === "code" ? (
          <a key={option} ref={el => { refs.current[i] = el; }} href={BRAND.codeUrl} className="fw-mode-code"
             title={`Open ${BRAND.codeName}`}>{LABEL[option]}</a>
        ) : (
          <button key={option} ref={el => { refs.current[i] = el; }} type="button" role="radio"
                  aria-checked={value === option} tabIndex={value === option ? 0 : -1}
                  disabled={busy} onClick={() => choose(option)}>{LABEL[option]}</button>
        ))}
      </div>
      <p className="fw-mode-scope">{scope === "run" ? "Applies to this run, from the next step" : BRAND.modes[value].explain.split(".")[0] + "."}</p>
    </div>
  );
}
