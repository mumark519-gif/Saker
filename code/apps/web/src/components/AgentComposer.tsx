import { FormEvent, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import {
  Cloud,
  CloudOff,
  Settings2,
  ArrowUp,
  AtSign,
  Check,
  ChevronDown,
  ChevronRight,
  Image as ImageIcon,
  Lock,
  Mic,
  Paperclip,
  Plus,
  Square,
  Puzzle,
  Sparkles,
} from "lucide-react";
import UsageDial from "./UsageDial";
import BrandIcon from "./BrandIcon";
import { getEffort, setEffortPref, type Effort } from "../lib/api";
import type { CloudEnvironment } from "../lib/api";
import { SLASH_HINTS, parseSlashInvokes } from "../lib/slash";

export type AgentMode = "ask" | "plan" | "agent" | "debug" | "review";
export type PermissionMode = "default" | "yolo";


type Model = { id: string; name: string; configured: boolean; popular?: boolean; tier?: string; provider?: string;
  usage?: number | null; extra_only?: boolean };

/** What a model is for, the way Claude describes its models, plus how fast it uses the limits. */
const brandOf = (provider?: string) => (provider === "google" ? "gemini" : provider || "");
const EFFORTS: { id: Effort; label: string; note: string }[] = [
  { id: "low", label: "Low", note: "Quick replies · uses the least of your limits" },
  { id: "medium", label: "Medium", note: "Balanced depth and speed" },
  { id: "high", label: "High", note: "Thinks harder and writes more · uses your limits faster" },
  { id: "max", label: "Max", note: "Deepest work · uses your limits fastest" },
];

function modelBlurb(m: Model): string {
  if (!m.configured) return "Needs a key";
  if (m.extra_only) return "Most capable, for the hardest work";
  if (/fable/i.test(m.id)) return `Most capable, for the hardest work · uses your limits ${m.usage ?? 4}× faster`;
  const u = m.usage ?? 1;
  if (u >= 1.5) return `For complex work · uses your limits ${u >= 10 ? Math.round(u) : Math.round(u * 10) / 10}× faster`;
  if (u <= 0.5) return "Fastest, for quick tasks · stretches your limits";
  if (m.tier === "legacy") return "Older model";
  return "Most efficient for everyday tasks";
}

type Props = {
  modes?: AgentMode[];
  mode: AgentMode;
  onModeChange: (m: AgentMode) => void;
  modelId: string;
  onModelChange: (id: string) => void;
  models: Model[];
  value: string;
  onChange: (v: string) => void;
  onSubmit: () => void | Promise<void>;
  busy?: boolean;
  placeholder?: string;
  onAttachFiles?: (files: FileList) => void;
  onVoiceToggle?: () => void;
  listening?: boolean;
  submitLabel?: string;
  onOpenMcp?: () => void;
  onOpenSkills?: () => void;
  contextChips?: { id: string; label: string; thumb?: string; onRemove?: () => void }[];
  /** Project file paths for @-mention autocomplete (Cursor-style). */
  mentionFiles?: string[];
  permissionMode?: PermissionMode;
  onPermissionModeChange?: (m: PermissionMode) => void;
  /** While the agent works, Send turns into Stop. */
  running?: boolean;
  onStop?: () => void;
  /** Where the agent's cloud computer runs. */
  environments?: CloudEnvironment[];
  environmentId?: string;
  onEnvironmentChange?: (id: string) => void;
  onManageEnvironments?: () => void;
  /** The repository picker, shown next to "+". */
  repoSlot?: ReactNode;
  /** While an agent works, typing and sending reaches it (like Claude Code) instead of starting something new. */
  steerable?: boolean;
};

const MODE_HINT: Record<AgentMode, string> = {
  agent: "Makes changes and runs your tests",
  plan: "Writes a plan before changing anything",
  ask: "Answers questions without editing",
  debug: "Finds the cause of a failure and fixes it",
  review: "Reviews changes for bugs and risks",
};
const MODE_LABEL: Record<AgentMode, string> = { agent: "Agent", plan: "Plan", ask: "Ask", debug: "Debug", review: "Review" };

export default function AgentComposer({
  modes = ["ask", "plan", "agent", "debug", "review"],
  mode,
  onModeChange,
  modelId,
  onModelChange,
  models,
  value,
  onChange,
  onSubmit,
  busy,
  placeholder = "Plan, search, build anything…",
  onAttachFiles,
  onVoiceToggle,
  listening,
  submitLabel,
  onOpenMcp,
  onOpenSkills,
  contextChips = [],
  mentionFiles = [],
  permissionMode = "default",
  onPermissionModeChange,
  running,
  onStop,
  environments,
  environmentId,
  onEnvironmentChange,
  onManageEnvironments,
  repoSlot,
  steerable,
}: Props) {
  const [envOpen, setEnvOpen] = useState(false);
  const [dragging, setDragging] = useState(false);
  const env = environments?.find((e) => e.id === environmentId) ?? environments?.[0];
  const fileRef = useRef<HTMLInputElement>(null);
  const imageRef = useRef<HTMLInputElement>(null);
  const [localListening, setLocalListening] = useState(false);
  const [plusOpen, setPlusOpen] = useState<false | "main" | "skills">(false);
  const [modeOpen, setModeOpen] = useState(false);
  const [modelOpen, setModelOpen] = useState(false);
  const [modelQuery, setModelQuery] = useState("");
  const recognitionRef = useRef<{ stop: () => void } | null>(null);
  const isListening = listening ?? localListening;

  const popular = useMemo(() => {
    const flagged = models.filter((m) => m.popular);
    return flagged.length ? flagged : models.slice(0, 8);
  }, [models]);

  const filteredModels = useMemo(() => {
    const q = modelQuery.trim().toLowerCase();
    const list = models;
    if (!q) return list;
    return list.filter((m) => m.name.toLowerCase().includes(q) || m.id.toLowerCase().includes(q) || (m.provider || "").toLowerCase().includes(q));
  }, [models, modelQuery]);

  const isAuto = modelId === "auto" || !modelId;
  const [showMore, setShowMore] = useState(false);
  const [effort, setEffort] = useState<Effort>(() => getEffort());
  // Like Claude: a short list of the models most people need, the rest under "More models".
  const mainModels = useMemo(() => {
    const main = models.filter((m) => (m.provider === "openai" || m.provider === "anthropic") && m.tier !== "legacy");
    return (main.length ? main : popular).slice(0, 6);
  }, [models, popular]);
  const moreModels = useMemo(() => models.filter((m) => !mainModels.includes(m)), [models, mainModels]);
  const modelRow = (m: Model) => (
    <button key={m.id} type="button" role="menuitemradio" aria-checked={m.id === modelId} disabled={!m.configured}
            className="sk-model-row" onClick={() => { onModelChange(m.id); setModelOpen(false); }}
            title={m.configured ? undefined : "Add a key for this provider in Settings to use it"}>
      <span className="sk-model-icon"><BrandIcon brand={brandOf(m.provider)} size={16} /></span>
      <span>
        <b>{m.name}{m.extra_only && <em className="sk-model-tag">Extra usage</em>}</b>
        <small>{modelBlurb(m)}</small>
      </span>
      {m.id === modelId ? <Check size={15} className="sk-trail sk-model-on" />
        : !m.configured ? <Lock size={13} className="sk-trail" aria-label="Not available" /> : null}
    </button>
  );
  const selected = isAuto ? undefined : models.find((m) => m.id === modelId) || popular[0];
  const voiceSupported = !!onVoiceToggle || (typeof window !== "undefined"
    && !!((window as unknown as { webkitSpeechRecognition?: unknown; SpeechRecognition?: unknown }).webkitSpeechRecognition
      || (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition));
  const barRef = useRef<HTMLFormElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  // Menus open downward when the message bar sits in the top half of the screen.
  const [dropDown, setDropDown] = useState(false);
  const anyOpen = !!plusOpen || modeOpen || modelOpen || envOpen;
  useEffect(() => {
    if (!anyOpen) return;
    setDropDown((barRef.current?.getBoundingClientRect().top ?? 1000) < window.innerHeight * 0.45);
    const closeAll = () => { setPlusOpen(false); setModeOpen(false); setModelOpen(false); setEnvOpen(false); };
    const close = (e: MouseEvent) => { if (!wrapRef.current?.contains(e.target as Node)) closeAll(); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") closeAll(); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [anyOpen]);

  useEffect(() => () => { recognitionRef.current?.stop(); }, []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.shiftKey && e.key === "Tab") {
        e.preventDefault();
        const i = modes.indexOf(mode);
        onModeChange(modes[(i + 1) % modes.length]);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mode, modes, onModeChange]);

  function toggleVoice() {
    if (onVoiceToggle) {
      onVoiceToggle();
      return;
    }
    const SR = (window as unknown as { webkitSpeechRecognition?: new () => SpeechRec; SpeechRecognition?: new () => SpeechRec }).webkitSpeechRecognition
      || (window as unknown as { SpeechRecognition?: new () => SpeechRec }).SpeechRecognition;
    if (!SR) return;
    if (isListening) {
      recognitionRef.current?.stop();
      setLocalListening(false);
      return;
    }
    const rec = new SR();
    rec.continuous = true;
    rec.interimResults = true;
    rec.onresult = (ev) => {
      let chunk = "";
      for (let i = ev.resultIndex; i < ev.results.length; i++) chunk += ev.results[i][0].transcript;
      if (chunk) onChange((value ? `${value} ` : "") + chunk);
    };
    rec.onend = () => setLocalListening(false);
    recognitionRef.current = rec;
    rec.start();
    setLocalListening(true);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!value.trim() || busy || (running && !steerable)) return;
    setPlusOpen(false);
    setModeOpen(false);
    setModelOpen(false);
    await onSubmit();
  }

  const slashActive = value.trimStart().startsWith("/");
  const slashHits = slashActive
    ? SLASH_HINTS.filter((h) => h.label.startsWith(value.trim().split(/\s+/)[0] || "/"))
    : [];
  const invoked = parseSlashInvokes(value);

  const atMatch = value.match(/(^|[\s])@([A-Za-z0-9_./-]*)$/);
  const atQuery = atMatch ? (atMatch[2] || "").toLowerCase() : null;
  const mentionHits =
    atQuery !== null && mentionFiles.length > 0
      ? mentionFiles
          .filter((p) => !atQuery || p.toLowerCase().includes(atQuery) || p.split("/").pop()?.toLowerCase().includes(atQuery))
          .slice(0, 10)
      : [];

  function insertMention(path: string) {
    const next = value.replace(/(^|[\s])@([A-Za-z0-9_./-]*)$/, `$1@${path} `);
    onChange(next);
  }

  return (
    <div className="sk-composer-wrap" ref={wrapRef}>
    <form className={`kcomposer sk-composer ${dropDown ? "drop-down" : ""}`} onSubmit={handleSubmit} ref={barRef} data-dragging={dragging || undefined}
          onDragOver={(e) => { if (onAttachFiles && e.dataTransfer.types.includes("Files")) { e.preventDefault(); setDragging(true); } }}
          onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false); }}
          onDrop={(e) => { if (!onAttachFiles || !e.dataTransfer.files.length) return; e.preventDefault(); setDragging(false); onAttachFiles(e.dataTransfer.files); }}>
      {dragging && <div className="sk-drop-hint" aria-hidden>Drop to attach</div>}
      {contextChips.length > 0 && (
        <div className="kcomposer-chips">
          {contextChips.map((c) => (
            <span key={c.id} className={`k-chip ${c.thumb ? "k-chip-img" : ""}`} title={c.label}>
              {c.thumb ? <img src={c.thumb} alt={c.label} /> : c.label}
              {c.onRemove && (
                <button type="button" aria-label={`Remove ${c.label}`} onClick={c.onRemove}>×</button>
              )}
            </span>
          ))}
        </div>
      )}
      {invoked.length > 0 && (
        <div className="kcomposer-chips">
          {invoked.map((s) => (
            <span key={s} className="k-chip">/{s}</span>
          ))}
        </div>
      )}
      {slashHits.length > 0 && (
        <div className="k-slash-menu">
          {slashHits.map((h) => (
            <button
              key={h.id}
              type="button"
              onClick={() => {
                const rest = value.replace(/^\s*\/[a-z0-9\-_]*/i, "").trimStart();
                onChange(`/${h.id}${rest ? ` ${rest}` : " "}`);
                if (h.id === "plan" || h.id === "debug") onModeChange(h.id);
                if (h.id === "code-review") onModeChange("review");
              }}
            >
              <strong>{h.label}</strong>
              <span className="muted">{h.hint}</span>
            </button>
          ))}
        </div>
      )}
      {mentionHits.length > 0 && (
        <div className="k-slash-menu k-mention-menu" role="listbox" aria-label="Mention files">
          {mentionHits.map((p) => (
            <button key={p} type="button" onClick={() => insertMention(p)}>
              <strong>@{p.split("/").pop()}</strong>
              <span className="muted">{p}</span>
            </button>
          ))}
        </div>
      )}
      <textarea
        rows={3}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={isListening ? "Listening…" : running && steerable ? "Add a note for Saker while it works…" : placeholder}
        onPaste={(e) => { if (e.clipboardData.files.length && onAttachFiles) { e.preventDefault(); onAttachFiles(e.clipboardData.files); } }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            void handleSubmit(e);
          }
          if (e.key === "Tab" && mentionHits.length > 0) {
            e.preventDefault();
            insertMention(mentionHits[0]);
          }
        }}
      />
      <div className="kcomposer-bar sk-bar">
        <div className="kcomposer-left sk-bar-left">
          <div className="sk-menu-anchor">
            <button type="button" className="sk-icon-btn sk-plus" aria-label="Add files, photos and more" aria-haspopup="menu"
                    aria-expanded={!!plusOpen} onClick={() => { setPlusOpen((v) => (v ? false : "main")); setModeOpen(false); setModelOpen(false); }}>
              <Plus size={18} />
            </button>
            {plusOpen === "main" && (
              <div className="sk-menu" role="menu">
                {onAttachFiles && <button type="button" role="menuitem" onClick={() => { fileRef.current?.click(); setPlusOpen(false); }}>
                  <Paperclip size={15} /><span>Add files<small>Code, docs, logs or data</small></span>
                </button>}
                {onAttachFiles && <button type="button" role="menuitem" onClick={() => { imageRef.current?.click(); setPlusOpen(false); }}>
                  <ImageIcon size={15} /><span>Add photos<small>Screenshots, designs or errors</small></span>
                </button>}
                {mentionFiles.length > 0 && <button type="button" role="menuitem" onClick={() => { onChange(`${value}${value && !value.endsWith(" ") ? " " : ""}@`); setPlusOpen(false); }}>
                  <AtSign size={15} /><span>Mention a project file</span>
                </button>}
                <button type="button" role="menuitem" onClick={() => setPlusOpen("skills")}>
                  <Sparkles size={15} /><span>Skills and commands</span><ChevronRight size={14} className="sk-trail" />
                </button>
                {(onOpenMcp || onOpenSkills) && <hr />}
                {onOpenMcp && <button type="button" role="menuitem" onClick={() => { onOpenMcp(); setPlusOpen(false); }}>
                  <Puzzle size={15} /><span>Tools and MCP servers<small>Databases, issue trackers and more</small></span>
                </button>}
                {onOpenSkills && <button type="button" role="menuitem" onClick={() => { onOpenSkills(); setPlusOpen(false); }}>
                  <Sparkles size={15} /><span>Manage skills and rules</span>
                </button>}
              </div>
            )}
            {plusOpen === "skills" && (
              <div className="sk-menu" role="menu" aria-label="Skills and commands">
                <button type="button" role="menuitem" className="sk-menu-back" onClick={() => setPlusOpen("main")}>
                  <ChevronRight size={14} className="sk-flip" /><span>Skills and commands</span>
                </button>
                {SLASH_HINTS.map((h) => (
                  <button key={h.id} type="button" role="menuitem" onClick={() => {
                    const rest = value.replace(/^\s*\/[a-z0-9\-_]*/i, "").trimStart();
                    onChange(`/${h.id}${rest ? ` ${rest}` : " "}`);
                    if (h.id === "plan" || h.id === "debug" || h.id === "ask") onModeChange(h.id);
                    if (h.id === "code-review") onModeChange("review");
                    setPlusOpen(false);
                  }}>
                    <span className="sk-slash">/</span><span>{h.label.slice(1)}<small>{h.hint}</small></span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <input ref={fileRef} type="file" multiple hidden onChange={(e) => { if (e.target.files) onAttachFiles?.(e.target.files); e.target.value = ""; }} />
          <input ref={imageRef} type="file" accept="image/*" multiple hidden onChange={(e) => { if (e.target.files) onAttachFiles?.(e.target.files); e.target.value = ""; }} />
        </div>

        <div className="kcomposer-right sk-bar-right">
          {/* Model picker in the bar, like Claude: what each model is for and how fast it uses the limits. */}
          <div className="sk-menu-anchor">
            <button type="button" className="sk-model" aria-haspopup="menu" aria-expanded={modelOpen} title="Choose the model"
                    onClick={() => { setModelOpen((v) => !v); setPlusOpen(false); setModeOpen(false); setEnvOpen(false); }}>
              {isAuto ? <Sparkles size={14} className="sk-auto-icon" /> : selected && <BrandIcon brand={brandOf(selected.provider)} size={14} />}
              <span className="sk-model-full">{isAuto ? "Auto" : selected?.name || "Model"}</span>
              <span className="sk-model-short">{isAuto ? "Auto" : (selected?.name || "Model").replace(/^(Claude|GPT|Gemini|Grok|Llama)\s+/i, "")}</span>
              {effort !== "medium" && <span className="sk-model-effort">{EFFORTS.find((e) => e.id === effort)?.label}</span>}
              <ChevronDown size={13} />
            </button>
            {modelOpen && (
              <div className="sk-menu sk-menu-right sk-model-menu" role="menu" aria-label="Model and effort">
                {models.length > 8 && (
                  <input className="sk-model-search" placeholder="Search models" value={modelQuery}
                         onChange={(e) => setModelQuery(e.target.value)} autoFocus />
                )}
                <div className="sk-model-list">
                  {!modelQuery.trim() && (
                    <button type="button" role="menuitemradio" aria-checked={isAuto} className="sk-model-row"
                            onClick={() => { onModelChange("auto"); setModelOpen(false); }}>
                      <span className="sk-model-icon"><Sparkles size={16} className="sk-auto-icon" /></span>
                      <span><b>Auto</b><small>Picks the most efficient model for each task</small></span>
                      {isAuto && <Check size={15} className="sk-trail sk-model-on" />}
                    </button>
                  )}
                  {(modelQuery.trim() ? filteredModels : mainModels).map((m) => modelRow(m))}
                  {!modelQuery.trim() && moreModels.length > 0 && (
                    <>
                      <button type="button" className="sk-model-more" aria-expanded={showMore} onClick={() => setShowMore((v) => !v)}>
                        <span>More models</span><ChevronDown size={14} className={showMore ? "sk-rot" : ""} />
                      </button>
                      {showMore && moreModels.map((m) => modelRow(m))}
                    </>
                  )}
                </div>
                <div className="sk-effort-wrap">
                  <p className="sk-effort-head">Effort</p>
                  <div className="sk-effort" role="radiogroup" aria-label="Effort">
                    {EFFORTS.map((e) => (
                      <button key={e.id} type="button" role="radio" aria-checked={e.id === effort} title={e.note}
                              onClick={() => { setEffort(e.id); setEffortPref(e.id); }}>{e.label}</button>
                    ))}
                  </div>
                  <p className="sk-effort-note">{EFFORTS.find((e) => e.id === effort)?.note}</p>
                </div>
              </div>
            )}
          </div>
          {voiceSupported && (
            <button type="button" className="sk-icon-btn sk-mic" data-on={isListening || undefined}
                    aria-label={isListening ? "Stop voice input" : "Voice input"} aria-pressed={isListening} onClick={toggleVoice}>
              {isListening ? <Square size={13} /> : <Mic size={17} />}
            </button>
          )}
          {running && steerable && value.trim() ? (
            <button className="sk-send sk-steer" type="submit" aria-label="Send to Saker while it works" title="Saker reads this before its next step (Enter)">
              <ArrowUp size={18} />
            </button>
          ) : (running || busy) && onStop ? (
            <button className="sk-send sk-stop" type="button" onClick={onStop} aria-label="Stop" title="Stop">
              <Square size={13} fill="currentColor" />
            </button>
          ) : (
            <button className="sk-send" type="submit" disabled={busy || running || !value.trim()} aria-label={submitLabel || "Send"} title={`${submitLabel || "Send"} (Enter)`}>
              <ArrowUp size={18} />
            </button>
          )}
        </div>
      </div>
    </form>
    <div className={`sk-under ${dropDown ? "drop-down" : ""}`}>
      <div className="sk-under-left">
          {repoSlot}
          {environments && environments.length > 0 && onEnvironmentChange && (
            <div className="sk-menu-anchor">
              <button type="button" className="sk-mode sk-env" aria-haspopup="menu" aria-expanded={envOpen}
                      title="Where the agent's cloud computer runs" onClick={() => { setEnvOpen((v) => !v); setModelOpen(false); setModeOpen(false); setPlusOpen(false); }}>
                {env?.network === "off" ? <CloudOff size={14} /> : <Cloud size={14} />}<span>{env?.name ?? "Default"}</span><ChevronDown size={13} />
              </button>
              {envOpen && (
                <div className="sk-menu" role="menu" aria-label="Cloud environment">
                  {environments.map((e) => (
                    <button key={e.id} type="button" role="menuitemradio" aria-checked={e.id === env?.id}
                            onClick={() => { onEnvironmentChange(e.id); setEnvOpen(false); }}>
                      {e.network === "off" ? <CloudOff size={15} /> : <Cloud size={15} />}
                      <span>{e.name}<small>{[e.network === "off" ? "No internet" : "Internet on", e.variables.length ? `${e.variables.length} variable${e.variables.length === 1 ? "" : "s"}` : "", e.setup.trim() ? "setup script" : ""].filter(Boolean).join(" · ")}</small></span>
                      {e.id === env?.id && <Check size={14} className="sk-trail sk-model-on" />}
                    </button>
                  ))}
                  {onManageEnvironments && (
                    <>
                      <hr />
                      <button type="button" role="menuitem" onClick={() => { setEnvOpen(false); onManageEnvironments(); }}><Settings2 size={15} /><span>Manage environments</span></button>
                    </>
                  )}
                </div>
              )}
            </div>
          )}
      </div>
      <div className="sk-under-right">
          {/* One control for how the agent works: its mode and whether it asks before running commands. */}
          <div className="k-menu-anchor">
            <button
              type="button"
              className="sk-mode"
              aria-haspopup="menu"
              aria-expanded={modeOpen}
              title={`${MODE_HINT[mode]}${onPermissionModeChange ? (permissionMode === "yolo" ? " · runs commands without asking" : " · asks before running commands") : ""} · Shift+Tab`}
              onClick={() => { setModeOpen((v) => !v); setPlusOpen(false); setModelOpen(false); setEnvOpen(false); }}
            >
              <span>{MODE_LABEL[mode]}</span>
              {onPermissionModeChange && permissionMode === "yolo" && <span className="k-pill-flag" aria-label="Auto-run on">Auto-run</span>}
              <ChevronDown size={12} />
            </button>
            {modeOpen && (
              <div className="k-menu-drop right k-mode-drop" role="menu">
                <div className="k-menu-label">Mode</div>
                {modes.map((m) => (
                  <button key={m} type="button" role="menuitemradio" aria-checked={m === mode} className={m === mode ? "active" : ""}
                          onClick={() => { onModeChange(m); setModeOpen(false); }}>
                    <strong>{MODE_LABEL[m]}</strong>
                    <span className="muted">{MODE_HINT[m]}</span>
                  </button>
                ))}
                {onPermissionModeChange && (
                  <>
                    <div className="k-menu-sep" />
                    <div className="k-menu-label">Commands</div>
                    <button type="button" role="menuitemradio" aria-checked={permissionMode === "default"} className={permissionMode === "default" ? "active" : ""}
                            onClick={() => { onPermissionModeChange("default"); setModeOpen(false); }}>
                      <strong>Ask before running</strong>
                      <span className="muted">You approve risky commands</span>
                    </button>
                    <button type="button" role="menuitemradio" aria-checked={permissionMode === "yolo"} className={permissionMode === "yolo" ? "active" : ""}
                            onClick={() => { onPermissionModeChange("yolo"); setModeOpen(false); }}>
                      <strong>Run automatically</strong>
                      <span className="muted">The agent runs commands without asking</span>
                    </button>
                  </>
                )}
              </div>
            )}
          </div>

        <UsageDial />
      </div>
    </div>
    </div>
  );
}

type SpeechRec = {
  continuous: boolean;
  interimResults: boolean;
  onresult: ((ev: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
};
