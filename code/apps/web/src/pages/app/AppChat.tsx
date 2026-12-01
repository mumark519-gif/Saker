import { Bug, Compass, ListChecks, ScanSearch } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import AgentComposer, { type AgentMode, type PermissionMode } from "../../components/AgentComposer";
import ChatMarkdown from "../../components/ChatMarkdown";
import { parseAtMentions } from "../../ide/fileTree";
import { api } from "../../lib/api";
import { modeFromSlash, parseSlashInvokes } from "../../lib/slash";
import { useToast } from "../../lib/toast";

type Model = { id: string; name: string; configured: boolean; popular?: boolean; tier?: string; provider?: string };

const CHAT_SUGGESTIONS = [
  { icon: Compass, title: "Explain this project", prompt: "Explain how this project is structured and where the main logic lives.", mode: "ask" },
  { icon: Bug, title: "Fix a failing test", prompt: "Find the failing test, fix the cause, and prove the suite passes.", mode: "agent" },
  { icon: ListChecks, title: "Plan a feature", prompt: "Plan how to add rate limiting to the API, step by step, before changing anything.", mode: "plan" },
  { icon: ScanSearch, title: "Review my changes", prompt: "Review my latest changes for bugs, security issues and missing tests.", mode: "review" },
] as const;

export default function AppChat() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const toast = useToast();
  const bottomRef = useRef<HTMLDivElement>(null);
  const [models, setModels] = useState<Model[]>([]);
  const [modelId, setModelId] = useState("xai:grok-4.7");
  const [mode, setMode] = useState<AgentMode>("agent");
  const [permissionMode, setPermissionMode] = useState<PermissionMode>("default");
  const [message, setMessage] = useState("");
  const [log, setLog] = useState<{ role: string; content: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [conversationId, setConversationId] = useState<string | undefined>();
  const [usagePercent, setUsagePercent] = useState(8);
  const [attachments, setAttachments] = useState<{ path: string; name: string }[]>([]);
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [mentionFiles, setMentionFiles] = useState<string[]>([]);
  const onOpenFired = useRef<string | null>(null);

  useEffect(() => {
    void api.models().then((m) => {
      setModels(m.models);
      const preferred = m.models.find((x) => x.popular && x.configured) || m.models.find((x) => x.configured);
      if (preferred) setModelId(preferred.id);
    });
    void api.projects().then((p) => setProjects(p)).catch(() => setProjects([]));
    void api
      .credits()
      .then((c) => {
        const pct = Math.min(100, Math.round(((c.monthly_grant - c.balance) / Math.max(1, c.monthly_grant)) * 100));
        setUsagePercent(pct || 8);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    const pid = projects[0]?.id;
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
  }, [projects]);

  useEffect(() => {
    const cid = params.get("c");
    if (!cid) {
      setConversationId(undefined);
      setLog([]);
      return;
    }
    void api
      .conversation(cid)
      .then((c) => {
        setConversationId(c.id);
        setLog(c.messages.map((m) => ({ role: m.role, content: m.content })));
        if (c.model_id) setModelId(c.model_id);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load chat"));
  }, [params]);

  useEffect(() => {
    if (log.length === 0) return;
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [log, busy]);

  async function onAttach(files: FileList) {
    setError("");
    const projectId = projects[0]?.id;
    try {
      const uploaded: { path: string; name: string }[] = [];
      for (const file of Array.from(files)) {
        const res = await api.uploadFile(file, projectId);
        uploaded.push({ path: res.path, name: res.name });
      }
      setAttachments((prev) => [...prev, ...uploaded]);
      toast.push({ title: "Attached", body: uploaded.map((u) => u.name).join(", "), tone: "success" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    }
  }

  async function onSend() {
    if (!message.trim()) return;
    setBusy(true);
    setError("");
    const userMsg = message;
    const attachPaths = attachments.map((a) => a.path);
    setMessage("");
    setLog((l) => [
      ...l,
      { role: "user", content: userMsg + (attachPaths.length ? `\n\n[attachments: ${attachPaths.join(", ")}]` : "") },
    ]);
    setAttachments([]);
    try {
      const slashMode = modeFromSlash(userMsg);
      const effectiveMode = slashMode || mode;
      if (effectiveMode !== mode) setMode(effectiveMode);
      if (effectiveMode === "agent" || effectiveMode === "debug") {
        if (!projects[0]) throw new Error("Create a project first to run Agent/Debug modes");
        const prefixed = effectiveMode === "debug" ? `DEBUG MODE. Diagnose carefully.\n${userMsg}` : userMsg;
        const mentions = parseAtMentions(userMsg);
        const task = await api.createAgentTask({
          project_id: projects[0].id,
          goal: prefixed,
          model_id: modelId,
          surface: "agent",
          approve_dangerous: permissionMode === "yolo",
          context: {
            mode: effectiveMode,
            permission_mode: permissionMode,
            attachments: attachPaths,
            skills: parseSlashInvokes(userMsg),
            mentions,
          },
        });
        setLog((l) => [
          ...l,
          {
            role: "assistant",
            content: `Queued cloud agent \`${task.id}\` (${task.status}). Continues if you close this tab. [Open Agents](/app/agents/${projects[0].id})`,
          },
        ]);
        toast.push({ title: "Agent queued", body: task.status, tone: "info" });
        nav(`/app/agents/${projects[0].id}`);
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
          project_id: projects[0]?.id,
          mentions: parseAtMentions(userMsg),
        },
        {
          onMeta: (m) => {
            setConversationId(m.conversation_id);
            if (!params.get("c")) nav(`/app/chat?c=${m.conversation_id}`, { replace: true });
          },
          onToken: (text) => {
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
        },
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chat failed");
      setLog((l) => (l.length && l[l.length - 1].role === "assistant" && !l[l.length - 1].content ? l.slice(0, -1) : l));
    } finally {
      setBusy(false);
    }
  }

  const empty = log.length === 0;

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
      onSubmit={onSend}
      busy={busy}
      usagePercent={usagePercent}
      usageLabel="usage"
      placeholder="Describe what you want…  Use @ to add files, / for commands"
      onOpenMcp={() => nav("/app/customize")}
      onOpenSkills={() => nav("/app/customize")}
      mentionFiles={mentionFiles}
      permissionMode={permissionMode}
      onPermissionModeChange={setPermissionMode}
      contextChips={attachments.map((a) => ({
        id: a.path,
        label: a.name,
        onRemove: () => setAttachments((prev) => prev.filter((x) => x.path !== a.path)),
      }))}
      onAttachFiles={(files) => void onAttach(files)}
    />
  );

  return (
    <div className={`agents-window chat-surface ${empty ? "is-empty" : "has-thread"}`}>
      {empty ? (
        <div className="agents-center-stage">
          <h1 className="code-hello">What should we build?</h1>
          <p className="muted agents-center-sub">Ask about your code, plan a change, or hand it to an agent. Changes are tested before they reach you.</p>
          <div className="agents-composer-inner agents-composer-center">{composer}</div>
          {error ? <div className="error agents-error">{error}</div> : null}
          <div className="code-suggest" aria-label="Suggestions">
            {CHAT_SUGGESTIONS.map(({ icon: Icon, title, prompt, mode: m }) => (
              <button key={title} type="button" onClick={() => { setMode(m); setMessage(prompt); }}>
                <Icon size={16} aria-hidden />
                <span><strong>{title}</strong><span>{prompt}</span></span>
              </button>
            ))}
          </div>
        </div>
      ) : (
        <>
          <div className="agents-thread">
            {log.map((m, i) => (
              <div key={i} className={`agents-msg ${m.role}`}>
                <div className="agents-msg-role">{m.role === "user" ? "You" : "Saker"}</div>
                <div className="agents-msg-body">
                  {m.role === "assistant" ? (
                    <ChatMarkdown text={m.content || (busy && i === log.length - 1 ? "…" : "")} />
                  ) : (
                    <pre>{m.content}</pre>
                  )}
                </div>
              </div>
            ))}
            <div ref={bottomRef} />
          </div>
          {error ? <div className="error agents-error">{error}</div> : null}
          <div className="agents-composer-dock">
            <div className="agents-composer-inner">{composer}</div>
          </div>
        </>
      )}
    </div>
  );
}
