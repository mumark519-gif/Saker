import TaskTitleMenu from "./TaskTitleMenu";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUp, Check, ChevronRight, CircleAlert, Copy, Download, FileText, Image as ImageIcon, Presentation, Sheet, Code2, FolderOpen, Globe, Hand, Loader2, Mail,
  ArrowUpRight, AtSign, CalendarPlus, ShoppingBag, Star, ExternalLink, MessageCircleQuestion, Search, Square, HardDrive, CalendarDays, Paperclip, PenLine,
  Play, KeyRound, Lock, MousePointerClick, Monitor, Users, AlarmClock, Timer, Phone, MapPin, X,
} from "lucide-react";
import { inStoreApp } from "../lib/storeApp";
import { openArtifact, openFile } from "./ArtifactViewer";
import ComputerPanel, { PanelContext, panelContent, usePanel, type PanelTab } from "./ComputerPanel";
import { MiniPanel } from "./PanelOverview";

const MINI_KEY = "saker_panel_mini";
function miniPreferred() { try { return localStorage.getItem(MINI_KEY) === "1"; } catch { return false; } }
function rememberMini(on: boolean) { try { localStorage.setItem(MINI_KEY, on ? "1" : "0"); } catch { /* not kept */ } }
import { TERMINAL, WAITING_ON_YOU, jobCache, shareUrl, statusLabel, tone, workApi, type AgentEntry, type FeedbackReason, type FoundApp, type Product, type Job, type Project, type WorkMode } from "./api";
import { BRAND } from "./brand";
import Markdown, { splitAnswer } from "./Markdown";
import AnswerActions from "./AnswerActions";
import Composer, { type Attachment } from "./Composer";
import { clearDraft, draftKey, loadDraft, saveDraft, useDraft } from "./drafts";
import FollowLatest from "./FollowLatest";
import NotifyNudge from "./NotifyNudge";
import YouMessage from "./YouMessage";
import { voice } from "./voice";
import { resetText, useUsage } from "./UsageMeter";
import { SakerGlyph } from "../components/SakerMark";
import BrandIcon from "../components/BrandIcon";
import { connectorApp } from "../lib/connectors";
import { handoffToCode } from "../lib/api";

const TOOL_ICONS: Record<string, typeof Search> = {
  run_helpers: Users, web_search: Search, search_x: AtSign, show_products: ShoppingBag, web_fetch: Globe, list_files: FolderOpen, read_file: FileText, write_file: PenLine,
  create_document: FileText, search_attachments: Paperclip, gmail_search: Mail, read_email: Mail, read_drive_file: FileText, calendar_list: CalendarDays,
  drive_search: HardDrive, send_email: Mail, create_calendar_event: CalendarPlus, ask_user: MessageCircleQuestion,
  run_python: Code2, browser: MousePointerClick, ask_person_to_type: KeyRound,
};
const TOOL_BRANDS: Record<string, string> = {
  gmail_search: "gmail", read_email: "gmail", read_drive_file: "drive", send_email: "gmail", calendar_list: "calendar", create_calendar_event: "calendar", drive_search: "drive",
};

// A task with Saker's autonomous agent: a conversation where each step shows as it happens.
export default function AgentRun({ jobId, onChange, plan }: { jobId: string; onChange: () => void; plan: string | null }) {
  const [job, setJob] = useState<Job | null>(() => jobCache.get(jobId) ?? null);
  // Why something you did failed. It stays until your next action: background refreshes only clear their own trouble.
  const [error, setError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // What you're typing here survives reloads and visits to other chats (kept on this device; never for private chats).
  const keepDraft = !(job?.agent?.private ?? jobCache.get(jobId)?.agent?.private);
  const [reply, setReply] = useDraft(draftKey(jobId), keepDraft);
  // Text handed back to the box (a send that failed, or a queued message taken back to edit), added before what's there.
  const [returned, setReturned] = useState<string | null>(null);
  const [restore, setRestore] = useState<{ id: number; attachments: Attachment[]; research?: boolean } | null>(null);
  const [project, setProject] = useState<Project | null>(null);
  const [mode, setMode] = useState<WorkMode | null>(null);
  const replyInput = useRef<HTMLTextAreaElement>(null);
  const usage = useUsage(job?.status);
  const [pollKey, setPollKey] = useState(0);
  const [localRatings, setLocalRatings] = useState<Record<string, "up" | "down">>({});
  const live = useRef(true);
  const end = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const [pin, setPin] = useState(0);
  const [threadEl, setThreadEl] = useState<HTMLDivElement | null>(null);
  // Saker's computer: the side panel with its browser, terminal and files.
  // Three sizes, like a real working panel: mini (a small card), normal (beside the chat), full screen.
  const [panel, setPanel] = useState<{ open: boolean; tab: PanelTab; focus: string | null; max: boolean; mini: boolean; closedByYou: boolean }>(
    { open: false, tab: "browser", focus: null, max: false, mini: miniPreferred(), closedByYou: false });
  const panelApi = useMemo(() => ({
    show: (tab: PanelTab, entry?: string) => setPanel(p => ({ ...p, open: true, mini: false, tab, focus: entry ?? null })),
  }), []);
  useEffect(() => {
    setPanel({ open: false, tab: "browser", focus: null, max: false, mini: miniPreferred(), closedByYou: false });
    setJob(jobCache.get(jobId) ?? null);
  }, [jobId]);

  const load = useCallback(async () => {
    try {
      const next = await workApi.job(jobId);
      if (live.current) { setJob(next); setLoadError(null); }
      return next;
    } catch (e) {
      if (live.current) setLoadError(e instanceof Error ? e.message : "Couldn't load this task.");
      return null;
    }
  }, [jobId]);

  // Poll quickly while Saker works, slowly while it waits on you.
  useEffect(() => {
    live.current = true;
    let timer = 0;
    const tick = async () => {
      const next = await load();
      if (!live.current) return;
      const working = next && (next.status === "running" || next.status === "pending");
      if (!next || working) timer = window.setTimeout(tick, 600);
      else if (!TERMINAL.has(next.status)) timer = window.setTimeout(tick, 4000);
      if (next && !working) onChange();
    };
    void tick();
    return () => { live.current = false; window.clearTimeout(timer); };
  }, [load, onChange, pollKey]);

  // Follow the reply as it streams, unless you scrolled up to read.
  useEffect(() => {
    const onScroll = () => { stick.current = window.innerHeight + window.scrollY >= document.body.scrollHeight - 160; };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  // The browser tab shows which chat this is.
  const tabTitle = job ? (job.title || job.goal).slice(0, 70) : "";
  useEffect(() => {
    if (!tabTitle) return;
    const before = document.title;
    document.title = `${tabTitle} · ${BRAND.workName}`;
    return () => { document.title = before; };
  }, [tabTitle]);

  // The message bar needs the task's project (for files) — load it once per project.
  const projectId = job?.project_id;
  useEffect(() => {
    if (!projectId) return;
    let alive = true;
    workApi.projects().then(list => { if (alive) setProject(list.find(p => p.id === projectId) ?? null); }).catch(() => undefined);
    return () => { alive = false; };
  }, [projectId]);

  useEffect(() => { if (stick.current) end.current?.scrollIntoView({ block: "end" }); }, [job?.agent?.draft, job?.agent?.transcript.length]);

  async function act(run: () => Promise<Job>): Promise<boolean> {
    setBusy(true); setError(null);
    try { setJob(await run()); stick.current = true; setPin(n => n + 1); setPollKey(k => k + 1); return true; }
    catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); return false; }
    finally { setBusy(false); }
  }
  useEffect(() => {
    if (returned === null) return;
    setReply(reply.trim() ? `${returned}\n\n${reply}` : returned);
    setReturned(null);
    replyInput.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [returned]);

  const transcriptForPanel = job?.agent?.transcript;
  const panelCounts = useMemo(() => panelContent(transcriptForPanel ?? []), [transcriptForPanel]);
  const lastActivity = useMemo(() => {
    const last = [...(transcriptForPanel ?? [])].reverse().find(e => e.type === "tool" && (e.tool === "browser" || e.tool === "run_python" || e.tool === "run_command" || e.tool === "computer"));
    return last?.type === "tool" ? (last.tool === "browser" ? "browser" : last.tool === "computer" ? "desktop" : "terminal") as PanelTab : null;
  }, [transcriptForPanel]);
  const isLive = job ? job.status === "running" || job.status === "pending" : false;
  useEffect(() => {
    // Opens by itself when Saker starts using its browser or running code (unless you closed it), and follows along.
    if (!lastActivity || panel.closedByYou) return;
    if (!panel.open && isLive) setPanel(p => ({ ...p, open: true, tab: lastActivity, focus: null }));
    else if (panel.open && isLive && panel.focus === null && panel.tab !== lastActivity && panel.tab !== "files" && panel.tab !== "task") setPanel(p => ({ ...p, tab: lastActivity }));
  }, [lastActivity, isLive, panel.closedByYou, panel.open, panel.focus, panel.tab]);

  // Type your next message while Saker answers; it's sent the moment the answer is done, with its files, style and
  // Research. It belongs to this chat only, shows above the bar (edit or remove it), and is kept on this device until
  // it goes: after a reload it comes back into the box instead of being lost.
  const [queued, setQueued] = useState<Queued | null>(null);
  const queueKey = `queued:${jobId}`;
  const queue = (next: Omit<Queued, "jobId">) => {
    const merged: Queued = queued && queued.jobId === jobId
      ? { ...next, jobId, text: `${queued.text}\n\n${next.text}`, research: queued.research || next.research,
          attachments: [...queued.attachments, ...next.attachments] }
      : { ...next, jobId };
    setQueued(merged);
    if (keepDraft) saveDraft(queueKey, merged.text);
  };
  const unqueue = (edit: boolean) => {
    if (!queued) return;
    clearDraft(queueKey);
    setQueued(null);
    if (edit) { setReturned(queued.text); setRestore({ id: Date.now(), attachments: queued.attachments, research: queued.research }); }
  };
  useEffect(() => {
    // Another chat: a message queued there stays kept for it. Coming back after a reload: it's back in the box.
    setQueued(q => (q && q.jobId === jobId ? q : null));
    const left = loadDraft(`queued:${jobId}`);
    if (left) { clearDraft(`queued:${jobId}`); setReturned(left); }
  }, [jobId]);
  useEffect(() => {
    if (!queued || !job || queued.jobId !== job.id || job.status === "running" || job.status === "pending" || job.status === "waiting_approval") return;
    const next = queued;
    setQueued(null);
    void act(() => workApi.agentReply(next.jobId, next.text, { model: next.model, mode: mode ?? undefined, style: next.style,
      research: next.research, documentIds: next.attachments.flatMap(f => f.docId ? [f.docId] : []) })).then(ok => {
      clearDraft(`queued:${next.jobId}`);
      if (!ok && next.jobId === jobId) { setReturned(next.text); setRestore({ id: Date.now(), attachments: next.attachments, research: next.research }); }
      else if (!ok) saveDraft(draftKey(next.jobId), next.text);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queued, job?.status]);
  // Voice mode: when Saker finishes (or asks you something), read it aloud, then listen again.
  const spokenStatus = useRef<string | null>(null);
  useEffect(() => {
    if (!job) return;
    const was = spokenStatus.current;
    spokenStatus.current = job.status;
    const done = TERMINAL.has(job.status) || job.status === "waiting_input";
    if (!done || was === null || was === job.status || voice.phase === "off") return;
    const transcript = job.agent?.transcript ?? [];
    const from = transcript.map(e => e.type).lastIndexOf("user");
    const said = transcript.slice(from + 1)
      .map(e => (e.type === "text" || e.type === "question" ? (e as { text?: string }).text ?? "" : ""))
      .filter(Boolean).join("\n\n");
    voice.speak(said || (job.status === "failed" ? "Sorry, that didn't work. Try again?" : "Done."));
  }, [job?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!job) return loadError ? <div className="fw-loading">{loadError}</div> : <RunSkeleton />;
  const agent = job.agent ?? { transcript: [], draft: "", waiting: null };
  const working = job.status === "running" || job.status === "pending";
  const waitingQuestion = job.status === "waiting_input";
  const canReply = !working && job.status !== "waiting_approval";
  const ratings = { ...(agent.feedback ?? {}), ...localRatings };
  const lastUserIndex = agent.transcript.map(e => e.type).lastIndexOf("user");
  // Saker's browser, shown live while it works on a site in this turn.
  const browserSteps = agent.transcript.filter((e, i) => i > lastUserIndex && e.type === "tool" && e.tool === "browser" && e.status !== "running");
  const browserSite = (browserSteps[browserSteps.length - 1] as { url?: string } | undefined)?.url ?? "";
  const browserStamp = `${browserSteps.length}:${browserSteps[browserSteps.length - 1]?.id ?? ""}`;
  const showBrowser = browserSteps.length > 0 && (working || job.status === "waiting_input") && agent.waiting?.kind !== "approval";
  // Where each reply ends (its last text before the person writes again), and that reply's full text.
  const turnEnds = new Map<number, { entry: string; text: string; last: boolean }>();
  {
    // The row goes after everything Saker did for that request (files included), rated by its last text.
    let texts: string[] = []; let lastText = -1; let lastAny = -1;
    const close = (last: boolean) => {
      if (lastText >= 0) turnEnds.set(lastAny, { entry: agent.transcript[lastText].id, text: texts.join("\n\n"), last });
      texts = []; lastText = -1; lastAny = -1;
    };
    agent.transcript.forEach((entry, i) => {
      if (entry.type === "user") { close(false); return; }
      if (entry.type === "approval" || entry.type === "question" || entry.type === "secure_input") return;
      lastAny = i;
      if (entry.type === "text") { texts.push(entry.text); lastText = i; }
    });
    close(true);
  }
  async function rate(entry: string, rating: "up" | "down" | null, details?: { reason: FeedbackReason; comment?: string }) {
    setLocalRatings(r => ({ ...r, [entry]: rating ?? undefined }) as Record<string, "up" | "down">);
    try { await workApi.agentFeedback(jobId, entry, rating, details); return true; } catch { return false; }
  }
  async function share() {
    try { return shareUrl((await workApi.agentShare(jobId)).token); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't make a share link."); return null; }
  }

  return (
    <div className="sk-run">
      <header className="sk-run-head">
        <TaskTitleMenu job={job} onChange={onChange} share={share} />
        {/* Like Claude: no status badge while it simply works or after it answers; only when it needs you or failed. */}
        {(WAITING_ON_YOU.has(job.status) || job.status === "failed") && (
          <span className="sk-run-status" data-tone={tone(job.status)}>
            <span className="fw-dot" data-tone={tone(job.status)} />{statusLabel(job.status)}
          </span>
        )}
        {/* While working, Stop lives in the message bar. While waiting on you, you can still end the task here. */}
        {WAITING_ON_YOU.has(job.status) && (
          <button className="fw-btn fw-btn-quiet sk-run-stop" disabled={busy} onClick={() => void act(() => workApi.cancel(job.id))}>
            <Square size={12} aria-hidden />End task
          </button>
        )}
        {!panel.open && (
          <button type="button" className="fw-btn fw-btn-quiet sk-panel-toggle" onClick={() => setPanel(p => ({ ...p, open: true, closedByYou: false }))}
                  title={`Show ${BRAND.ai}'s computer`} aria-label={`Show ${BRAND.ai}'s computer`}>
            <Monitor size={14} aria-hidden />{working && <span className="sk-panel-dot" aria-hidden />}<span className="sk-run-word">Computer</span>
          </button>
        )}
      </header>

      <PanelContext.Provider value={panelApi}>
      <div className="sk-thread" aria-live="polite" ref={setThreadEl}>
        {blocks(agent.transcript).map(block => {
          const actionsAt = block.indexes.map(i => turnEnds.get(i)).find(Boolean);
          const end = actionsAt;
          return (
            <Fragment key={block.key}>
              {block.kind === "steps"
                ? <><Steps entries={block.entries} live={working && block.indexes.includes(agent.transcript.length - 1)} /><FoundApps entries={block.entries} /><ProductCards entries={block.entries} /><SearchImages entries={block.entries} /></>
                : block.entries[0].type === "user"
                ? <YouMessage text={block.entries[0].text} files={block.entries[0].files}
                              onEdit={block.indexes[0] === lastUserIndex && TERMINAL.has(job.status)
                                ? text => void act(() => workApi.agentRetry(job.id, text)) : undefined}
                              versions={agent.versions && agent.versions.entry === block.indexes[0]
                                ? { current: agent.versions.current, count: agent.versions.count, busy: busy || !TERMINAL.has(job.status),
                                    onPick: index => void act(() => workApi.agentVersion(job.id, index)) } : undefined} />
                : <Entry entry={block.entries[0]} first={block.indexes[0] === 0} waiting={agent.waiting?.entry === block.entries[0].id} busy={busy}
                         jobId={job.id} shotStamp={browserStamp} shotSite={browserSite}
                         onDecide={(approve, note) => void act(() => workApi.agentDecide(job.id, approve, note))}
                         onSecure={(values, note) => void act(() => workApi.agentSecureInput(job.id, values, note))}
                         moved={block.indexes[0] < lastUserIndex}
                         onAsk={canReply || working ? q => {
                           if (working) { queue({ text: q, attachments: [] }); return; }
                           void act(() => workApi.agentReply(job.id, q, { mode: mode ?? undefined }));
                         } : undefined} />}
              {end && !(end.last && working) && (
                <AnswerActions text={splitAnswer(end.text).body} rating={ratings[end.entry]} busy={busy || working}
                               onRate={(rating, details) => rate(end.entry, rating, details)}
                               onRetry={end.last && !WAITING_ON_YOU.has(job.status) ? () => void act(() => workApi.agentRetry(job.id)) : undefined}
                               onShare={end.last ? share : undefined} />
              )}
            </Fragment>
          );
        })}
        {showBrowser && !panel.open && (
          <button type="button" className="sk-browser-open" onClick={() => setPanel(p => ({ ...p, open: true, tab: "browser", focus: null, closedByYou: false }))}
                  aria-label={`Open ${BRAND.ai}'s browser in the side panel`}>
            <BrowserView jobId={job.id} stamp={browserStamp} live={working} site={browserSite} />
          </button>
        )}
        {working && (agent.draft
          ? <div className="sk-turn sk-turn-saker"><Markdown text={splitAnswer(settleDraft(agent.draft)).body} className="sk-streaming" /></div>
          : <div className="sk-thinking"><SakerGlyph size={16} className="sk-thinking-mark" /><span>{thinkingLabel(agent.transcript)}</span></div>)}
        {working && <NotifyNudge />}

        <div ref={end} />
      </div>
      </PanelContext.Provider>
      {panel.open && panel.mini && !panel.max && (
        <MiniPanel transcript={agent.transcript} state={{ status: job.status, waiting: agent.waiting }} deciding={busy}
                   onDecide={approve => void act(() => workApi.agentDecide(job.id, approve))}
                   onNormal={() => { rememberMini(false); setPanel(p => ({ ...p, mini: false })); }}
                   onExpand={() => setPanel(p => ({ ...p, mini: false, max: true }))}
                   onClose={() => setPanel(p => ({ ...p, open: false, closedByYou: true }))} />
      )}
      {panel.open && (!panel.mini || panel.max) && (
        <ComputerPanel jobId={job.id} transcript={agent.transcript} working={working} desktop={agent.desktop ?? null}
                       state={{ status: job.status, waiting: agent.waiting }} deciding={busy}
                       onDecide={approve => void act(() => workApi.agentDecide(job.id, approve))}
                       onMinimize={() => { rememberMini(true); setPanel(p => ({ ...p, mini: true, max: false })); }}
                       drive={cmd => workApi.driveBrowser(job.id, cmd)}
                       tab={panel.tab} onTab={tab => setPanel(p => ({ ...p, tab, focus: null }))}
                       focus={panel.focus} onFocus={focus => setPanel(p => ({ ...p, focus }))}
                       maximized={panel.max} onMaximize={max => setPanel(p => ({ ...p, max }))}
                       onClose={() => setPanel(p => ({ ...p, open: false, max: false, closedByYou: true }))} />
      )}

      {(error ?? loadError) && <p className="fw-banner fw-banner-error" role="alert">{error ?? loadError}</p>}
      {job.status === "pending" && agent.waiting_turn ? (
        <p className="fw-banner" role="status">
          {`You have ${agent.waiting_turn} tasks working right now. This one starts as soon as one of them finishes.`}
        </p>
      ) : null}

      <FollowLatest content={threadEl} pin={pin} />
      <div className="sk-reply">
        {queued && queued.jobId === job.id && (
          <QueuedMessage text={queued.text} files={queued.attachments.map(a => a.name)} onEdit={() => unqueue(true)} onRemove={() => unqueue(false)} />
        )}
        {project ? (
          <Composer project={project} value={reply} onChange={setReply} inputRef={replyInput} busy={busy}
                    submitLabel="Send" usage={usage} plan={plan} mode={mode ?? job.mode} onMode={setMode}
                    running={working} onStop={() => void act(() => workApi.cancel(job.id))} locked={job.status === "waiting_approval"}
                    restore={restore}
                    placeholder={queued ? "Add to your next message…" : job.status === "waiting_approval" ? "Approve or decline above to continue"
                      : agent.waiting?.kind === "secure_input" ? "Use the secure box above, or reply here instead"
                      : waitingQuestion ? `Answer ${BRAND.ai}…` : `Reply to ${BRAND.ai}…`}
                    onSubmit={(files, model, extras) => {
                      const text = reply.trim();
                      if (!text) return;
                      if (working) { queue({ text, model, style: extras.style, research: extras.research, attachments: files }); setReply(""); return; }
                      if (!canReply) return Promise.resolve(false);
                      setReply("");
                      // If it doesn't go, your words come back into the box (and the bar keeps your files).
                      return act(() => workApi.agentReply(job.id, text, { model, mode: mode ?? undefined, style: extras.style,
                        research: extras.research, documentIds: files.flatMap(f => f.docId ? [f.docId] : []) }))
                        .then(ok => { if (!ok) setReturned(text); return ok; });
                    }} />
        ) : <div className="sk-reply-loading" />}
      </div>
    </div>
  );
}

// Runs of work steps (searches, reads, code) fold into one line; everything else shows as it is.
type Block = { key: string; kind: "steps" | "entry"; entries: AgentEntry[]; indexes: number[] };
function blocks(transcript: AgentEntry[]): Block[] {
  const out: Block[] = [];
  transcript.forEach((entry, i) => {
    const step = entry.type === "tool" || entry.type === "note";
    const last = out[out.length - 1];
    if (step && last?.kind === "steps") { last.entries.push(entry); last.indexes.push(i); return; }
    out.push({ key: entry.id, kind: step ? "steps" : "entry", entries: [entry], indexes: [i] });
  });
  return out;
}

/** Products Saker compared (show_products): photo, price, store, rating, pros and cons, a link to buy. */
function ProductCards({ entries }: { entries: AgentEntry[] }) {
  const shown = entries.filter((e): e is Extract<AgentEntry, { type: "tool" }> => e.type === "tool" && e.tool === "show_products" && !!e.products?.length);
  if (!shown.length) return null;
  return (
    <>
      {shown.map(e => (
        <section key={e.id} className="sk-products" aria-label={e.products_title || "Products"}>
          {e.products_title && <h3>{e.products_title}</h3>}
          <div className="sk-product-row" role="list">
            {(e.products as Product[]).map(p => (
              <article key={p.url} className={`sk-product ${p.top_pick ? "is-pick" : ""}`} role="listitem">
                {p.top_pick && <span className="sk-product-badge">Top pick</span>}
                <a className="sk-product-photo" href={p.url} target="_blank" rel="noreferrer noopener" tabIndex={-1} aria-hidden>
                  {p.image ? <img src={p.image} alt="" loading="lazy" referrerPolicy="no-referrer"
                                  onError={ev => { (ev.currentTarget as HTMLImageElement).style.display = "none"; }} />
                           : <ShoppingBag size={28} />}
                </a>
                <div className="sk-product-body">
                  <strong title={p.name}>{p.name}</strong>
                  <div className="sk-product-meta">
                    <span className="sk-product-price">{p.price || "Price on site"}</span>
                    <span className="sk-product-store"><img src={favicon(p.url)} alt="" width={12} height={12} />{p.store}</span>
                  </div>
                  {p.rating != null && (
                    <span className="sk-product-rating"><Star size={12} aria-hidden />{p.rating.toFixed(1)}{p.reviews ? ` (${p.reviews.toLocaleString()})` : ""}</span>
                  )}
                  {p.best_for && <span className="sk-product-best">{p.best_for}</span>}
                  {(p.pros.length > 0 || p.cons.length > 0) && (
                    <ul className="sk-product-points">
                      {p.pros.map(x => <li key={`+${x}`} className="is-pro">{x}</li>)}
                      {p.cons.map(x => <li key={`-${x}`} className="is-con">{x}</li>)}
                    </ul>
                  )}
                  <a className="fw-btn fw-btn-small sk-product-buy" href={p.url} target="_blank" rel="noreferrer noopener">
                    View at {p.store} <ExternalLink size={12} aria-hidden />
                  </a>
                </div>
              </article>
            ))}
          </div>
          <p className="sk-product-note">Prices and stock can change. Check on the store's page before you buy.</p>
        </section>
      ))}
    </>
  );
}

/** Apps Saker found for the task (find_app): connecting happens in the person's browser, through Saker Code. */
function FoundApps({ entries }: { entries: AgentEntry[] }) {
  const apps = entries.flatMap(e => (e.type === "tool" && e.tool === "find_app" ? e.apps ?? [] : []));
  const [opening, setOpening] = useState<string | null>(null);
  if (!apps.length) return null;
  async function connect(app: FoundApp) {
    setOpening(app.id);
    const path = app.source === "saker"
      ? `/app/customize/tools?connect=${encodeURIComponent(app.id)}&from=saker`
      : `/app/customize/tools?connect=custom&from=saker&url=${encodeURIComponent(app.url)}&name=${encodeURIComponent(app.name)}&transport=${app.transport}`;
    try { window.location.assign(await handoffToCode(path)); }
    catch { window.location.assign(`${BRAND.codeUrl.replace(/\/$/, "")}${path}`); }
  }
  return (
    <div className="sk-found-apps" role="list" aria-label="Apps to connect">
      {apps.map(app => (
        <div key={`${app.source}-${app.id}`} className="sk-found-app" role="listitem">
          <BrandIcon brand={connectorApp(app.id)?.brand ?? ""} size={22} />
          <div>
            <strong>{app.name}</strong>
            <span>{app.about}</span>
            {app.source === "directory" && <small>From the public app directory. Check the address before you add it.</small>}
          </div>
          <button type="button" className="fw-btn fw-btn-small" disabled={opening !== null} onClick={() => void connect(app)}>
            {opening === app.id ? <Loader2 size={14} className="sk-spin" aria-hidden /> : null}Connect
          </button>
        </div>
      ))}
    </div>
  );
}

function Steps({ entries, live }: { entries: AgentEntry[]; live: boolean }) {
  const [open, setOpen] = useState(false);
  const tools = entries.filter((e): e is Extract<AgentEntry, { type: "tool" }> => e.type === "tool");
  const running = tools.find(t => t.status === "running");
  const failed = tools.filter(t => t.status === "error").length;
  return (
    <div className="sk-worklog" data-open={open || undefined}>
      <button type="button" className="sk-worklog-head" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        {live && running ? <Loader2 size={14} className="sk-spin" /> : <Check size={14} className="sk-worklog-done" />}
        <span>{live && running ? thinkingLabel([running]) : stepsSummary(tools)}{/* Like Claude: a step that failed on the way (a page that wouldn't load) stays in the details; the summary only says so when nothing worked. */}{!live && failed && failed === tools.length ? " · didn't work" : ""}</span>
        <ChevronRight size={14} className="sk-worklog-chev" />
      </button>
      {open && (
        <div className="sk-worklog-body">
          {entries.map(e => <Entry key={e.id} entry={e} first={false} waiting={false} busy={false} onDecide={() => undefined} />)}
        </div>
      )}
    </div>
  );
}

// "Searched the web 3 times, read 2 pages, ran code"
function stepsSummary(tools: Extract<AgentEntry, { type: "tool" }>[]): string {
  const n = (names: string[]) => tools.filter(t => names.includes(t.tool)).length;
  const parts: string[] = [];
  const searches = n(["web_search"]); const pages = n(["web_fetch", "read_page"]); const code = n(["run_python", "run_command"]);
  const docs = tools.filter(t => ["create_document", "write_file"].includes(t.tool) && t.status !== "error").length; const files = n(["list_files", "read_file", "search_attachments"]);
  const apps = tools.filter(t => t.app || ["gmail_search", "read_email", "calendar_list", "drive_search", "read_drive_file"].includes(t.tool)).length;
  const browsed = n(["browser"]);
  if (browsed) parts.push(browsed === 1 ? "used the browser" : `took ${browsed} steps in the browser`);
  if (searches) parts.push(searches === 1 ? "searched the web" : `searched the web ${searches} times`);
  const onX = n(["search_x"]);
  if (onX) parts.push(onX === 1 ? "searched X" : `searched X ${onX} times`);
  if (pages) parts.push(`read ${pages === 1 ? "1 page" : `${pages} pages`}`);
  if (files) parts.push(`looked at ${files === 1 ? "1 file" : `${files} files`}`);
  if (code) parts.push(code === 1 ? "ran code" : `ran code ${code} times`);
  if (docs) parts.push(`saved ${docs === 1 ? "1 document" : `${docs} documents`}`);
  if (apps) parts.push(`used ${apps === 1 ? "1 app" : `${apps} apps`}`);
  const text = parts.join(", ") || (tools.length === 1 ? tools[0].label : `${tools.length} steps`);
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function thinkingLabel(transcript: AgentEntry[]): string {
  const last = transcript[transcript.length - 1];
  if (last?.type === "tool" && last.status === "running" && last.tool === "browser") return "Using the browser…";
  if (last?.type === "tool" && last.status === "running") return `${last.label.replace(/^(Searched|Read|Looked at|Saved|Created|Checked|Asked)/, m => ({
    Searched: "Searching", Read: "Reading", "Looked at": "Looking at", Saved: "Saving", Created: "Creating", Checked: "Checking", Asked: "Asking",
  } as Record<string, string>)[m] ?? m)}…`;
  return "Thinking…";
}

/** An answer like Perplexity's: numbered sources above it, the text with citation chips, related questions below. */
function SakerAnswer({ text, onAsk }: { text: string; onAsk?: (q: string) => void }) {
  const { body, citations, followups } = splitAnswer(text);
  return (
    <div className="sk-turn sk-turn-saker">
      {citations.length > 0 && (
        <div className="sk-answer-sources" aria-label="Sources">
          {citations.slice(0, 8).map(c => (
            <a key={c.n} href={c.url} target="_blank" rel="noopener noreferrer" className="sk-answer-source" title={c.url}>
              <img src={favicon(c.url)} alt="" width={14} height={14} />
              <span className="sk-answer-source-host">{c.host}</span>
              <span className="sk-answer-source-n">{c.n}</span>
            </a>
          ))}
          {citations.length > 8 && <span className="sk-answer-more">+{citations.length - 8} more</span>}
        </div>
      )}
      <Markdown text={body} />
      {followups.length > 0 && (
        <div className="sk-related">
          <p className="sk-related-title"><MessageCircleQuestion size={14} aria-hidden />Related</p>
          {followups.map(q => (
            <button key={q} type="button" className="sk-related-q" disabled={!onAsk} onClick={() => onAsk?.(q)}>
              <span>{q}</span><ArrowUpRight size={14} aria-hidden />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** Pictures from the web searches in a run of steps, like Perplexity's image row. */
function SearchImages({ entries }: { entries: AgentEntry[] }) {
  const images: { url: string; alt: string }[] = [];
  for (const e of entries) {
    if (e.type === "tool" && e.tool === "web_search") for (const im of e.images ?? []) if (!images.some(x => x.url === im.url)) images.push(im);
  }
  const [broken, setBroken] = useState<Set<string>>(new Set());
  const shown = images.filter(i => !broken.has(i.url)).slice(0, 5);
  if (shown.length < 2) return null;
  return (
    <div className="sk-search-images" aria-label="Images from the search">
      {shown.map(im => (
        <a key={im.url} href={im.url} target="_blank" rel="noopener noreferrer" title={im.alt || undefined}>
          <img src={im.url} alt={im.alt} loading="lazy" referrerPolicy="no-referrer"
               onError={() => setBroken(b => new Set(b).add(im.url))} />
        </a>
      ))}
    </div>
  );
}

function Entry({ entry, first, waiting, busy, onDecide, onSecure, jobId, shotStamp, shotSite, onAsk, moved }: {
  onAsk?: (q: string) => void;
  /** The person has written since this entry: one-tap follow-ups on it are no longer offered. */
  moved?: boolean;
  entry: AgentEntry; first: boolean; waiting: boolean; busy: boolean; onDecide: (approve: boolean, note?: string) => void;
  onSecure?: (values: Record<string, string> | null, note?: string) => void; jobId?: string; shotStamp?: string; shotSite?: string;
}) {
  switch (entry.type) {
    case "user":
      return <div className={`sk-turn sk-turn-you ${first ? "is-first" : ""}`}><p>{entry.text}</p></div>;
    case "text":
      return <SakerAnswer text={entry.text} onAsk={onAsk} />;
    case "tool":
      return <ToolRow entry={entry} />;
    case "artifact":
      return (
        <div className="sk-artifact-chip">
          {entry.kind === "website" ? <Globe size={16} aria-hidden /> : entry.kind === "sheet" ? <Sheet size={16} aria-hidden />
            : entry.kind === "slides" ? <Presentation size={16} aria-hidden /> : <FileText size={16} aria-hidden />}
          <button type="button" className="sk-artifact-open" onClick={() => openArtifact(entry.id)} title="Open it">
            <strong>{entry.title}</strong><small>{CHIP_LABEL[entry.kind ?? ""] ?? "Document · open to read, edit and share"}</small>
          </button>
          {!entry.kind || entry.kind === "document" || entry.kind === "report" || entry.kind === "memo" ? <button type="button" className="sk-icon-btn" title="Download as Word" aria-label={`Download ${entry.title} as Word`}
                  onClick={() => void workApi.downloadArtifact(entry.id, "docx", entry.title)}><Download size={15} /></button> : null}
          <button type="button" className="sk-icon-btn" aria-label={`Open ${entry.title}`} onClick={() => openArtifact(entry.id)}><ChevronRight size={15} /></button>
        </div>
      );
    case "file": {
      const Icon = entry.kind === "spreadsheet" ? Sheet : entry.kind === "image" ? ImageIcon : entry.kind === "presentation" ? Presentation : FileText;
      if (entry.kind === "video" || entry.kind === "image" || entry.kind === "audio") return <MediaResult entry={entry} />;
      return (
        <div className="sk-artifact-chip sk-file-chip">
          <Icon size={16} aria-hidden />
          <button type="button" className="sk-artifact-open" onClick={() => openFile(entry)} title={`Open ${entry.title}`}>
            <strong>{entry.title}</strong><small>{entry.size ? `${sizeLabel(entry.size)} · open to look inside` : "Open to look inside"}</small>
          </button>
          <button type="button" className="sk-icon-btn" aria-label={`Download ${entry.title}`} title="Download"
                  onClick={() => void workApi.downloadFile(entry.url, entry.title)}><Download size={15} /></button>
        </div>
      );
    }
    case "approval":
      return <ApprovalCard entry={entry} waiting={waiting} busy={busy} onDecide={onDecide} jobId={jobId} shotStamp={shotStamp} shotSite={shotSite} />;
    case "secure_input":
      return <SecureInputCard entry={entry} waiting={waiting} busy={busy} onSecure={onSecure ?? (() => undefined)} />;
    case "question":
      return (
        <div className="sk-card sk-question" data-status={entry.status}>
          <MessageCircleQuestion size={16} aria-hidden /><p>{entry.text}</p>
        </div>
      );
    case "phone_action":
      return <PhoneActionCard entry={entry} />;
    case "connect":
      return isReconnect(entry)
        ? <ReconnectCard entry={entry} onContinue={!moved ? onAsk : undefined} />
        : <ConnectCard entry={entry} onContinue={!moved ? onAsk : undefined} />;
    case "note":
      return <p className="sk-note">{entry.text}</p>;
    case "error":
      return <p className="sk-note sk-note-error"><CircleAlert size={14} aria-hidden />{entry.text}</p>;
    case "limit":
      // Like Claude: the work so far stays, and the person can pick up from here once the limit resets.
      return (
        <div className="sk-card sk-limit" role="status">
          <CircleAlert size={16} aria-hidden />
          <div>
            <p>{entry.text}</p>
            <span>{entry.resets_at ? `${resetText(entry.resets_at)}. Reply then and ${BRAND.ai} carries on from here.` : `Reply later and ${BRAND.ai} carries on from here.`}</span>
          </div>
          <a className="fw-btn fw-btn-quiet" href="#/settings/billing">See plans</a>
        </div>
      );
  }
}

function ToolRow({ entry }: { entry: Extract<AgentEntry, { type: "tool" }> }) {
  const [open, setOpen] = useState(false);
  const panelApi = usePanel();
  const inPanel = panelApi && entry.status !== "running" && (entry.tool === "browser" || entry.tool === "run_python" || entry.tool === "run_command");
  if (inPanel) {
    const Icon = TOOL_ICONS[entry.tool] ?? Search;
    return (
      <div className="sk-tool" data-status={entry.status}>
        <button type="button" className="sk-tool-row" onClick={() => panelApi.show(entry.tool === "browser" ? "browser" : "terminal", entry.id)}
                title={entry.tool === "browser" ? "See this step in the side panel" : "See the code and output in the side panel"}>
          <span className="sk-tool-icon"><Icon size={14} /></span>
          <span className="sk-tool-label">{entry.tool === "browser" ? browserLabel(entry) : entry.label}</span>
          {entry.summary && <span className="sk-tool-summary">{entry.summary}</span>}
          {entry.status === "error" && <CircleAlert size={13} className="sk-tool-err" aria-label="Didn't work" />}
          <Monitor size={13} className="sk-tool-caret" aria-hidden />
        </button>
        {entry.status === "error" && entry.detail && <p className="sk-tool-detail">{entry.detail}</p>}
      </div>
    );
  }
  const Icon = TOOL_ICONS[entry.tool] ?? Search;
  const sources = entry.sources ?? [];
  const brand = TOOL_BRANDS[entry.tool] ?? (entry.app ? connectorApp(entry.app)?.brand : undefined);
  return (
    <div className="sk-tool" data-status={entry.status}>
      <button type="button" className="sk-tool-row" onClick={() => setOpen(v => !v)} aria-expanded={open} disabled={!sources.length && !entry.detail && !entry.helpers?.length}>
        <span className="sk-tool-icon">{entry.status === "running" ? <Loader2 size={14} className="sk-spin" /> : brand ? <BrandIcon brand={brand} size={14} /> : <Icon size={14} />}</span>
        <span className="sk-tool-label">{entry.label}</span>
        {entry.summary && <span className="sk-tool-summary">{entry.summary}</span>}
        {entry.status === "error" && <CircleAlert size={13} className="sk-tool-err" aria-label="Didn't work" />}
        {sources.length > 0 && <span className="sk-favicons" aria-hidden>{sources.slice(0, 4).map(s => <img key={s.url} src={favicon(s.url)} alt="" width={14} height={14} />)}</span>}
        {(sources.length > 0 || entry.detail || !!entry.helpers?.length) && <ChevronRight size={14} className="sk-tool-caret" aria-hidden />}
      </button>
      {open && (
        <div className="sk-tool-detail">
          {entry.detail && <p>{entry.detail}</p>}
          {entry.helpers?.length ? (
            <ol className="sk-helpers">{entry.helpers.map((h, i) => (
              <li key={i} data-status={h.status}>
                <strong>{h.title}</strong>
                <p>{h.answer.length > 400 ? `${h.answer.slice(0, 400)}…` : h.answer}</p>
              </li>
            ))}</ol>
          ) : null}
          {sources.length > 0 && <ul>{sources.map(s => (
            <li key={s.url}><a href={s.url} target="_blank" rel="noopener noreferrer"><img src={favicon(s.url)} alt="" width={14} height={14} />
              <span>{s.title || s.url}</span><small>{host(s.url)}</small></a></li>
          ))}</ul>}
        </div>
      )}
    </div>
  );
}

function ApprovalCard({ entry, waiting, busy, onDecide, jobId, shotStamp, shotSite }: {
  entry: Extract<AgentEntry, { type: "approval" }>; waiting: boolean; busy: boolean; onDecide: (approve: boolean, note?: string) => void;
  jobId?: string; shotStamp?: string; shotSite?: string;
}) {
  const p = entry.params as Record<string, unknown>;
  const list = (v: unknown) => Array.isArray(v) ? v.join(", ") : String(v ?? "");
  const done = { approved: "Approved", declined: "Declined", failed: "Approved, but it didn't go through", cancelled: "Stopped", waiting: "" }[entry.status];
  return (
    <div className={`sk-card sk-approval ${entry.tool === "browser" ? "sk-approval-web" : ""}`} data-status={entry.status}>
      <p className="sk-approval-title">{entry.app && connectorApp(entry.app) ? <BrandIcon brand={connectorApp(entry.app)!.brand} size={15} /> : <Hand size={15} aria-hidden />}{waiting ? `${BRAND.ai} wants to ${entry.label.charAt(0).toLowerCase()}${entry.label.slice(1)}` : entry.label}</p>
      {entry.tool === "send_email" && (
        <dl className="sk-approval-body">
          {p.replying_to ? <><dt>Replying to</dt><dd>{String(p.replying_to)}</dd></> : null}
          <dt>To</dt><dd>{list(p.to)}</dd>
          {list(p.cc) && <><dt>Cc</dt><dd>{list(p.cc)}</dd></>}
          <dt>Subject</dt><dd>{String(p.subject ?? "")}</dd>
          <dt>Message</dt><dd className="sk-pre">{String(p.body ?? "")}</dd>
        </dl>
      )}
      {entry.tool === "create_calendar_event" && (
        <dl className="sk-approval-body">
          <dt>Event</dt><dd>{String(p.summary ?? "")}</dd>
          <dt>When</dt><dd>{when(String(p.start ?? ""))} to {when(String(p.end ?? ""))}</dd>
          {list(p.attendees) && <><dt>Guests</dt><dd>{list(p.attendees)}</dd></>}
        </dl>
      )}
      {entry.app && (
        <dl className="sk-approval-body">
          {Object.entries(p).slice(0, 12).map(([key, value]) => (
            <Fragment key={key}><dt>{key.replace(/_/g, " ")}</dt><dd className="sk-pre sk-clamp">{typeof value === "string" ? value : JSON.stringify(value, null, 2)}</dd></Fragment>
          ))}
        </dl>
      )}
      {entry.tool === "browser" && (
        <div className="sk-approval-browser">
          {(p.text || p.file) ? (
            <dl className="sk-approval-body">
              {p.text ? <><dt>Text</dt><dd className="sk-pre sk-clamp">{String(p.text)}</dd></> : null}
              {p.file ? <><dt>File</dt><dd>{String(p.file)}</dd></> : null}
            </dl>
          ) : null}
          {waiting && jobId && <BrowserView jobId={jobId} stamp={shotStamp ?? ""} live={false} site={shotSite} caption={`What ${BRAND.ai} sees right now`} />}
        </div>
      )}
      {entry.tool === "my_chrome" && p.text ? (
        <dl className="sk-approval-body"><dt>Text</dt><dd className="sk-pre sk-clamp">{String(p.text)}</dd></dl>
      ) : null}
      {(entry.tool === "write_file" || entry.tool === "create_document") && (
        <dl className="sk-approval-body">
          <dt>{entry.tool === "write_file" ? "File" : "Title"}</dt><dd>{String(p.path ?? p.title ?? "")}</dd>
          <dt>Content</dt><dd className="sk-pre sk-clamp">{String(p.content ?? "")}</dd>
        </dl>
      )}
      {waiting ? (
        <div className="sk-approval-actions">
          <button className="fw-btn fw-btn-primary" disabled={busy} onClick={() => onDecide(true)}><Check size={14} aria-hidden />Approve</button>
          <button className="fw-btn" disabled={busy} onClick={() => onDecide(false)}>Decline</button>
        </div>
      ) : <p className="sk-approval-done">{done}</p>}
    </div>
  );
}

/** Saker's browser: the page it's on, refreshed after each step. */
function BrowserView({ jobId, stamp, live, caption, site }: { jobId: string; stamp: string; live: boolean; caption?: string; site?: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [big, setBig] = useState(false);
  useEffect(() => {
    let gone = false; let made: string | null = null;
    workApi.browserShot(jobId).then(url => { if (gone) { URL.revokeObjectURL(url); return; } made = url; setSrc(old => { if (old) URL.revokeObjectURL(old); return url; }); })
      .catch(() => undefined);
    return () => { gone = true; void made; };
  }, [jobId, stamp]);
  if (!src) return null;
  return (
    <figure className="sk-browser" data-big={big || undefined}>
      <div className="sk-browser-bar">
        <span className="sk-browser-dots" aria-hidden><i /><i /><i /></span>
        <span className="sk-browser-url"><Lock size={11} aria-hidden />{site ? host(site) : "Saker's browser"}</span>
        {live && <span className="sk-browser-live"><span />Live</span>}
      </div>
      <button type="button" className="sk-browser-shot" onClick={() => setBig(b => !b)} aria-label={big ? "Make smaller" : "Make bigger"}>
        <img src={src} alt={`What ${BRAND.ai}'s browser shows on ${site ? host(site) : "the page"}`} />
      </button>
      {caption && <figcaption>{caption}</figcaption>}
    </figure>
  );
}

/** A site needs something only the person should type: it goes into the page and nowhere else. */
function SecureInputCard({ entry, waiting, busy, onSecure }: {
  entry: Extract<AgentEntry, { type: "secure_input" }>; waiting: boolean; busy: boolean;
  onSecure: (values: Record<string, string> | null, note?: string) => void;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const filled = entry.fields.every(f => (values[f.ref] ?? "").length > 0);
  const done = { done: "Entered securely", skipped: "You chose to do this another way", failed: "That didn't go in. Saker will look again.", waiting: "" }[entry.status];
  return (
    <div className="sk-card sk-secure" data-status={entry.status}>
      <p className="sk-approval-title"><KeyRound size={15} aria-hidden />{entry.text}</p>
      {waiting ? (
        <form autoComplete="off" onSubmit={e => { e.preventDefault(); if (filled) { onSecure(values); setValues({}); } }}>
          <p className="sk-secure-note"><Lock size={12} aria-hidden />Goes straight into {entry.site || "the site"}. {BRAND.ai} never sees it, and it isn't saved.</p>
          {entry.fields.map((f, i) => (
            <label key={f.ref} className="sk-secure-field">{f.label}
              <input type={f.secret ? "password" : "text"} autoFocus={i === 0} value={values[f.ref] ?? ""} spellCheck={false}
                     autoComplete={/code|otp|verification/i.test(f.label) ? "one-time-code" : "off"} maxLength={2000}
                     onChange={e => setValues(v => ({ ...v, [f.ref]: e.target.value }))} />
            </label>
          ))}
          <div className="sk-approval-actions">
            <button className="fw-btn fw-btn-primary" disabled={busy || !filled}><Lock size={14} aria-hidden />Enter securely</button>
            <button type="button" className="fw-btn" disabled={busy} onClick={() => onSecure(null, "I'll do this part myself")}>I'll do it myself</button>
          </div>
        </form>
      ) : <p className="sk-approval-done">{done}</p>}
    </div>
  );
}

function browserLabel(entry: Extract<AgentEntry, { type: "tool" }>): string {
  const site = entry.url ? host(entry.url) : "";
  return site ? `Browsed ${site}` : "Used the browser";
}

/** While a task loads for the first time: its shape, not a "loading" message. */
function RunSkeleton() {
  return (
    <div className="sk-run sk-run-skeleton" aria-busy="true" aria-label="Loading the task">
      <div className="sk-run-head"><span className="sk-sk sk-sk-title" /></div>
      <div className="sk-thread">
        <span className="sk-sk sk-sk-you" />
        <span className="sk-sk sk-sk-line" /><span className="sk-sk sk-sk-line" style={{ width: "72%" }} /><span className="sk-sk sk-sk-line" style={{ width: "48%" }} />
      </div>
    </div>
  );
}

function host(url: string) { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; } }
function favicon(url: string) { return `https://icons.duckduckgo.com/ip3/${host(url)}.ico`; }
function when(value: string) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function sizeLabel(bytes: number) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}


const CHIP_LABEL: Record<string, string> = {
  website: "Website · open to preview and share",
  sheet: "Spreadsheet · open to edit and share",
  slides: "Slides · open to edit, present and share",
  board: "Whiteboard · open to edit and share",
  motion: "Video · open to play, share and download",
};

/** A video, photo or audio Saker made: shown and playable right in the task, with a download button. */
function MediaResult({ entry }: { entry: { id: string; title: string; kind?: string; url: string; size?: number } }) {
  const [src, setSrc] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const small = (entry.size ?? 0) < 15 * 1024 * 1024;
  const load = () => {
    if (src || loading) return;
    setLoading(true);
    void workApi.fileBlobUrl(entry.url).then(setSrc).catch(() => setFailed(true)).finally(() => setLoading(false));
  };
  useEffect(() => { if (entry.kind === "image" && small) load(); }, [entry.kind, small]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { if (src) URL.revokeObjectURL(src); }, [src]);
  return (
    <figure className="sk-media" data-kind={entry.kind}>
      {src ? (
        entry.kind === "video" ? <video src={src} controls playsInline preload="metadata" />
          : entry.kind === "audio" ? <audio src={src} controls />
          : <img src={src} alt={entry.title} />
      ) : (
        <button type="button" className="sk-media-load" onClick={load} disabled={loading || failed}>
          {loading ? <Loader2 size={18} className="sk-spin" /> : entry.kind === "video" ? <Play size={18} /> : <ImageIcon size={18} />}
          <span>{failed ? "Couldn't load the preview" : loading ? "Loading…" : entry.kind === "video" ? "Play video" : entry.kind === "audio" ? "Play audio" : "Show image"}</span>
        </button>
      )}
      <figcaption>
        <span><strong>{entry.title}</strong>{entry.size ? <small>{sizeLabel(entry.size)}</small> : null}</span>
        <button type="button" className="sk-icon-btn" aria-label={`Download ${entry.title}`} title="Download"
                onClick={() => void workApi.downloadFile(entry.url, entry.title)}><Download size={15} /></button>
      </figcaption>
    </figure>
  );
}


/** Something to do on the person's phone (alarm, timer, calendar event, call, map). In the Android app the button
 *  opens the phone's own app; elsewhere events download for any calendar, calls and maps open their web links. */
/** Like Claude suggesting a connector: one click to connect Google, then back to this task. */
type ConnectEntry = Extract<AgentEntry, { type: "connect" }>;
type ReconnectEntry = Extract<ConnectEntry, { reason: "reconnect" }>;
const isReconnect = (entry: ConnectEntry): entry is ReconnectEntry => entry.reason === "reconnect" && typeof entry.name === "string";

function ConnectCard({ entry, onContinue }: { entry: ConnectEntry; onContinue?: (text: string) => void }) {
  const [state, setState] = useState<"idle" | "busy" | "connected" | "error">("idle");
  const [account, setAccount] = useState<string | null>(null);
  useEffect(() => {
    workApi.google().then(g => { if (g.connected) { setState("connected"); setAccount(g.account); } }).catch(() => undefined);
  }, []);
  async function connect() {
    setState("busy");
    try {
      try { sessionStorage.setItem("saker_after_connect", window.location.hash); } catch { /* not kept */ }
      window.location.assign((await workApi.connectGoogle()).authorize_url);
    } catch { setState("error"); }
  }
  return (
    <div className="sk-card sk-connect-card">
      <BrandIcon brand="google" size={22} />
      <div>
        <strong>{state === "connected" ? "Google is connected" : "Connect Google"}</strong>
        <small>{state === "connected" ? `${account ?? "Your account"}${onContinue ? "" : " · ask Saker to continue"}` : `So Saker can ${entry.reason}. Sending or creating anything still waits for your OK.`}</small>
      </div>
      {state === "connected" && onContinue && <ContinueButton app="Google" onContinue={onContinue} />}
      {state !== "connected" && (
        <button type="button" className="fw-btn fw-btn-primary" disabled={state === "busy"} onClick={() => void connect()}>
          {state === "busy" ? "Opening Google…" : state === "error" ? "Try again" : "Connect"}</button>
      )}
    </div>
  );
}

/** A connected app's sign-in expired mid-task. Signing in again happens in Saker Code (which keeps the keys), in a
 *  new tab so this task stays put; when the person comes back, the card checks and says whether it worked. */
function ReconnectCard({ entry, onContinue }: { entry: ReconnectEntry; onContinue?: (text: string) => void }) {
  const [state, setState] = useState<"idle" | "opening" | "waiting" | "connected" | "error">("idle");
  const known = connectorApp(entry.app);
  const check = useCallback(() => {
    workApi.toolServers()
      .then(r => { if (r.servers.some(s => s.name === entry.app)) setState("connected"); else setState(s => (s === "opening" ? "waiting" : s)); })
      .catch(() => undefined);
  }, [entry.app]);
  useEffect(() => {
    if (state !== "waiting" && state !== "opening") return;
    const onFocus = () => { if (document.visibilityState === "visible") check(); };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onFocus);
    return () => { window.removeEventListener("focus", onFocus); document.removeEventListener("visibilitychange", onFocus); };
  }, [state, check]);
  async function reconnect() {
    setState("opening");
    const path = known ? `/app/customize/tools?connect=${encodeURIComponent(known.id)}&from=saker` : "/app/customize/tools";
    const tab = window.open("", "_blank");
    try {
      const url = await handoffToCode(path);
      if (tab) { tab.opener = null; tab.location.href = url; } else window.location.assign(url);
      setState("waiting");
    } catch {
      const url = `${BRAND.codeUrl.replace(/\/$/, "")}${path}`;
      if (tab) { tab.opener = null; tab.location.href = url; setState("waiting"); } else setState("error");
    }
  }
  const done = state === "connected";
  return (
    <div className="sk-card sk-connect-card" data-state={state} role="group" aria-label={`Reconnect ${entry.name}`}>
      <BrandIcon brand={known?.brand ?? ""} size={22} />
      <div>
        <strong>{done ? `${entry.name} is connected again` : `Reconnect ${entry.name}`}</strong>
        <small aria-live="polite">{done ? (onContinue ? "Saker picks up where it stopped." : "Ask Saker to continue and it picks up where it stopped.")
          : state === "waiting" ? `Sign in on the tab that opened, then come back here.`
          : state === "error" ? "Couldn't open the sign-in page. Check your connection and try again."
          : `${entry.name}'s sign-in expired, so Saker stopped before using it. Nothing was changed.`}</small>
      </div>
      {!done && (
        <button type="button" className="fw-btn fw-btn-primary fw-btn-small" disabled={state === "opening"} onClick={() => void reconnect()}>
          {state === "opening" ? <Loader2 size={14} className="sk-spin" aria-hidden /> : null}
          {state === "waiting" ? "Open again" : state === "error" ? "Try again" : "Reconnect"}
        </button>
      )}
      {done && (onContinue ? <ContinueButton app={entry.name} onContinue={onContinue} /> : <Check size={18} className="sk-connect-ok" aria-hidden />)}
    </div>
  );
}

/** After connecting an app: one tap and Saker carries on with the task where it stopped. */
function ContinueButton({ app, onContinue }: { app: string; onContinue: (text: string) => void }) {
  const [sent, setSent] = useState(false);
  if (sent) return <Check size={18} className="sk-connect-ok" aria-label="Continuing" />;
  return (
    <button type="button" className="fw-btn fw-btn-primary fw-btn-small" onClick={() => { setSent(true); onContinue(`${app} is connected now. Continue where you stopped.`); }}>
      Continue
    </button>
  );
}

function PhoneActionCard({ entry }: { entry: Extract<AgentEntry, { type: "phone_action" }> }) {
  const Icon = { alarm: AlarmClock, timer: Timer, calendar_event: CalendarPlus, call: Phone, map: MapPin }[entry.action] ?? CalendarPlus;
  const app = inStoreApp();
  function downloadIcs() {
    if (!entry.ics) return;
    const url = URL.createObjectURL(new Blob([entry.ics], { type: "text/calendar" }));
    const a = document.createElement("a");
    a.href = url; a.download = `${entry.title.replace(/[^\p{L}\p{N} ._-]+/gu, "").trim().slice(0, 60) || "event"}.ics`;
    document.body.appendChild(a); a.click(); a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  let action: React.ReactElement | null;
  if (app) action = <a className="fw-btn fw-btn-primary fw-btn-small" href={entry.link}>{entry.button}</a>;
  else if (entry.action === "calendar_event") action = <button type="button" className="fw-btn fw-btn-primary fw-btn-small" onClick={downloadIcs}>{entry.button}</button>;
  else if (entry.action === "call" && entry.tel) action = <a className="fw-btn fw-btn-primary fw-btn-small" href={`tel:${entry.tel}`}>{entry.button}</a>;
  else if (entry.action === "map" && entry.web) action = <a className="fw-btn fw-btn-primary fw-btn-small" href={entry.web} target="_blank" rel="noopener">{entry.button}</a>;
  else action = null;
  return (
    <div className="sk-card sk-phone-card">
      <Icon size={18} aria-hidden />
      <div><strong>{entry.title}</strong><span>{entry.summary}</span>
        {!action && <small>Open this task in the Saker app on your Android phone to set it.</small>}</div>
      {action}
    </div>
  );
}

// While an answer streams in, a half-written "**bold" or "`code" would flash as raw symbols. Hide a dangling
// opener at the very end until its partner arrives, like Claude does.
function settleDraft(text: string): string {
  const fences = (text.match(/^```/gm) || []).length;
  if (fences % 2 === 1) return text; // inside a code block: show it as it is
  return text.replace(/(\*\*|\*|__|`)\s*$/, "").replace(/(^|\s)(\*\*|__)(?=[^*_\n]*$)/, "$1");
}


type Queued = { jobId: string; text: string; model?: string; style?: string; research?: boolean; attachments: Attachment[] };

// Your next message, waiting for Saker to finish this answer. Take it back to change it, or remove it.
function QueuedMessage({ text, files, onEdit, onRemove }: { text: string; files: string[]; onEdit: () => void; onRemove: () => void }) {
  return (
    <section className="sk-queued" aria-label="Your next message, sent when this answer is done">
      <div className="sk-queued-head">
        <Timer size={13} aria-hidden /><span>Sends when {BRAND.ai} is done</span>
        <span className="sk-queued-actions">
          <button type="button" className="sk-action" onClick={onEdit} aria-label="Edit your next message" title="Edit"><PenLine size={14} /></button>
          <button type="button" className="sk-action" onClick={onRemove} aria-label="Remove your next message" title="Remove"><X size={14} /></button>
        </span>
      </div>
      <p>{text}</p>
      {files.length > 0 && (
        <ul className="sk-queued-files" aria-label="Files with it">
          {files.map(name => <li key={name}><Paperclip size={12} aria-hidden />{name}</li>)}
        </ul>
      )}
    </section>
  );
}
