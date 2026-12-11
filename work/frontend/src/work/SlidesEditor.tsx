import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, Copy, Moon, Play, Plus, Sun, Trash2, X } from "lucide-react";
import type { EditableArtifact } from "./api";
import Markdown from "./Markdown";
import { saveLabel, useLiveSave } from "./liveSave";

type Layout = "title" | "content" | "two" | "quote";
type Slide = { layout: Layout; title: string; body: string; right: string; notes: string };
type Deck = { theme: "dark" | "light"; slides: Slide[] };
const blank = (layout: Layout = "content"): Slide => ({ layout, title: "", body: "", right: "", notes: "" });
const parse = (text: string): Deck => {
  try { const d = JSON.parse(text); if (d?.slides?.length) return { theme: d.theme === "light" ? "light" : "dark", slides: d.slides }; } catch { /* fall through */ }
  return { theme: "dark", slides: [blank("title")] };
};
const LAYOUTS: { id: Layout; label: string }[] = [
  { id: "title", label: "Title" }, { id: "content", label: "Bullets" }, { id: "two", label: "Two columns" }, { id: "quote", label: "Big statement" },
];

/** A slide on screen: the same look in the thumbnails, the editor preview and present mode (and the pptx export). */
export function SlideView({ slide, theme, big = false }: { slide: Slide; theme: Deck["theme"]; big?: boolean }) {
  return (
    <div className={`sk-slide sk-slide-${theme} sk-slide-${slide.layout}${big ? " sk-slide-big" : ""}`}>
      {slide.layout === "quote"
        ? <><div className="sk-slide-quote">{slide.body || slide.title || " "}</div>{slide.body && slide.title && <div className="sk-slide-accent">{slide.title}</div>}</>
        : <>
            <h2>{slide.title || (slide.layout === "title" ? "Title" : " ")}</h2>
            {slide.layout === "two"
              ? <div className="sk-slide-cols"><Markdown text={slide.body} /><Markdown text={slide.right} /></div>
              : slide.layout === "title" ? <div className="sk-slide-accent">{slide.body}</div> : <Markdown text={slide.body} />}
          </>}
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
      if (e.key === "Escape") setPresenting(false);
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
              {LAYOUTS.map(l => <button key={l.id} type="button" role="radio" aria-checked={slide.layout === l.id} onClick={() => edit({ layout: l.id })}>{l.label}</button>)}
            </div>
            <label><span>Title</span><input value={slide.title} onChange={e => edit({ title: e.target.value })} /></label>
            <label><span>{slide.layout === "title" ? "Subtitle" : slide.layout === "quote" ? "Statement" : slide.layout === "two" ? "Left column" : "Content"} <small>Markdown: - for bullets</small></span>
              <textarea rows={slide.layout === "title" ? 2 : 6} value={slide.body} onChange={e => edit({ body: e.target.value })} /></label>
            {slide.layout === "two" && <label><span>Right column</span><textarea rows={6} value={slide.right} onChange={e => edit({ right: e.target.value })} /></label>}
            <label><span>Speaker notes</span><textarea rows={2} value={slide.notes} onChange={e => edit({ notes: e.target.value })} /></label>
          </div>
        </div>
      </div>
    </div>
  );
}
