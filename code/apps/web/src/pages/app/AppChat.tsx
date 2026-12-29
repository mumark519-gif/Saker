import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import AgentComposer, { type AgentMode, type PermissionMode } from "../../components/AgentComposer";
import ChatMarkdown from "../../components/ChatMarkdown";
import AgentTurn from "../../components/AgentTurn";
import CodeComputerPanel from "../../components/CodeComputerPanel";
import { resetComputer, useComputer, type ComputerTab } from "../../lib/computer";
import AnswerActions from "../../components/AnswerActions";
import FollowLatest from "../../components/FollowLatest";
import YouMessage from "../../components/YouMessage";
import { SakerGlyph, SakerMark } from "../../components/SakerMark";
import { displayName, greeting } from "../../lib/greeting";
import { friendlyError, friendlyErrorWith } from "../../lib/friendlyError";
import { useAuth } from "../../lib/auth";
import { parseAtMentions } from "../../ide/fileTree";
import { api, type CloudEnvironment, type Project } from "../../lib/api";
import BranchSelect from "../../components/BranchSelect";
import SessionsMenu from "../../components/SessionsMenu";
import { saveModel, savedModel, usableModel } from "../../lib/modelChoice";
import { askToNotify } from "../../lib/notify";
import RepoSelect from "../../components/RepoSelect";
import TrustCard, { type Pending } from "../../components/TrustCard";
import { needsTrust, targetFromMessage, trustProject, trustedProjects } from "../../lib/trust";
import { modeFromSlash, parseSlashInvokes } from "../../lib/slash";
import { useToast } from "../../lib/toast";
import { clearDraft, saveDraft, useDraft } from "../../lib/drafts";
import { Monitor } from "lucide-react";

type Model = { id: string; name: string; configured: boolean; popular?: boolean; tier?: string; provider?: string };

const CHAT_SUGGESTIONS = [
  { title: "Explain", prompt: "Explain how this project is structured and where the main logic lives.", mode: "ask" },
  { title: "Fix a bug", prompt: "Find the failing test, fix the cause, and prove the suite passes.", mode: "agent" },
  { title: "Plan", prompt: "Plan how to add rate limiting to the API, step by step, before changing anything.", mode: "plan" },
  { title: "Review", prompt: "Review my latest changes for bugs, security issues and missing tests.", mode: "review" },
] as const;

/** The draft kept for a chat, or for the new-chat box. */
const chatDraftKey = (chatId?: string | null) => (chatId ? `code-chat:${chatId}` : "code-chat:new");

type Entry = { role: string; content: string; taskId?: string; steer?: boolean; images?: string[]; files?: string[] };

export default function AppChat() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const toast = useToast();
  const bottomRef = useRef<HTMLDivElement>(null);
  const [pin, setPin] = useState(0);
  const [models, setModels] = useState<Model[]>([]);
  const [modelId, setModelIdRaw] = useState(savedModel);
  const setModelId = (id: string) => { setModelIdRaw(id); saveModel(id); };
  // Your choices in the message bar stay as you left them (this device), like Claude Code.
  const [mode, setModeRaw] = useState<AgentMode>(() => {
    try { const m = localStorage.getItem("saker_code_mode"); return (["ask", "plan", "agent", "debug", "review"].includes(m || "") ? m : "agent") as AgentMode; }
    catch { return "agent"; }
  });
  const setMode = (m: AgentMode) => { setModeRaw(m); try { localStorage.setItem("saker_code_mode", m); } catch { /* not kept */ } };
  const [permissionMode, setPermissionModeRaw] = useState<PermissionMode>(() => {
    try { return localStorage.getItem("saker_code_permission") === "yolo" ? "yolo" : "default"; } catch { return "default"; }
  });
  const setPermissionMode = (m: PermissionMode) => {
    setPermissionModeRaw(m);
    try { localStorage.setItem("saker_code_permission", m); } catch { /* not kept */ }
    // Turning on Auto-run also answers a question that's waiting right now.
    if (m === "yolo") window.dispatchEvent(new Event("saker:auto-run"));
  };
  // Quick Entry (and saker://code links) can start a chat with text already in the box.
  // What you've typed is kept on this device for each chat (and the new-chat box) until you send it.
  const [message, setMessage] = useDraft(chatDraftKey(params.get("c")), true, params.get("c") ? "" : params.get("q") || "");
  const messageNow = useRef(message);
  messageNow.current = message;
  // A reply whose send failed goes back in the box, ahead of anything typed since.
  const giveBack = (text: string) => setMessage(messageNow.current.trim() ? `${text}\n\n${messageNow.current}` : text);
  // The chat gets its address once the first message is in: carry on whatever you've typed since.
  const openChat = (id: string) => {
    if (messageNow.current.trim()) { saveDraft(chatDraftKey(id), messageNow.current); clearDraft(chatDraftKey(null)); }
    nav(`/app/chat?c=${id}`, { replace: true });
  };
  const [log, setLog] = useState<Entry[]>([]);
  const [agentRunning, setAgentRunning] = useState(false);
  const [scrollEl, setScrollEl] = useState<HTMLDivElement | null>(null);
  const [contentEl, setContentEl] = useState<HTMLDivElement | null>(null);
  const [environments, setEnvironments] = useState<CloudEnvironment[]>([]);
  const [environmentId, setEnvironmentId] = useState("default");
  const abort = useRef<AbortController | null>(null);
  const { user } = useAuth();
  const hello = useMemo(() => greeting(displayName(user?.name || user?.email)), [user?.name, user?.email]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [conversationId, setConversationId] = useState<string | undefined>();
  // Saker's computer: the side panel with a terminal, what it saw in the browser, and its changes.
  const [panel, setPanel] = useState<{ open: boolean; tab: ComputerTab; focus: string | null; max: boolean; closedByYou: boolean }>(
    { open: false, tab: "terminal", focus: null, max: false, closedByYou: false });
  const computer = useComputer();
  const seen = useRef(0);
  const shownChat = useRef<string | undefined>(undefined);
  const loadedAt = useRef(0);
  useEffect(() => {
    const open = (e: Event) => {
      const d = (e as CustomEvent<{ tab: ComputerTab; id?: string }>).detail;
      setPanel((p) => ({ ...p, open: true, tab: d.tab, focus: d.id ?? null, closedByYou: false }));
    };
    window.addEventListener("saker:computer-open", open);
    return () => window.removeEventListener("saker:computer-open", open);
  }, []);
  // "Always run" on a command question turns on Auto-run in the bar too.
  useEffect(() => {
    const on = () => setPermissionModeRaw("yolo");
    window.addEventListener("saker:auto-run-set", on);
    return () => window.removeEventListener("saker:auto-run-set", on);
  }, []);
  // "Review changes" under a finished run sends a review request from here.
  const sendRef = useRef<(text: string) => void>(() => undefined);
  useEffect(() => {
    function onAsk(e: Event) { const text = (e as CustomEvent).detail?.text; if (typeof text === "string" && text.trim()) sendRef.current(text); }
    window.addEventListener("saker:send", onAsk);
    return () => window.removeEventListener("saker:send", onAsk);
  }, []);
  const [attachments, setAttachments] = useState<{ path: string; name: string; thumb?: string }[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectIdRaw] = useState<string>(() => { try { return localStorage.getItem("saker_code_project") || ""; } catch { return ""; } });
  const setProjectId = (id: string) => {
    setProjectIdRaw(id);
    try { localStorage.setItem("saker_code_project", id); } catch { /* storage unavailable */ }
    // The sidebar shows the picked project with its chats under it.
    window.dispatchEvent(new CustomEvent("saker:project-changed", { detail: id }));
  };
  const current = projects.find((p) => p.id === projectId) ?? projects[0];
  const reloadProjects = useCallback(async () => { const p = await api.projects(); setProjects(p); return p; }, []);
  const [mentionFiles, setMentionFiles] = useState<string[]>([]);
  const onOpenFired = useRef<string | null>(null);

  useEffect(() => {
    void api.models().then((m) => {
      setModels(m.models);
      setModelIdRaw((id) => usableModel(id, m.models));
    });
    void api.projects().then((p) => setProjects(p)).catch(() => setProjects([]));
    void api.environments().then(setEnvironments).catch(() => setEnvironments([]));
  }, []);

  useEffect(() => {
    const pid = current?.id;
    if (pid) void api.projectEnvironment(pid).then((r) => setEnvironmentId(r.environment_id)).catch(() => undefined);
  }, [current?.id]);

  async function chooseEnvironment(id: string) {
    setEnvironmentId(id);
    try {
      const project = current ?? (await api.createProject({ name: "My project" }));
      if (!current) { setProjects([project]); setProjectId(project.id); }
      await api.chooseEnvironment(project.id, id);
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't switch environment."); }
  }

  useEffect(() => {
    const pid = current?.id;
    if (!pid) {
      setMentionFiles([]);
      return;
    }
    void api
      .fileTree(pid)
      .then((t) => setMentionFiles((t.entries || []).filter((e) => e.type === "file").map((e) => e.path).slice(0, 400)))
      .catch(() => setMentionFiles([]));
    if (onOpenFired.current !== pid) {
      onOpenFired.current = pid;
      void api.fireAutomations("on_open", pid).catch(() => undefined);
    }
  }, [current?.id]);

  useEffect(() => {
    const cid = params.get("c");
    if (cid !== shownChat.current && !(cid && cid === conversationId)) {
      // Another chat: its own computer.
      resetComputer(); seen.current = 0;
      setPanel({ open: false, tab: "terminal", focus: null, max: false, closedByYou: false });
    }
    shownChat.current = cid ?? undefined;
    if (!cid) {
      setConversationId(undefined);
      setLog([]);
      // "New chat" in a project from the sidebar: work happens in that project.
      const pick = params.get("project");
      if (pick && pick !== projectId) setProjectId(pick);
      return;
    }
    void api
      .conversation(cid)
      .then((c) => {
        loadedAt.current = Date.now();  // what replays from an old chat doesn't pop the panel open
        setConversationId(c.id);
        if (c.title) document.title = `${c.title} · Saker Code`;
        setLog(c.messages.map((m) => ({ role: m.role, content: m.content,
          taskId: typeof m.meta?.agent_task_id === "string" ? m.meta.agent_task_id : undefined })));
        if (c.model_id) setModelIdRaw(c.model_id);
        // A chat keeps working in the project it started in.
        if (c.project_id && c.project_id !== projectId) setProjectId(c.project_id);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load chat"));
  }, [params]);

  useEffect(() => {
    if (log.length === 0) return;
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [log, busy]);

  async function onAttach(files: FileList) {
    setError("");
    const attachTo = current?.id;
    try {
      const uploaded: { path: string; name: string; thumb?: string }[] = [];
      for (const file of Array.from(files)) {
        const res = await api.uploadFile(file, attachTo);
        uploaded.push({ path: res.path, name: res.name, thumb: file.type.startsWith("image/") ? URL.createObjectURL(file) : undefined });
      }
      setAttachments((prev) => [...prev, ...uploaded]);

    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    }
  }

  const [pending, setPending] = useState<Pending | null>(null);
  const [pendingBusy, setPendingBusy] = useState(false);

  // Coding work first checks where it will happen: a repo named in the message is cloned, a folder named
  // in it is opened, and the first time in any folder or repo Saker asks whether you trust it.
  sendRef.current = (t: string) => { void onSend(t); };
  async function onSend(again?: string) {
    const text = again ?? message;
    if (!text.trim() || pending) return;
    setPin((n) => n + 1);
    // Saker is working: the message goes to it, and it reads it before its next step.
    if (agentRunning && runningTask && !again) {
      setMessage("");
      const note: Entry = { role: "user", content: text, steer: true };
      setLog((l) => [...l, note]);
      try { await api.steerTask(runningTask, text); }
      catch (e) {
        // Not sent: take it out of the chat and put it back in the box.
        setLog((l) => l.filter((x) => x !== note));
        giveBack(text);
        setError(friendlyErrorWith(e, "Your message is back in the box."));
      }
      return;
    }
    const m = modeFromSlash(text) || mode;
    // Every mode works on the project's files (Review, Plan and Ask read them; only Agent and Debug change them).
    if (m !== "ask" || current) {
      const target = targetFromMessage(text, projects, current);
      if (target?.kind === "clone") { setPending({ kind: "clone", repo: target.repo, text }); return; }
      const proj = target?.kind === "project" ? target.project : current;
      if (proj && needsTrust(proj) && !(await trustedProjects()).has(proj.id)) { setPending({ kind: "trust", project: proj, text }); return; }
      if (proj && proj.id !== current?.id) setProjectId(proj.id);
      return runSend(text, proj);
    }
    return runSend(text);
  }

  async function continuePending() {
    if (!pending) return;
    setPendingBusy(true);
    setError("");
    try {
      let proj: Project | undefined;
      if (pending.kind === "clone") {
        const r = await api.githubClone(pending.repo);
        proj = (await reloadProjects()).find((p) => p.id === r.project_id);
      } else {
        proj = pending.project;
      }
      if (!proj) throw new Error("Couldn't open that repository.");
      await trustProject(proj.id);
      setProjectId(proj.id);
      const text = pending.text;
      setPending(null);
      await runSend(text, proj);
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setPendingBusy(false);
    }
  }

  async function runSend(again?: string, target?: Project) {
    const text = again ?? message;
    if (!text.trim()) return;
    setBusy(true);
    setError("");
    const userMsg = text;
    const sentFiles = attachments;
    const attachPaths = sentFiles.map((a) => a.path);
    // Set once Saker has the message (a task started, or words came back), so a failure before that gives it back.
    let reached = false;
    const sentEntry: Entry = { role: "user", content: userMsg, images: sentFiles.filter((a) => a.thumb).map((a) => a.thumb as string),
      files: sentFiles.filter((a) => !a.thumb).map((a) => a.name) };
    setMessage("");
    setLog((l) => [...l, sentEntry]);
    setAttachments([]);
    try {
      const slashMode = modeFromSlash(userMsg);
      // A /review or /plan applies to this message only; the mode picked in the bar stays.
      const effectiveMode = slashMode || mode;
      // Runs in the project (with its files, read-only outside Agent and Debug). Only Ask with no project is plain chat.
      if (effectiveMode !== "ask" || current || target) {
        // Saker is thinking the moment you send; the task replaces this as soon as it exists.
        setLog((l) => [...l, { role: "assistant", content: "" }]);
        // Work starts right here in the chat. A first project is made for you if you don't have one yet.
        const project = target ?? current ?? (await api.createProject({ name: "My project" }));
        if (!target && !current) { setProjects([project]); setProjectId(project.id); }
        const prefixed = effectiveMode === "debug" ? `DEBUG MODE. Diagnose carefully.\n${userMsg}` : userMsg;
        askToNotify();
        const task = await api.createAgentTask({
          project_id: project.id,
          goal: prefixed,
          model_id: modelId,
          surface: "agent",
          approve_dangerous: permissionMode === "yolo",
          context: {
            mode: effectiveMode,
            permission_mode: permissionMode,
            attachments: attachPaths,
            skills: parseSlashInvokes(userMsg),
            mentions: parseAtMentions(userMsg),
            // The run reads this chat's earlier turns, so "continue" or "fix it" means the work above.
            conversation_id: conversationId,
          },
        });
        reached = true;
        setAgentRunning(true);
        setLog((l) => {
          const next = [...l];
          const last = next[next.length - 1];
          if (last?.role === "assistant" && !last.content && !last.taskId) next[next.length - 1] = { role: "assistant", content: "", taskId: task.id };
          else next.push({ role: "assistant", content: "", taskId: task.id });
          return next;
        });
        try {
          const turn = await api.recordAgentTurn({ task_id: task.id, text: userMsg, conversation_id: conversationId });
          setConversationId(turn.conversation_id);
          if (!params.get("c")) openChat(turn.conversation_id);
          window.dispatchEvent(new Event("saker:chats-changed"));
        } catch { /* the run still works; it just won't be listed in Recents */ }
        return;
      }

      setLog((l) => [...l, { role: "assistant", content: "" }]);
      await api.chatStream(
        {
          message: userMsg,
          model_id: modelId,
          conversation_id: conversationId,
          surface: "agent",
          mode: effectiveMode,
          attachments: attachPaths,
          project_id: undefined,
          mentions: parseAtMentions(userMsg),
        },
        {
          onMeta: (m) => {
            reached = true;
            setConversationId(m.conversation_id);
            if (!params.get("c")) openChat(m.conversation_id);
          },
          onToken: (text) => {
            reached = true;
            setLog((l) => {
              const next = [...l];
              const last = next[next.length - 1];
              if (last?.role === "assistant") next[next.length - 1] = { ...last, content: last.content + text };
              return next;
            });
          },
          onDone: (d) => {
            setConversationId(d.conversation_id);
            setLog((l) => {
              const next = [...l];
              const last = next[next.length - 1];
              if (last?.role === "assistant" && !last.content) next[next.length - 1] = { role: "assistant", content: d.content };
              return next;
            });
          },
          onError: (msg) => setError(msg),
          signal: (abort.current = new AbortController()).signal,
        },
      );
      window.dispatchEvent(new Event("saker:chats-changed"));
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      const why = err instanceof Error ? err.message : "Chat failed";
      setLog((l) => {
        const next = l.length && l[l.length - 1].role === "assistant" && !l[l.length - 1].content && !l[l.length - 1].taskId ? l.slice(0, -1) : l;
        return reached ? next : next.filter((x) => x !== sentEntry);
      });
      if (!reached) {
        // Saker never got it: your words and files go back in the box, ready to send again.
        giveBack(userMsg);
        setAttachments((now) => [...sentFiles, ...now.filter((a) => !sentFiles.some((f) => f.path === a.path))]);
        setError(friendlyErrorWith(why, "Your message is back in the box."));
      } else {
        setError(why);
      }
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    // Opens by itself when Saker starts running commands or looking at pages (unless you closed it).
    const fresh = computer.slice(seen.current);
    seen.current = computer.length;
    if (!agentRunning || !fresh.length || panel.closedByYou || Date.now() - loadedAt.current < 2500) return;
    const last = fresh[fresh.length - 1];
    const tab: ComputerTab = last.kind === "shot" ? "browser" : last.kind === "command" ? "terminal" : "changes";
    if (!panel.open || (panel.focus === null && panel.tab !== tab && last.kind !== "change"))
      setPanel((p) => ({ ...p, open: true, tab: p.open && last.kind === "change" ? p.tab : tab, focus: null }));
  }, [computer, agentRunning, panel.open, panel.closedByYou, panel.focus, panel.tab]);

  const empty = log.length === 0;

  // Edit your last message: replace that exchange and ask again.
  async function editLast(text: string) {
    try { if (conversationId) await api.undoLastTurn(conversationId); } catch { /* ask again anyway */ }
    setLog((l) => l.slice(0, Math.max(0, l.length - 2)));
    void onSend(text);
  }

  // "Try again" on the last plain answer: drop that exchange (here and in the saved chat) and ask again.
  async function retry() {
    const lastUser = [...log].reverse().find((m) => m.role === "user");
    if (!lastUser || busy || agentRunning) return;
    try { if (conversationId) await api.undoLastTurn(conversationId); } catch { /* fall back to asking again */ }
    setLog((l) => l.slice(0, Math.max(0, l.length - 2)));
    void onSend(lastUser.content.replace(/\n\n\[attachments: [^\]]*\]$/, ""));
  }
  const runningTask = [...log].reverse().find((m) => m.taskId)?.taskId;
  const stop = useCallback(() => {
    if (busy && abort.current) { abort.current.abort(); setBusy(false); return; }
    if (agentRunning && runningTask) void api.cancelTask(runningTask).catch(() => undefined);
  }, [busy, agentRunning, runningTask]);

  const composer = (
    <AgentComposer
      mode={mode}
      onModeChange={setMode}
      modes={["ask", "plan", "agent", "debug", "review"]}
      modelId={modelId}
      onModelChange={setModelId}
      models={models}
      value={message}
      onChange={setMessage}
      onSubmit={() => void onSend()}
      busy={busy}
      placeholder="Ask Saker to build, fix or explain anything…"
      onOpenMcp={() => nav("/app/customize/tools")}
      onOpenSkills={() => nav("/app/customize/skills")}
      mentionFiles={mentionFiles}
      permissionMode={permissionMode}
      onPermissionModeChange={setPermissionMode}
      contextChips={attachments.map((a) => ({
        id: a.path,
        label: a.name,
        thumb: a.thumb,
        onRemove: () => setAttachments((prev) => prev.filter((x) => x.path !== a.path)),
      }))}
      onAttachFiles={(files) => void onAttach(files)}
      running={agentRunning}
      onStop={stop}
      steerable
      environments={environments}
      environmentId={environmentId}
      onEnvironmentChange={(id) => void chooseEnvironment(id)}
      onManageEnvironments={() => nav("/app/customize/environments")}
      repoSlot={<>
        <RepoSelect projects={projects} projectId={current?.id || ""} onSelect={setProjectId}
                    onCreated={async () => { await reloadProjects(); }} autoOpenClone={params.get("repo") === "pick"} />
        {current?.github_repo && !current.local_path && !current.parent_project_id && <BranchSelect project={current} onChanged={() => void reloadProjects()} />}
        {current && !current.local_path && <SessionsMenu project={current} projects={projects} onPick={setProjectId} onCreated={async () => { await reloadProjects(); }} />}
      </>}
    />
  );

  const panelEl = panel.open ? (
    <CodeComputerPanel projectId={current?.id ?? null} working={agentRunning}
                       tab={panel.tab} onTab={(tab) => setPanel((p) => ({ ...p, tab, focus: null }))}
                       focus={panel.focus} onFocus={(focus) => setPanel((p) => ({ ...p, focus }))}
                       maximized={panel.max} onMaximize={(max) => setPanel((p) => ({ ...p, max }))}
                       onClose={() => setPanel((p) => ({ ...p, open: false, max: false, closedByYou: true }))} />
  ) : null;
  const panelToggle = !panel.open && !empty ? (
    <button type="button" className="cp-toggle" onClick={() => setPanel((p) => ({ ...p, open: true, closedByYou: false }))}
            title="Show Saker's computer: terminal, browser and changes" aria-label="Show Saker's computer">
      <Monitor size={15} aria-hidden />{agentRunning && <span className="cp-dot" aria-hidden />}<span>Computer</span>
    </button>
  ) : null;

  return (
    <div className={`cp-split ${panel.open ? "has-panel" : ""} ${panel.max ? "is-max" : ""}`}>
    {panelToggle}
    <div className={`agents-window chat-surface ${empty ? "is-empty" : "has-thread"}`}>
      {empty ? (
        <div className="agents-center-stage">
          <h1 className="sk-greeting"><SakerMark size={34} className="sk-greeting-mark" /><span>{hello}</span></h1>
          <div className="agents-composer-inner agents-composer-center">{composer}</div>
{pending && <TrustCard pending={pending} busy={pendingBusy} onContinue={() => void continuePending()} onCancel={() => setPending(null)} />}
          {error ? <ChatError text={friendlyError(error)} /> : null}
          <div className="sk-starters" aria-label="Ideas to start with">
            {CHAT_SUGGESTIONS.map(({ title, prompt, mode: m }) => (
              <button key={title} type="button" title={prompt} onClick={() => { setMode(m); setMessage(prompt); }}>{title}</button>
            ))}
          </div>
        </div>
      ) : (
        <>
          <div className="agents-thread sk-thread" ref={setScrollEl}>
            <div className="sk-thread-inner" ref={setContentEl}>
            {log.map((m, i) =>
              m.taskId ? (
                <AgentTurn key={m.taskId} taskId={m.taskId} project={projects.find((p) => p.id === projectId) ?? current}
                           onRunning={m.taskId === runningTask ? setAgentRunning : undefined}
                           onFinished={() => window.dispatchEvent(new Event("saker:chats-changed"))} />
              ) : m.role === "user" ? (
                <YouMessage key={i} text={m.content} images={m.images} files={m.files} note={m.steer ? "Sent to Saker while it worked" : undefined}
                            onEdit={i === log.length - 2 && !log[i + 1]?.taskId && !busy && !agentRunning ? (t) => void editLast(t) : undefined} />
              ) : (
                <div key={i} className="sk-turn sk-turn-saker">
                  {m.content ? <ChatMarkdown text={m.content} />
                    : busy && i === log.length - 1 ? <div className="sk-thinking"><SakerGlyph size={16} className="sk-thinking-mark" /><span>Thinking…</span></div> : null}
                  {m.content && !(busy && i === log.length - 1) && (
                    <AnswerActions text={m.content} storageKey={`chat:${conversationId}:${i}`}
                                   onRetry={i === log.length - 1 && !agentRunning ? () => void retry() : undefined} />
                  )}
                </div>
              ),
            )}
            <div ref={bottomRef} />
            </div>
          </div>
          <FollowLatest scroller={scrollEl} content={contentEl} pin={pin} />
{pending && <TrustCard pending={pending} busy={pendingBusy} onContinue={() => void continuePending()} onCancel={() => setPending(null)} />}
          {error ? <ChatError text={friendlyError(error)} /> : null}
          <div className="agents-composer-dock">
            <div className="agents-composer-inner">{composer}</div>
          </div>
        </>
      )}
    </div>
    {panelEl}
    </div>
  );
}

/** An error under the chat. When it's a usage limit, offer the ways to keep going right there. */
function ChatError({ text }: { text: string }) {
  const nav = useNavigate();
  const limit = /reached your .*limit|usage limit/i.test(text);
  return (
    <div className="error agents-error" role="alert">
      {text}
      {limit && (
        <span className="chat-limit-actions">
          <button type="button" className="sk-btn-go" onClick={() => nav("/app/settings/usage")}>Add extra usage</button>
          <button type="button" className="sk-btn-quiet" onClick={() => nav("/app/settings/plans")}>See plans</button>
        </span>
      )}
    </div>
  );
}
