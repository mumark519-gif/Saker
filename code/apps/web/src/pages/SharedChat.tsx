import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import ChatMarkdown from "../components/ChatMarkdown";
import { SakerMark } from "../components/SakerMark";
import { api } from "../lib/api";
import { applySearchMeta } from "../lib/pageTitle";

/** A chat someone shared: read-only, no sign-in. */
export default function SharedChat() {
  const { token = "" } = useParams();
  const [chat, setChat] = useState<{ title: string; created_at: string | null; messages: { role: string; content: string }[] } | null>(null);
  const [missing, setMissing] = useState(false);

  useEffect(() => { applySearchMeta("/share"); }, []);
  useEffect(() => {
    void api.sharedConversation(token).then((c) => { setChat(c); document.title = `${c.title} · Saker`; }).catch(() => setMissing(true));
  }, [token]);

  return (
    <div className="shared-page">
      <header className="shared-top">
        <Link to="/" className="shared-brand"><SakerMark size={22} /><span>Saker</span></Link>
        <Link to="/signup" className="shared-cta">Try Saker</Link>
      </header>
      <main className="shared-main">
        {missing ? (
          <div className="shared-missing"><h1>This link doesn't work anymore</h1><p>The person who shared it may have stopped sharing.</p></div>
        ) : !chat ? (
          <p className="shared-loading">Loading…</p>
        ) : (
          <>
            <h1 className="shared-title">{chat.title}</h1>
            <p className="shared-meta">Shared chat{chat.created_at ? ` · ${new Date(chat.created_at).toLocaleDateString(undefined, { month: "long", day: "numeric", year: "numeric" })}` : ""}</p>
            <div className="sk-thread-inner shared-thread">
              {chat.messages.map((m, i) => m.role === "user"
                ? <div key={i} className="sk-you"><div className="sk-turn sk-turn-you"><p>{m.content}</p></div></div>
                : <div key={i} className="sk-turn sk-turn-saker"><ChatMarkdown text={m.content} /></div>)}
            </div>
            <div className="shared-foot">
              <p>This chat was shared from Saker. What you see is a copy; the person who shared it can turn the link off.</p>
              <Link to="/signup" className="shared-cta">Start your own with Saker</Link>
            </div>
          </>
        )}
      </main>
    </div>
  );
}
