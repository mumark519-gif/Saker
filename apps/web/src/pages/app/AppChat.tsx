import { FormEvent, useEffect, useState } from "react";
import { api } from "../../lib/api";

export default function AppChat() {
  const [models, setModels] = useState<{ id: string; name: string; configured: boolean }[]>([]);
  const [modelId, setModelId] = useState("openai:gpt-4o-mini");
  const [message, setMessage] = useState("");
  const [log, setLog] = useState<{ role: string; content: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [conversationId, setConversationId] = useState<string | undefined>();

  useEffect(() => {
    void api.models().then((m) => setModels(m.models));
  }, []);

  async function onSend(e: FormEvent) {
    e.preventDefault();
    if (!message.trim()) return;
    setBusy(true);
    setError("");
    const userMsg = message;
    setMessage("");
    setLog((l) => [...l, { role: "user", content: userMsg }]);
    try {
      const res = await api.chat({
        message: userMsg,
        model_id: modelId,
        conversation_id: conversationId,
        surface: "ide",
      });
      setConversationId(res.conversation_id);
      setLog((l) => [...l, { role: "assistant", content: res.content }]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chat failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="app-page chat-page">
      <header className="app-page-head">
        <div>
          <h1>Chat</h1>
          <p className="muted">Persistent conversations via `/api/ai/chat`. Streaming UI lands next; responses are real API results.</p>
        </div>
        <select value={modelId} onChange={(e) => setModelId(e.target.value)}>
          {models.map((m) => (
            <option key={m.id} value={m.id} disabled={!m.configured}>
              {m.name}{m.configured ? "" : " (not configured)"}
            </option>
          ))}
        </select>
      </header>
      <div className="chat-log panel">
        {log.length === 0 && <p className="muted">Start a conversation. Unconfigured providers fail honestly.</p>}
        {log.map((m, i) => (
          <div key={i} className={`chat-bubble ${m.role}`}>
            <strong>{m.role}</strong>
            <pre>{m.content}</pre>
          </div>
        ))}
      </div>
      <form className="composer" onSubmit={onSend}>
        <textarea rows={3} value={message} onChange={(e) => setMessage(e.target.value)} placeholder="Ask about code, architecture, or debugging…" required />
        <button className="primary" disabled={busy} type="submit">{busy ? "Sending…" : "Send"}</button>
        {error && <div className="error">{error}</div>}
      </form>
    </div>
  );
}
