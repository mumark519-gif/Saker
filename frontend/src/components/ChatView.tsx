import { useEffect, useId, useRef, useState } from "react";
import { deferredView } from "./DeferredView";
import { ApiError, Message, type WorkflowRun, type WorkJob, attachDocumentToChat, automaticallyRouteConversationWork, createChat, getHelp, listChats, getChatMessages, getConversationContext, setConversationCompany, setConversationNewsStory, streamChat, uploadDocumentFile } from "../lib/api";
import { Icon } from "./ProductView";
import ConversationWorkHistory from "./ConversationWorkHistory";
import ChatRoutingControl from "./ChatRoutingControl";
import ChatSources from "./ChatSources";
import type { ChatSource } from "../lib/chatProtocol";
import { createConversationScroll } from "../lib/conversationScroll";
import { recoverPartialResponse } from "../lib/chatRecovery";
import { inferComposerPlan } from "../lib/composerIntent";
import type { ProductSurface } from "../app/App";

const extensions = [".pdf", ".docx", ".txt", ".csv"];
const loadResponseContent = () => import("./ResponseContent");
const ResponseContent = deferredView(loadResponseContent, "response formatting", props =>
  <div className="response-pending" aria-busy="true">{props.text}</div>, props =>
  <div className="response-pending">{props.text}</div>);

function renderMessage(text: string, onFinanceRun?: (id: string) => void) {
  return <ResponseContent text={text} onFinanceRun={onFinanceRun} />;
}

export default function ChatView({ chatId, onChatCreated, onMenuClick, onNavigate, username, onFinanceRun, financeSymbol, onClearFinanceContext, newsStoryId, onClearNewsContext, onWorkRun, refreshKey = 0 }: {
  chatId: number | null;
  onChatCreated: (id: number) => void;
  onMenuClick: () => void;
  onNavigate: (surface: ProductSurface) => void;
  username: string;
  onFinanceRun: (id: string) => void;
  financeSymbol?: string | null;
  onClearFinanceContext?: () => void;
  newsStoryId?: string | null;
  onClearNewsContext?: () => void;
  onWorkRun: (id:string) => void;
  refreshKey?: number;
}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [streamText, setStreamText] = useState("");
  const [streamWorkflow, setStreamWorkflow] = useState<WorkflowRun | null>(null);
  const [streamSources, setStreamSources] = useState<ChatSource[]>([]);
  const [route, setRoute] = useState<{ provider: string; model: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [attachments, setAttachments] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);
  const [draggingFiles, setDraggingFiles] = useState(false);
  const [copied, setCopied] = useState<number | null>(null);
  async function copyResponse(text: string, index: number) {
    const generation = workSubmissionGeneration.current;
    setCopied(null);
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(text);
      if (generation === workSubmissionGeneration.current) setCopied(index);
    } catch {
      if (generation === workSubmissionGeneration.current) setError("Could not copy this response. Select the text and copy it manually, or allow clipboard access and try again.");
    }
  }
  const [liked, setLiked] = useState<Record<number, "up" | "down" | undefined>>({});
  const [plusOpen, setPlusOpen] = useState(false);
  const [modulesOpen, setModulesOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [helpLoading, setHelpLoading] = useState(false);
  const [helpText, setHelpText] = useState("");
  const helpTitleId = useId();
  const helpCloseButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (helpOpen) helpCloseButton.current?.focus();
  }, [helpOpen]);
  const [incognito, setIncognito] = useState(false);
  const [webForced, setWebForced] = useState(false);
  const [workMissing, setWorkMissing] = useState<string[]>([]);
  const [createdWork,setCreatedWork]=useState<WorkJob|null>(null);
  const [chatProjectId, setChatProjectId] = useState<string | null>(null);
  const [workSubmitting,setWorkSubmitting]=useState(false);
  const [backgroundWork,setBackgroundWork]=useState<{chatId:number|null;active:boolean}>({chatId:null,active:false});
  const sendPending=useRef(false);
  const workSubmissionGeneration=useRef(0);
  const [selectedProvider, setSelectedProvider] = useState<string | undefined>(undefined);
  const [conversationTitle, setConversationTitle] = useState("New conversation");
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (chatId == null) {
      setConversationTitle("New conversation");
      return;
    }
    let cancelled = false;
    void listChats()
      .then((chats) => {
        if (cancelled) return;
        const found = chats.find((chat) => chat.id === chatId);
        setConversationTitle((found?.title || "").trim() || "Untitled chat");
        setChatProjectId(found?.project_id || null);
      })
      .catch(() => {
        if (!cancelled) {
          setConversationTitle("Conversation");
          setChatProjectId(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [chatId, refreshKey]);
  const conversationScroll = useRef(createConversationScroll());
  const [showLatest, setShowLatest] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const dragDepthRef = useRef(0);
  const areaRef = useRef<HTMLTextAreaElement>(null);
  function editMessage(text: string) {
    if (composerActive || loading || draft.trim()) return;
    setDraft(text);
    areaRef.current?.focus();
  }
  const abortRef = useRef<AbortController | null>(null);
  const [storedFinanceSymbol,setStoredFinanceSymbol]=useState<string|null>(null);
  const [storedNewsStoryId,setStoredNewsStoryId]=useState<string|null>(null);
  const [contextReady,setContextReady]=useState(true);
  const [contextBusy,setContextBusy]=useState(false);
  const [chatLoadRetry,setChatLoadRetry]=useState(0);
  const contextGeneration=useRef(0);
  const newlyCreatedChat=useRef<number|null>(null);
  const effectiveFinanceSymbol=financeSymbol || (incognito?null:storedFinanceSymbol);
  const effectiveNewsStoryId=newsStoryId || (incognito?null:storedNewsStoryId);

  const firstName = (localStorage.getItem("falcon_display_name") || username || "there").split(/[._-]/)[0];
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : hour < 22 ? "Good evening" : "Good night";

  useEffect(() => {
    let live=true;
    if(newlyCreatedChat.current!==chatId) {
      workSubmissionGeneration.current++;
      abortRef.current?.abort(); abortRef.current=null;
      sendPending.current=false;
      setStreaming(false);setWorkSubmitting(false);setUploading(false);
      setStreamText("");setStreamWorkflow(null);setStreamSources([]);setRoute(null);
      setCopied(null);setLiked({});setError(null);
    }
    contextGeneration.current++;
    setStoredFinanceSymbol(null);setStoredNewsStoryId(null);setContextBusy(false);setCreatedWork(null);
    if (chatId == null) { setMessages([]); setError(null);setContextReady(true);setLoading(false); return; }
    if(newlyCreatedChat.current===chatId){
      newlyCreatedChat.current=null;setContextReady(true);setLoading(false);return;
    }
    setLoading(true);setContextReady(false);
    // Load formatting alongside history, not after the API response has arrived.
    // Failures remain recoverable through the existing deferred-view boundary.
    void loadResponseContent().catch(() => {});
    void Promise.all([getChatMessages(chatId),incognito?Promise.resolve({finance_symbol:null,news_story_id:null}):getConversationContext(chatId)])
      .then(([messages,context])=>{if(live){setMessages(messages);setStoredFinanceSymbol(context.finance_symbol);setStoredNewsStoryId(context.news_story_id);setContextReady(true);}})
      .catch(e=>{if(live)setError(e instanceof Error?e.message:"Could not load conversation context.");})
      .finally(()=>{if(live)setLoading(false);});
    return ()=>{live=false;contextGeneration.current++;};
  }, [chatId,chatLoadRetry,incognito]);

  useEffect(() => () => {
    workSubmissionGeneration.current++;
    abortRef.current?.abort();
  }, []);

  const clearCompanyContext=async()=>{
    if(contextBusy||streaming||workSubmitting)return;
    const generation=contextGeneration.current;
    setContextBusy(true);
    try {
      if(chatId!==null&&!incognito)await setConversationCompany(chatId,null);
      if(generation!==contextGeneration.current)return;
      if(!incognito)setStoredFinanceSymbol(null);
      onClearFinanceContext?.();
    }catch(e){if(generation===contextGeneration.current)setError(e instanceof Error?e.message:"Could not clear company context.");}
    finally{if(generation===contextGeneration.current)setContextBusy(false);}
  };

  const clearNewsContext=async()=>{
    if(contextBusy||streaming||workSubmitting)return;
    const generation=contextGeneration.current;
    setContextBusy(true);
    try {
      if(chatId!==null&&!incognito)await setConversationNewsStory(chatId,null);
      if(generation!==contextGeneration.current)return;
      if(!incognito)setStoredNewsStoryId(null);
      onClearNewsContext?.();
    }catch(e){if(generation===contextGeneration.current)setError(e instanceof Error?e.message:"Could not clear News context.");}
    finally{if(generation===contextGeneration.current)setContextBusy(false);}
  };

  useEffect(() => {
    conversationScroll.current.reset();
    setShowLatest(false);
  }, [chatId, incognito]);

  useEffect(() => {
    if (loading || !listRef.current) return;
    setShowLatest(!conversationScroll.current.follow(listRef.current));
  }, [messages, streamText, streaming, loading]);

  useEffect(() => {
    const list = listRef.current;
    if (!list || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      setShowLatest(!conversationScroll.current.follow(list));
    });
    observer.observe(list);
    return () => observer.disconnect();
  }, [loading, chatId, messages.length]);

  const composerActive = streaming || uploading || workSubmitting || (!incognito && backgroundWork.chatId===chatId && backgroundWork.active);

  useEffect(() => {
    const el = areaRef.current;
    if (!el) return;
    el.style.height = "auto";
    if (!composerActive) el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }, [draft, composerActive]);

  useEffect(() => {
    if (!composerActive) return;
    setPlusOpen(false);
    setModulesOpen(false);
  }, [composerActive]);

  useEffect(() => {
    const close = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest(".plus-picker, .module-picker, .more-picker")) return;
      setPlusOpen(false); setModulesOpen(false); setMoreOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const empty = chatId == null && !messages.length && !streaming;

  const openHelp = async () => {
    setMoreOpen(false);
    setHelpOpen(true);
    setHelpLoading(true);
    try {
      const data = await getHelp();
      setHelpText((data.articles || []).map(article => `${article.title}\n${article.body}`).join("\n\n"));
    } catch {
      setHelpText("Could not load Falcon Help. Close this dialog and try again.");
    } finally {
      setHelpLoading(false);
    }
  };

  const send = async (value: string) => {
    const trimmed = value.trim();
    if (!trimmed || sendPending.current || streaming || workSubmitting || uploading || loading || !contextReady || contextBusy) return;
    sendPending.current=true;
    const submissionGeneration=workSubmissionGeneration.current;
    const currentSubmission = () => submissionGeneration === workSubmissionGeneration.current;
    try {
    setError(null);
    const plan = typeof inferComposerPlan === "function"
      ? inferComposerPlan(trimmed)
      : { web: false, cowork: false, actions: [] as Array<"Research" | "Analyze" | "Create"> };
    const preferWork = plan.cowork === true;
    let id = chatId;

    if (id == null && incognito) id = 0;
    if (id == null) {
      try {
        const chat = await createChat(trimmed.slice(0, 60));
        if (!currentSubmission()) return;
        id = chat.chat_id;
        newlyCreatedChat.current=id;
        onChatCreated(id);
      } catch (e) {
        if (currentSubmission()) setError(e instanceof ApiError ? e.message : "Could not start chat.");
        return;
      }
    }

    if (attachments.length) {
      setUploading(true);
      try {
        for (const file of attachments) {
          const uploaded = await uploadDocumentFile(file);
          if (!currentSubmission()) return;
          await attachDocumentToChat(id, uploaded.id);
          if (!currentSubmission()) return;
        }
        setAttachments(current => current.filter(file => !attachments.includes(file)));
      } catch (e) {
        if (!currentSubmission()) return;
        setError(e instanceof ApiError ? e.message : "Upload failed.");
        setUploading(false);
        return;
      }
      setUploading(false);
    }

    // Only await Work admission when the bar is on Work or the message clearly asks for an outcome.
    if (!incognito && attachments.length === 0 && preferWork) {
      try {
        const decision = await automaticallyRouteConversationWork(id, trimmed, {
          finance_symbol: effectiveFinanceSymbol || null, news_story_id: effectiveNewsStoryId || null,
        }, chatProjectId || undefined);
        if (!currentSubmission()) return;
        if (decision.route === "work" && decision.job) {
          setMessages(items => [...items, { role: "user", message: trimmed }]);
          setCreatedWork(decision.job);
          setWorkMissing([]);
          setDraft(current => current === value ? "" : current);
          return;
        }
        if (decision.reason === "missing_information") {
          setWorkMissing(Array.isArray(decision.missing) ? decision.missing : []);
          // Stay in chat so Falcon can ask only the essential fields.
        }
      } catch (e) {
        // Automatic Work is an enhancement. Entitlement, quota, or transient
        // admission failures must never prevent the user from getting a reply.
        console.info("Automatic Work admission unavailable; continuing in chat.", e);
      }
    }
    if (!currentSubmission()) return;
    setMessages(items => [...items, { role: "user", message: trimmed }]);
    setDraft(current => current === value ? "" : current);
    setStreaming(true);
    setStreamText("");
    setStreamWorkflow(null);
    setStreamSources([]);
    setRoute(null);
    abortRef.current?.abort();
    abortRef.current = new AbortController();
    let collected = "";
    let routing: { provider: string; model: string } | null = null;
    let workflow: WorkflowRun | null = null;
    let sources: ChatSource[] = [];

    try {
      const full = await streamChat(id, trimmed, delta => {
        if (!currentSubmission()) return;
        collected += delta;
        setStreamText(collected);
      }, info => {
        if (!currentSubmission()) return;
        routing = info; setRoute(info);
      }, incognito, {
        provider: selectedProvider,
        signal: abortRef.current.signal,
        mode: "chat",
        web_enabled: plan.web || webForced,
        finance_symbol: effectiveFinanceSymbol || undefined,
        news_story_id: effectiveNewsStoryId || undefined,
        actions: plan.actions,
        onWorkflow: (run) => { if(currentSubmission()){workflow = run; setStreamWorkflow(run);} },
        onSources: (value) => { if(currentSubmission()){sources = value; setStreamSources(value);} },
      });
      if (!currentSubmission()) return;
      setMessages(items => [...items, { role: "assistant", message: full, routing, workflow_run: workflow, sources }]);
      setWebForced(false);
    } catch (e) {
      if (!currentSubmission()) return;
      const aborted = (e instanceof DOMException || e instanceof Error) && e.name === "AbortError";
      const partial = recoverPartialResponse(collected, aborted ? "stopped" : "interrupted", routing, workflow);
      if (partial) setMessages(items => [...items, { ...partial, sources }]);
      if (!aborted) {
        setError(e instanceof ApiError ? e.message : "Falcon could not respond. Try again.");
        setDraft(current => current || trimmed);
      }
    } finally {
      if (currentSubmission()) {
        setStreaming(false);
        setStreamText("");
        abortRef.current = null;
      }
    }
    }finally{if(currentSubmission())sendPending.current=false;}
  };

  const stop = () => abortRef.current?.abort();

  const voice = () => {
    const Recognition = (window as unknown as { SpeechRecognition?: new () => any; webkitSpeechRecognition?: new () => any }).SpeechRecognition
      || (window as unknown as { webkitSpeechRecognition?: new () => any }).webkitSpeechRecognition;
    if (!Recognition) { setError("Voice input is not supported by this browser."); return; }
    const recognition = new Recognition();
    recognition.lang = navigator.language || "en-US";
    recognition.onresult = (event: any) => setDraft(v => `${v}${v ? " " : ""}${event.results?.[0]?.[0]?.transcript || ""}`);
    recognition.onerror = () => setError("Microphone permission is required.");
    recognition.start();
  };

  const selectFiles = (files: File[]) => {
    const good = files.filter(file => extensions.some(ext => file.name.toLowerCase().endsWith(ext)));
    if (good.length !== files.length) setError("Falcon accepts PDF, DOCX, TXT and CSV documents here.");
    setAttachments(items => [...items, ...good]);
  };

  const onFileDragEnter = (event: React.DragEvent<HTMLDivElement>) => {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    dragDepthRef.current += 1;
    setDraggingFiles(true);
  };

  const onFileDragLeave = (event: React.DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
    if (dragDepthRef.current === 0) setDraggingFiles(false);
  };

  const onFileDrop = (event: React.DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    dragDepthRef.current = 0;
    setDraggingFiles(false);
    selectFiles(Array.from(event.dataTransfer.files));
  };

  const draftPlan = inferComposerPlan(draft);
  const composer = (
    <div className="composer-wrap" onDragEnter={onFileDragEnter} onDragOver={event => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); }} onDragLeave={onFileDragLeave} onDrop={onFileDrop}>
      {!empty && !loading && showLatest && <div className="chat-jump-latest">
        <button className="soft-button" aria-label="Jump to latest messages" onClick={() => {
          if (!listRef.current) return;
          conversationScroll.current.resume(listRef.current);
          setShowLatest(false);
        }}>Jump to latest ↓</button>
      </div>}
      <div className={`composer${composerActive ? " is-active" : ""}${draggingFiles ? " is-dragging" : ""}`} data-state={composerActive ? "active" : "idle"}>
        {draggingFiles && <div className="composer-drop-hint" aria-live="polite">Drop PDF, DOCX, TXT or CSV files here</div>}
        {attachments.length > 0 && (
          <div className="attachment-strip">
            {attachments.map((file, index) => (
              <span key={`${file.name}-${index}`}><Icon name="file" size={13} />{file.name}<button aria-label={`Remove ${file.name}`} onClick={() => setAttachments(items => items.filter((_, i) => i !== index))}>×</button></span>
            ))}
          </div>
        )}
        {incognito && <div className="composer-notice"><span>◌</span> Private chat — memory will not be used or saved <button onClick={() => setIncognito(false)}>Turn off</button></div>}
        {workMissing.length > 0 && <div className="composer-notice" role="status">
          <Icon name="spark" size={13} />
          <span>Need {workMissing.join(", ")} before Falcon can start durable Work.</span>
          <button type="button" onClick={() => setWorkMissing([])}>Dismiss</button>
        </div>}
        {createdWork&&<div className="composer-notice" role="status">Work started · {createdWork.lifecycle || createdWork.status}
          {createdWork.kind==="coding_v1"&&<button type="button" onClick={()=>onNavigate("code")}>Open Falcon Code →</button>}
          <button type="button" onClick={()=>onWorkRun(createdWork.id)}>Review run →</button></div>}
        <ConversationWorkHistory chatId={chatId} privateMode={incognito} newRun={createdWork} onOpen={onWorkRun} onRunningChange={setBackgroundWork} />
        {!contextReady&&!loading&&<div className="composer-notice">Conversation context could not be restored.
          <button type="button" onClick={()=>setChatLoadRetry(value=>value+1)}>Retry conversation</button></div>}
        {effectiveFinanceSymbol && <div className="composer-notice">Finance context: {effectiveFinanceSymbol} · sourced data is resolved when you send
          <button type="button" disabled={contextBusy||streaming||workSubmitting} onClick={()=>void clearCompanyContext()}>{contextBusy?"Removing…":"Remove"}</button></div>}
        {effectiveNewsStoryId && <div className="composer-notice">News story context · publisher headline and excerpt, with source attribution
          <button type="button" disabled={contextBusy||streaming||workSubmitting} onClick={()=>void clearNewsContext()}>{contextBusy?"Removing…":"Remove"}</button></div>}
        {(draftPlan.note || webForced) && (
          <div className="composer-notice" aria-live="polite">
            <Icon name={draftPlan.cowork ? "task" : "spark"} size={13} />
            <span>
              {draftPlan.note ? `${draftPlan.note} ` : ""}
              {webForced ? "Web search on. " : ""}
              Falcon asks before a booking, application, or send.
            </span>
            {webForced && <button type="button" onClick={() => setWebForced(false)}>Clear</button>}
          </div>
        )}
        <textarea
          ref={areaRef}
          aria-label={composerActive ? "Draft a follow-up for Falcon" : "Message Falcon"}
          value={draft}
          onFocus={() => { void loadResponseContent().catch(() => {}); }}
          onChange={e => setDraft(e.target.value)}
          onPaste={event => {
            const files = Array.from(event.clipboardData.files);
            if (files.length) { event.preventDefault(); selectFiles(files); }
          }}
          onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(draft); } }}
          rows={1}
          wrap={composerActive ? "off" : "soft"}
          placeholder={composerActive ? "Reply…" : "How can I help you today?"}
        />
        <div className="composer-tools">
          <div className="composer-left">
            <div className="plus-picker">
              <button className="composer-icon-button" aria-label="Add to chat" aria-expanded={plusOpen} onClick={() => { setPlusOpen(v => !v); setModulesOpen(false); setMoreOpen(false); }}>
                <Icon name="plus" size={18} />
              </button>
              {plusOpen && (
                <div className="plus-menu claude-plus" role="menu">
                  <button type="button" onClick={() => { fileRef.current?.click(); setPlusOpen(false); }}>
                    <span className="plus-icon-well" aria-hidden="true"><Icon name="file" size={18} /></span>
                    <span><strong>Add files</strong><small>PDF, DOCX, TXT, CSV</small></span>
                  </button>
                  <button type="button" onClick={() => { onNavigate("projects"); setPlusOpen(false); }}>
                    <span className="plus-icon-well" aria-hidden="true"><Icon name="folder" size={18} /></span>
                    <span><strong>Add from Project</strong><small>Use project files and instructions</small></span>
                  </button>
                  <button type="button" className={webForced ? "selected" : ""} onClick={() => { setWebForced(v => !v); setPlusOpen(false); }}>
                    <span className="plus-icon-well" aria-hidden="true"><Icon name="globe" size={18} /></span>
                    <span><strong>Web search</strong><small>{webForced ? "On for this message" : "Search when the answer needs the live web"}</small></span>
                    {webForced && <b>On</b>}
                  </button>
                  <button type="button" onClick={() => { onNavigate("research"); setPlusOpen(false); }}>
                    <span className="plus-icon-well" aria-hidden="true"><Icon name="search" size={18} /></span>
                    <span><strong>Deep research</strong><small>Multi-source investigation with citations</small></span>
                  </button>
                  <button type="button" onClick={() => { onNavigate("skills"); setPlusOpen(false); }}>
                    <span className="plus-icon-well" aria-hidden="true"><Icon name="spark" size={18} /></span>
                    <span><strong>Skills & connectors</strong><small>Customize · Agents live here too</small></span>
                  </button>
                  <button type="button" onClick={() => { onNavigate("artifacts"); setPlusOpen(false); }}>
                    <span className="plus-icon-well" aria-hidden="true"><Icon name="image" size={18} /></span>
                    <span><strong>Create an image</strong><small>Saved to Library when a provider is configured</small></span>
                  </button>
                </div>
              )}
            </div>
          </div>
          <div className="composer-right">
            {!composerActive && <ChatRoutingControl open={modulesOpen} selected={selectedProvider}
              onToggle={() => { setModulesOpen(value => !value); setPlusOpen(false); setMoreOpen(false); }}
              onSelect={provider => { setSelectedProvider(provider); setModulesOpen(false); }} />}
            {!composerActive && <button className="voice-button" onClick={voice} aria-label="Voice input"><Icon name="mic" size={17} /></button>}
            {streaming
              ? <button className="send-button stop" onClick={stop} aria-label="Stop generating"><Icon name="stop" size={14} /></button>
              : <button className="send-button" disabled={!draft.trim() || workSubmitting || uploading || loading || !contextReady || contextBusy} onClick={() => void send(draft)} aria-label="Send message"><Icon name="send" size={16} /></button>}
          </div>
        </div>
      </div>
      <div className="composer-footer"><span>Falcon can make mistakes. Check important information.</span></div>
      <input ref={fileRef} type="file" hidden multiple accept=".pdf,.docx,.txt,.csv" onChange={e => { selectFiles(Array.from(e.target.files || [])); e.target.value = ""; }} />
    </div>
  );

  return (
    <div className={`chat-column${empty ? " chat-empty-mode" : ""}`}>
      <header className="chat-topbar">
        <button className="mobile-menu-btn" onClick={onMenuClick} aria-label="Open navigation"><span /><span /><span /></button>
        {!empty && <div className="chat-page-title"><strong>{conversationTitle}</strong></div>}
        <div className="chat-top-actions">
          <div className="more-picker">
            <button className="more-top-button" onClick={() => { setMoreOpen(v => !v); setModulesOpen(false); setPlusOpen(false); }} aria-label="More options" aria-expanded={moreOpen}>⋯</button>
            {moreOpen && (
              <div className="more-menu" aria-label="Conversation and account options">
                <section className="more-menu-group" aria-label="Conversation">
                  <div className="menu-caption">Conversation</div>
                  <button type="button" onClick={() => { setMoreOpen(false); setIncognito(value => !value); }}>
                    <span><strong>{incognito ? "Exit private chat" : "Private / Incognito"}</strong><small>{incognito ? "Memory can be used again" : "Memory will not be used or saved"}</small></span>
                  </button>
                  <button type="button" onClick={() => { setMoreOpen(false); void openHelp(); }}>
                    <span><strong>Help</strong><small>How Falcon works</small></span>
                  </button>
                </section>
                <section className="more-menu-group" aria-label="Account">
                  <div className="menu-caption">Account</div>
                  <button type="button" onClick={() => { setMoreOpen(false); onNavigate("settings"); }}>
                    <span><strong>Settings</strong><small>Account and interface preferences</small></span>
                  </button>
                </section>
              </div>
            )}
          </div>
        </div>
      </header>

      {helpOpen && (
        <div className="help-overlay" onMouseDown={() => setHelpOpen(false)}>
          <div className="help-panel" role="dialog" aria-modal="true" aria-labelledby={helpTitleId}
            onMouseDown={event => event.stopPropagation()}
            onKeyDown={event => { if (event.key === "Escape") { event.stopPropagation(); setHelpOpen(false); } }}>
            <div className="help-head"><strong id={helpTitleId}>Falcon Help</strong>
              <button ref={helpCloseButton} aria-label="Close Falcon Help" onClick={() => setHelpOpen(false)}>×</button>
            </div>
            <pre>{helpLoading ? "Loading help…" : helpText}</pre>
          </div>
        </div>
      )}

      {loading ? (
        <div className="chat-loading"><i /><i className="wide" /><i /></div>
      ) : empty ? (
        <div className="chat-empty">
          <h1 className="claude-greeting"><span className="greeting-mark" aria-hidden="true"><svg viewBox="0 0 40 40"><path d="M8 25.5c5.8-.8 9.7-3.4 11.8-7.8 2.1-4.4 5.9-7.2 11.4-8.2-1.2 3.2-1.4 6.1-.6 8.6 1 3.1 3 5.2 5.8 6.3-4.6 2.1-8.7 2.1-12.2 0-3.2 4.7-8.5 7.1-16.2 7.1 2.1-1.7 3.8-3.7 5.2-6Z" fill="currentColor"/><path d="M19.7 17.7c3.5.1 6.7-.8 9.6-2.7" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" opacity=".55"/></svg></span>{greeting}, {firstName}</h1>
          <p className="home-subtitle">Ask anything. Switch products from the Falcon logo when you need Code, Work, Finance, News or Maps.</p>
        </div>
      ) : (
        <div className="message-list" ref={listRef} onScroll={event => {
          setShowLatest(!conversationScroll.current.observe(event.currentTarget));
        }}>
          {messages.map((message, index) => (
            <article className={`message-block ${message.role}`} key={message.id ?? index}>
              {message.role === "assistant" && (
                <div className="message-author">
                  <span className="falcon-mini">F</span>
                  <strong>Falcon</strong>
                  {message.routing && <span className="route-tag">{message.routing.model}</span>}
                </div>
              )}
              <div className="message-content">{renderMessage(message.message, onFinanceRun)}</div>
              {message.role === "assistant" && <ChatSources value={message.sources} />}
              {message.response_state && <p className="response-interrupted" role="status">
                {message.response_state === "stopped" ? "Generation stopped." : "Connection interrupted."} This partial response may be incomplete and is not a verified result.
              </p>}
              {message.role === "user" && <div className="message-actions">
                <button type="button" disabled={composerActive || loading || Boolean(draft.trim())}
                  title={draft.trim() ? "Finish or clear your current draft first." : "Edit a copy in the composer. Sending adds a new message; the original remains in history."}
                  onClick={() => editMessage(message.message)}>Edit and resend</button>
              </div>}
              {message.workflow_run && !message.message.includes("?finance_run=") && <button className="soft-button" onClick={() => onFinanceRun(message.workflow_run!.id)}>Open Finance run</button>}
              {message.role === "assistant" && (
                <div className="message-actions">
                  <button type="button" onClick={() => void copyResponse(message.message, index)}><Icon name="copy" size={14} />{copied === index ? "Copied" : "Copy"}</button>
                  {!message.workflow_run && !message.message.includes("?finance_run=") && <button type="button" disabled={composerActive || loading || !contextReady || contextBusy || !messages.slice(0, index).some(item => item.role === "user")} title="Send the preceding prompt again as a new message. Existing history is retained." onClick={() => { const prompt = messages.slice(0, index).reverse().find((item) => item.role === "user"); if (prompt) void send(prompt.message); }}><Icon name="refresh" size={14} />Ask again</button>}
                  <button type="button" aria-label="Mark response helpful" aria-pressed={liked[index] === "up"} title="Local feedback for this conversation view; not submitted as training data." className={liked[index] === "up" ? "active" : ""} onClick={() => setLiked(v => ({ ...v, [index]: v[index] === "up" ? undefined : "up" }))}><Icon name="thumb" size={14} /></button>
                </div>
              )}
            </article>
          ))}
          {streaming && (
            <article className="message-block assistant">
              <div className="message-author"><span className="falcon-mini">F</span><strong>Falcon</strong>{route && <span className="route-tag">{route.model}</span>}</div>
              <div className="message-content">{streamText ? renderMessage(streamText, onFinanceRun) : <span className="thinking"><i />Thinking</span>}{streamText && <span className="cursor" />}</div>
              {streamWorkflow && !streamText.includes("?finance_run=") && <button className="soft-button" onClick={() => onFinanceRun(streamWorkflow.id)}>Open {streamWorkflow.primary_symbol} Finance run</button>}
              <ChatSources value={streamSources} />
            </article>
          )}
        </div>
      )}

      {error && <div className="inline-error" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError(null)}>×</button></div>}
      {composer}
    </div>
  );
}
