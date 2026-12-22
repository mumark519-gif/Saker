import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, Copy, Moon, Play, Plus, Sun, Trash2, X } from "lucide-react";
import { ChartView, stats, type Chart } from "./slideParts";
import type { EditableArtifact } from "./api";
import Markdown from "./Markdown";
import { saveLabel, useLiveSave } from "./liveSave";

type Layout = "title" | "content" | "two" | "quote" | "image" | "chart" | "stats" | "section";
type Slide = { layout: Layout; title: string; body: string; right: string; notes: string; image?: string; chart?: Chart };
type Deck = { theme: "dark" | "light"; slides: Slide[] };
const blank = (layout: Layout = "content"): Slide => ({ layout, title: "", body: "", right: "", notes: "" });
const parse = (text: string): Deck => {
  try { const d = JSON.parse(text); if (d?.slides?.length) return { theme: d.theme === "light" ? "light" : "dark", slides: d.slides }; } catch { /* fall through */ }
  return { theme: "dark", slides: [blank("title")] };
};
const LAYOUTS: { id: Layout; label: string }[] = [
  { id: "title", label: "Title" }, { id: "section", label: "Section" }, { id: "content", label: "Bullets" }, { id: "two", label: "Two columns" },
  { id: "image", label: "Picture" }, { id: "chart", label: "Chart" }, { id: "stats", label: "Big numbers" }, { id: "quote", label: "Big statement" },
];
const STARTER_CHART: Chart = { type: "bar", data: "Year,Revenue\n2025,10\n2026,25\n2027,60" };

/** A slide on screen: the same look in the thumbnails, the editor preview and present mode (and the pptx export). */
/** Long text shrinks to fit, like Claude's slides (the share page and the PowerPoint download do the same). */
function densityClass(slide: Slide): string {
  const length = slide.body.length + slide.right.length + (slide.image || slide.chart ? slide.body.length * 0.6 : 0);
  return length > 620 ? " is-xdense" : length > 340 ? " is-dense" : "";
}

export function SlideView({ slide, theme, big = false }: { slide: Slide; theme: Deck["theme"]; big?: boolean }) {
  const dark = theme === "dark";
  const picture = slide.image ? <img src={slide.image} alt="" referrerPolicy="no-referrer" draggable={false} /> : null;
  const cls = `sk-slide sk-slide-${theme} sk-slide-${slide.layout}${big ? " sk-slide-big" : ""}${densityClass(slide)}`;
  if (slide.layout === "image" && picture) {
    return <div className={cls}>{picture}<div className="sk-slide-cap"><h2>{slide.title || " "}</h2>{slide.body && <Markdown text={slide.body} />}</div></div>;
  }
  if (slide.layout === "quote") {
    return <div className={cls}><div className="sk-slide-quote">{slide.body || slide.title || " "}</div>{slide.body && slide.title && <div className="sk-slide-accent">{slide.title}</div>}</div>;
  }
  if (slide.layout === "stats") {
    return (
      <div className={cls}>
        <h2>{slide.title || " "}</h2>
        <div className="sk-slide-stats">{stats(slide.body).map((s, n) => <div key={n}><b>{s.value}</b><span>{s.label}</span></div>)}</div>
      </div>
    );
  }
  if (slide.layout === "chart" && slide.chart) {
    return (
      <div className={cls}>
        <h2>{slide.title || " "}</h2>
        <div className={slide.body.trim() ? "sk-slide-cols sk-slide-chartrow" : "sk-slide-chartrow"}>
          {slide.body.trim() && <Markdown text={slide.body} />}
          <div className="sk-slide-chart"><ChartView chart={slide.chart} dark={dark} /></div>
        </div>
      </div>
    );
  }
  const text = slide.layout === "two"
    ? <div className="sk-slide-cols"><Markdown text={slide.body} /><Markdown text={slide.right} /></div>
    : slide.layout === "title" || slide.layout === "section" ? <div className="sk-slide-accent">{slide.body}</div> : <Markdown text={slide.body} />;
  return (
    <div className={cls}>
      {picture && slide.layout !== "two"
        ? <div className="sk-slide-cols sk-slide-withpic"><div className="sk-slide-text"><h2>{slide.title || " "}</h2>{text}</div><div className="sk-slide-pic">{picture}</div></div>
        : <><h2>{slide.title || (slide.layout === "title" ? "Title" : " ")}</h2>{text}</>}
    </div>
  );
}

export default function SlidesEditor({ item, onSaved }: { item: EditableArtifact; onSaved?: (a: EditableArtifact) => void }) {
  const { doc, change, state, reload } = useLiveSave<Deck>(item, parse, onSaved);
  const [at, setAt] = useState(0);
  const [presenting, setPresenting] = useState(false);
  const i = Math.min(at, doc.slides.length - 1);
  const slide = doc.slides[i];

  const edit = (patch: Partial<Slide>) => change(d => ({ ...d, slides: d.slides.map((s, n) => (n === i ? { ...s, ...patch } : s)) }));
  const move = (dir: -1 | 1) => {
    const j = i + dir;
    if (j < 0 || j >= doc.slides.length) return;
    change(d => { const slides = [...d.slides]; [slides[i], slides[j]] = [slides[j], slides[i]]; return { ...d, slides }; });
    setAt(j);
  };

  useEffect(() => {
    if (!presenting) return;
    const key = (e: globalThis.KeyboardEvent) => {
      if (["ArrowRight", "ArrowDown", " ", "PageDown", "Enter"].includes(e.key)) { e.preventDefault(); setAt(n => Math.min(n + 1, doc.slides.length - 1)); }
      if (["ArrowLeft", "ArrowUp", "PageUp", "Backspace"].includes(e.key)) { e.preventDefault(); setAt(n => Math.max(n - 1, 0)); }
      if (e.key === "Escape") { e.preventDefault(); setPresenting(false); }
    };
    document.addEventListener("keydown", key);
    document.documentElement.requestFullscreen?.().catch(() => undefined);
    return () => { document.removeEventListener("keydown", key); if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined); };
  }, [presenting, doc.slides.length]);

  if (presenting) {
    return (
      <div className="sk-present" onClick={() => setAt(n => Math.min(n + 1, doc.slides.length - 1))}>
        <SlideView slide={slide} theme={doc.theme} big />
        <div className="sk-present-bar" onClick={e => e.stopPropagation()}>
          <span>{i + 1} / {doc.slides.length}</span>
          {slide.notes && <span className="sk-present-notes">{slide.notes}</span>}
          <button type="button" className="sk-icon-btn" aria-label="Stop presenting" onClick={() => setPresenting(false)}><X size={18} /></button>
        </div>
      </div>
    );
  }

  return (
    <div className="sk-deck">
      <div className="sk-deck-bar">
        <button type="button" className="fw-btn fw-btn-quiet" onClick={() => { change(d => ({ ...d, slides: [...d.slides.slice(0, i + 1), blank(), ...d.slides.slice(i + 1)] })); setAt(i + 1); }}><Plus size={14} />Slide</button>
        <button type="button" className="sk-icon-btn" aria-label="Duplicate slide" title="Duplicate" onClick={() => { change(d => ({ ...d, slides: [...d.slides.slice(0, i + 1), { ...slide }, ...d.slides.slice(i + 1)] })); setAt(i + 1); }}><Copy size={15} /></button>
        <button type="button" className="sk-icon-btn" aria-label="Move slide up" disabled={i === 0} onClick={() => move(-1)}><ArrowUp size={15} /></button>
        <button type="button" className="sk-icon-btn" aria-label="Move slide down" disabled={i === doc.slides.length - 1} onClick={() => move(1)}><ArrowDown size={15} /></button>
        <button type="button" className="sk-icon-btn" aria-label="Delete slide" disabled={doc.slides.length < 2}
                onClick={() => { change(d => ({ ...d, slides: d.slides.filter((_, n) => n !== i) })); setAt(Math.max(0, i - 1)); }}><Trash2 size={15} /></button>
        <button type="button" className="sk-icon-btn" aria-label={doc.theme === "dark" ? "Light slides" : "Dark slides"} title="Theme"
                onClick={() => change(d => ({ ...d, theme: d.theme === "dark" ? "light" : "dark" }))}>{doc.theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}</button>
        <span className="sk-live-state" data-state={state}>{saveLabel(state)}{state === "conflict" && <button type="button" onClick={() => void reload()}>Reload</button>}</span>
        <button type="button" className="fw-btn fw-btn-primary" onClick={() => setPresenting(true)}><Play size={14} />Present</button>
      </div>
      <div className="sk-deck-main">
        <ol className="sk-deck-list" aria-label="Slides">
          {doc.slides.map((s, n) => (
            <li key={n}>
              <button type="button" aria-current={n === i || undefined} aria-label={`Slide ${n + 1}: ${s.title || "untitled"}`} onClick={() => setAt(n)}>
                <span>{n + 1}</span><SlideView slide={s} theme={doc.theme} />
              </button>
            </li>
          ))}
        </ol>
        <div className="sk-deck-edit">
          <SlideView slide={slide} theme={doc.theme} />
          <div className="sk-deck-fields">
            <div className="sk-deck-layouts" role="radiogroup" aria-label="Layout">
              {LAYOUTS.map(l => <button key={l.id} type="button" role="radio" aria-checked={slide.layout === l.id} onClick={() => edit(l.id === "chart" && !slide.chart ? { layout: l.id, chart: STARTER_CHART } : { layout: l.id })}>{l.label}</button>)}
            </div>
            <label><span>Title</span><input value={slide.title} onChange={e => edit({ title: e.target.value })} /></label>
            <label><span>{slide.layout === "title" || slide.layout === "section" ? "Subtitle" : slide.layout === "quote" ? "Statement" : slide.layout === "two" ? "Left column" : slide.layout === "stats" ? "Numbers" : "Content"} <small>{slide.layout === "stats" ? "One per line: value | label" : "Markdown: - for bullets, | for tables"}</small></span>
              <textarea rows={slide.layout === "title" ? 2 : 6} value={slide.body} onChange={e => edit({ body: e.target.value })} /></label>
            {slide.layout === "two" && <label><span>Right column</span><textarea rows={6} value={slide.right} onChange={e => edit({ right: e.target.value })} /></label>}
            {slide.layout === "chart" && (
              <>
                <div className="sk-deck-layouts" role="radiogroup" aria-label="Chart type">
                  {(["bar", "line", "pie"] as const).map(t => (
                    <button key={t} type="button" role="radio" aria-checked={(slide.chart ?? STARTER_CHART).type === t}
                            onClick={() => edit({ chart: { ...(slide.chart ?? STARTER_CHART), type: t } })}>{t === "bar" ? "Bars" : t === "line" ? "Line" : "Pie"}</button>
                  ))}
                </div>
                <label><span>Chart data <small>First row: names. Then one row per bar, values after commas.</small></span>
                  <textarea rows={5} spellCheck={false} value={(slide.chart ?? STARTER_CHART).data}
                            onChange={e => edit({ chart: { ...(slide.chart ?? STARTER_CHART), data: e.target.value } })} /></label>
              </>
            )}
            {slide.layout !== "chart" && slide.layout !== "stats" && slide.layout !== "quote" && (
              <label><span>Picture <small>A link to an image (https://…), or leave empty</small></span>
                <input value={slide.image?.startsWith("data:") ? "Picture added by Saker" : slide.image ?? ""} readOnly={slide.image?.startsWith("data:")}
                       placeholder="https://" onChange={e => edit({ image: e.target.value.trim() || undefined })} />
                {slide.image && <button type="button" className="fw-btn fw-btn-quiet sk-deck-remove" onClick={() => edit({ image: undefined })}>Remove picture</button>}
              </label>
            )}
            <label><span>Speaker notes</span><textarea rows={2} value={slide.notes} onChange={e => edit({ notes: e.target.value })} /></label>
          </div>
        </div>
      </div>
    </div>
  );
}
