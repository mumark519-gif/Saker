import { Link } from "react-router-dom";
import { useState } from "react";
import { ExternalLink, FileText, Import, Keyboard, Palette, Search } from "lucide-react";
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

function Pick<T extends string | number>({ label, hint, value, options, onChange }: { label: string; hint?: string; value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <label className="kset-row"><span><strong>{label}</strong>{hint && <small>{hint}</small>}</span>
      <select value={value} onChange={(e) => onChange((typeof value === "number" ? Number(e.target.value) : e.target.value) as T)}>{options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
  );
}
function Text({ label, hint, value, placeholder, onChange }: { label: string; hint?: string; value: string; placeholder: string; onChange: (v: string) => void }) {
  return <label className="kset-row kset-col"><span><strong>{label}</strong>{hint && <small>{hint}</small>}</span><input value={value} placeholder={placeholder} spellCheck={false} onChange={(e) => onChange(e.target.value)} /></label>;
}

export default function SettingsView({ prefs, update, reset, themes, models, modelId, onModel, onOpenRules, onBrowseThemes, onShortcuts, onImport, fromProject }: {
  prefs: IdePrefs; update: (p: Partial<IdePrefs>) => void; reset: () => void; themes: ColorThemeOption[];
  models: Model[]; modelId: string; onModel: (id: string) => void; onOpenRules: () => void; onBrowseThemes: () => void;
  onShortcuts: () => void; onImport: () => void; fromProject: string[];
}) {
  const [q, setQ] = useState("");
  const on = <K extends keyof IdePrefs>(k: K) => (v: IdePrefs[K]) => update({ [k]: v } as Partial<IdePrefs>);
  const sections: { title: string; rows: [string, React.ReactNode][] }[] = [
    { title: "Editor", rows: [
      ["font size", <label key="fs" className="kset-row"><span><strong>Font size</strong></span><span className="kset-stepper">
        <button type="button" aria-label="Smaller" onClick={() => update({ fontSize: Math.max(8, prefs.fontSize - 1) })}>−</button><output>{prefs.fontSize}</output>
        <button type="button" aria-label="Larger" onClick={() => update({ fontSize: Math.min(32, prefs.fontSize + 1) })}>+</button></span></label>],
      ["font family typeface", <Text key="ff" label="Font" hint="Any font installed on this computer" value={prefs.fontFamily} placeholder="JetBrains Mono" onChange={on("fontFamily")} />],
      ["tab size indent spaces", <Pick key="ts" label="Tab size" value={prefs.tabSize} options={[[2, "2"], [3, "3"], [4, "4"], [8, "8"]]} onChange={on("tabSize")} />],
      ["indent tabs spaces", <Pick key="is" label="Indent with" hint="Files that already have a style keep it" value={prefs.insertSpaces ? "s" : "t"} options={[["s", "Spaces"], ["t", "Tabs"]]} onChange={(v) => update({ insertSpaces: v === "s" })} />],
      ["wrap long lines", <Toggle key="ww" label="Wrap long lines" checked={prefs.wordWrap} onChange={on("wordWrap")} />],
      ["line numbers relative", <Pick key="ln" label="Line numbers" value={prefs.lineNumbers} options={[["on", "On"], ["relative", "Relative"], ["off", "Off"]]} onChange={on("lineNumbers")} />],
      ["cursor style block line", <Pick key="cs" label="Cursor" value={prefs.cursorStyle} options={[["line", "Line"], ["block", "Block"], ["underline", "Underline"]]} onChange={on("cursorStyle")} />],
      ["whitespace dots", <Pick key="wh" label="Show spaces and tabs" value={prefs.whitespace} options={[["none", "Never"], ["selection", "In a selection"], ["all", "Always"]]} onChange={on("whitespace")} />],
      ["rulers column 80", <Text key="ru" label="Rulers" hint="Vertical lines at these columns" value={prefs.rulers} placeholder="80, 120" onChange={on("rulers")} />],
      ["minimap overview", <Toggle key="mm" label="Minimap" checked={prefs.minimap} onChange={on("minimap")} />],
      ["sticky scroll headers", <Toggle key="ss" label="Sticky scroll" hint="Keeps the function you're in at the top" checked={prefs.stickyScroll} onChange={on("stickyScroll")} />],
      ["bracket colors pairs", <Toggle key="bc" label="Coloured brackets" checked={prefs.bracketColors} onChange={on("bracketColors")} />],
      ["ligatures", <Toggle key="li" label="Font ligatures" checked={prefs.ligatures} onChange={on("ligatures")} />],
      ["error lens inline problems", <Toggle key="el" label="Show problems in the line" hint="At the end of the line they're on" checked={prefs.errorLens} onChange={on("errorLens")} />],
      ["git blame author", <Toggle key="bl" label="Show who changed a line" hint="After the line your cursor is on" checked={prefs.blame} onChange={on("blame")} />],
    ] },
    { title: "Saving", rows: [
      ["format on save prettier", <Toggle key="fo" label="Format on save" hint="Prettier, or the language's own formatter" checked={prefs.formatOnSave} onChange={on("formatOnSave")} />],
      ["autosave save automatically", <Toggle key="as" label="Save automatically" hint="A second after you stop typing" checked={prefs.autoSave} onChange={on("autoSave")} />],
      ["trailing whitespace trim", <Toggle key="tr" label="Remove spaces at line ends" checked={prefs.trimOnSave} onChange={on("trimOnSave")} />],
      ["final newline", <Toggle key="fn" label="End files with a new line" checked={prefs.finalNewline} onChange={on("finalNewline")} />],
    ] },
    { title: "Keyboard", rows: [
      ["vim keys keyboard", <Pick key="ke" label="Typing" value={prefs.keys} options={[["standard", "Standard"], ["vim", "Vim"]]} onChange={on("keys")} />],
      ["shortcuts keybindings", <button key="sh" type="button" className="kset-link" onClick={onShortcuts}><Keyboard size={13} /><span><strong>Keyboard shortcuts</strong><small>See and change every one</small></span></button>],
      ["import vs code cursor settings", <button key="im" type="button" className="kset-link" onClick={onImport}><Import size={13} /><span><strong>Import from VS Code or Cursor</strong><small>Your settings.json or keybindings.json</small></span></button>],
    ] },
    { title: "AI", rows: [
      ["suggestions autocomplete tab", <Toggle key="su" label="Suggestions as you type" hint="Press Tab to accept" checked={prefs.inlineSuggestions} onChange={on("inlineSuggestions")} />],
      ["model", <label key="mo" className="kset-row kset-col"><span><strong>Model</strong><small>For the agent and Edit with AI. Suggestions always use a fast one.</small></span>
        <select value={modelId} onChange={(e) => onModel(e.target.value)}><option value="auto">Auto</option>{models.map((m) => <option key={m.id} value={m.id} disabled={!m.configured}>{m.name}{m.configured ? "" : " (unavailable)"}</option>)}</select></label>],
      ["project rules", <button key="pr" type="button" className="kset-link" onClick={onOpenRules}><FileText size={13} /><span><strong>Project rules</strong><small>Teach the agent how this project works</small></span></button>],
    ] },
    { title: "Account", rows: [
      ["models api keys", <Link key="mk" className="kset-link" to="/app/settings/models"><ExternalLink size={13} /><span><strong>Models and your own keys</strong></span></Link>],
      ["all settings account", <Link key="al" className="kset-link" to="/app/settings"><ExternalLink size={13} /><span><strong>All settings</strong></span></Link>],
    ] },
  ];
  const words = q.trim().toLowerCase();
  const shown = sections.map((s) => ({ ...s, rows: s.rows.filter(([k]) => !words || k.includes(words)) })).filter((s) => s.rows.length);
  return (
    <div className="kset">
      <label className="kx-search"><Search size={14} aria-hidden /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search settings" aria-label="Search settings" /></label>
      {fromProject.length > 0 && !words && <p className="kset-note">This project's .vscode/settings.json sets {fromProject.length} of these.</p>}
      {(!words || "colour color theme appearance".includes(words)) && (
        <section>
          <h4>Appearance</h4>
          <div className="kset-themes" role="radiogroup" aria-label="Colour theme">
            {[{ id: "auto", label: "Match Saker", type: "dark" as const, monaco: "", builtin: true }, ...themes].map((t) => (
              <button key={t.id} type="button" role="radio" aria-checked={prefs.colorTheme === t.id} className="kset-theme" onClick={() => update({ colorTheme: t.id })}>
                <span className="kset-swatch" data-theme-id={t.id} style={(t as ColorThemeOption).css ? { background: `linear-gradient(135deg, ${(t as ColorThemeOption).css!["--bg"]} 55%, ${(t as ColorThemeOption).css!["--accent"]} 55%)` } : undefined} />
                <span>{t.label}</span>
              </button>
            ))}
          </div>
          <button type="button" className="ksc-link" onClick={onBrowseThemes}><Palette size={12} />Get more themes</button>
        </section>
      )}
      {shown.map((s) => <section key={s.title}><h4>{s.title}</h4>{s.rows.map(([, row]) => row)}</section>)}
      {!shown.length && <p className="ksc-none">No settings match “{q}”.</p>}
      {!words && <button type="button" className="ksc-link kset-reset" onClick={reset}>Reset editor settings</button>}
    </div>
  );
}
