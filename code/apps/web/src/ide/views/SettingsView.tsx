import { Link } from "react-router-dom";
import { ExternalLink, FileText, Palette } from "lucide-react";
import type { ColorThemeOption } from "../monacoThemes";
import type { IdePrefs } from "../useIdePrefs";

type Model = { id: string; configured: boolean; name: string };

function Toggle({ label, hint, checked, onChange }: { label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="kset-row">
      <span><strong>{label}</strong>{hint && <small>{hint}</small>}</span>
      <span className="kswitch"><input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} /><span /></span>
    </label>
  );
}

export default function SettingsView({ prefs, update, reset, themes, models, modelId, onModel, onOpenRules, onBrowseThemes }: {
  prefs: IdePrefs; update: (p: Partial<IdePrefs>) => void; reset: () => void; themes: ColorThemeOption[];
  models: Model[]; modelId: string; onModel: (id: string) => void; onOpenRules: () => void; onBrowseThemes: () => void;
}) {
  return (
    <div className="kset">
      <section>
        <h4>Appearance</h4>
        <div className="kset-themes" role="radiogroup" aria-label="Colour theme">
          {[{ id: "auto", label: "Match Saker", type: "dark" as const, monaco: "", builtin: true }, ...themes].map((t) => (
            <button key={t.id} type="button" role="radio" aria-checked={prefs.colorTheme === t.id} className="kset-theme"
                    onClick={() => update({ colorTheme: t.id })}>
              <span className="kset-swatch" data-theme-id={t.id}
                    style={t.css ? { background: `linear-gradient(135deg, ${t.css["--bg"]} 55%, ${t.css["--accent"]} 55%)` } : undefined} />
              <span>{t.label}</span>
            </button>
          ))}
        </div>
        <button type="button" className="ksc-link" onClick={onBrowseThemes}><Palette size={12} />Get more themes</button>
      </section>

      <section>
        <h4>Editor</h4>
        <label className="kset-row">
          <span><strong>Font size</strong></span>
          <span className="kset-stepper">
            <button type="button" aria-label="Smaller" onClick={() => update({ fontSize: Math.max(10, prefs.fontSize - 1) })}>−</button>
            <output>{prefs.fontSize}</output>
            <button type="button" aria-label="Larger" onClick={() => update({ fontSize: Math.min(24, prefs.fontSize + 1) })}>+</button>
          </span>
        </label>
        <label className="kset-row">
          <span><strong>Tab size</strong></span>
          <select value={prefs.tabSize} onChange={(e) => update({ tabSize: Number(e.target.value) })}>
            {[2, 4, 8].map((n) => <option key={n} value={n}>{n} spaces</option>)}
          </select>
        </label>
        <Toggle label="Wrap long lines" checked={prefs.wordWrap} onChange={(v) => update({ wordWrap: v })} />
        <Toggle label="Minimap" checked={prefs.minimap} onChange={(v) => update({ minimap: v })} />
        <Toggle label="Font ligatures" checked={prefs.ligatures} onChange={(v) => update({ ligatures: v })} />
        <Toggle label="Format on save" hint="Uses the language's formatter" checked={prefs.formatOnSave} onChange={(v) => update({ formatOnSave: v })} />
        <Toggle label="Save automatically" hint="A second after you stop typing" checked={prefs.autoSave} onChange={(v) => update({ autoSave: v })} />
      </section>

      <section>
        <h4>AI</h4>
        <Toggle label="Suggestions as you type" hint="Press Tab to accept" checked={prefs.inlineSuggestions} onChange={(v) => update({ inlineSuggestions: v })} />
        <label className="kset-row kset-col">
          <span><strong>Model</strong></span>
          <select value={modelId} onChange={(e) => onModel(e.target.value)}>
            {models.map((m) => <option key={m.id} value={m.id} disabled={!m.configured}>{m.name}{m.configured ? "" : " (unavailable)"}</option>)}
          </select>
        </label>
        <button type="button" className="kset-link" onClick={onOpenRules}><FileText size={13} /><span><strong>Project rules</strong><small>Teach the agent how this project works</small></span></button>
      </section>

      <section>
        <h4>Account</h4>
        <Link className="kset-link" to="/app/settings/models"><ExternalLink size={13} /><span><strong>Models and your own keys</strong></span></Link>
        <Link className="kset-link" to="/app/settings"><ExternalLink size={13} /><span><strong>All settings</strong></span></Link>
        <button type="button" className="ksc-link kset-reset" onClick={reset}>Reset editor settings</button>
      </section>
    </div>
  );
}
