import { useEffect, useState } from "react";
import { FileText, Globe } from "lucide-react";
import { BRAND } from "./brand";
import { workApi, type SharedTask } from "./api";
import { SakerMark } from "./AppSwitch";
import Markdown from "./Markdown";

// A conversation someone chose to share. Read-only, no account needed.
export default function SharedConversation({ token }: { token: string }) {
  const [task, setTask] = useState<SharedTask | null>(null);
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    workApi.sharedTask(token).then(t => { setTask(t); document.title = `${t.title} · ${BRAND.workName}`; })
      .catch(() => setMissing(true));
  }, [token]);
  return (
    <div className="fw-public">
      <header className="fw-public-head">
        <a href={BRAND.siteUrl} className="fw-public-brand"><SakerMark size={20} /><span>{BRAND.workName}</span></a>
        <a className="sk-shared-try" href={`${window.location.pathname}#/`}>Try Saker</a>
      </header>
      <main className="fw-public-main sk-shared">
        {missing && (
          <div className="fw-public-missing">
            <h1>This conversation isn't available</h1>
            <p>The link is wrong, or its owner turned sharing off.</p>
          </div>
        )}
        {task && (
          <>
            <h1 className="sk-shared-title">{task.title}</h1>
            {task.transcript.map((e, i) => {
              if (e.type === "user") return <div key={i} className="sk-turn sk-turn-you"><p>{e.text}</p></div>;
              if (e.type === "text") return <div key={i} className="sk-turn sk-turn-saker"><Markdown text={e.text} /></div>;
              if (e.type === "tool") return (
                <div key={i} className="sk-shared-step"><Globe size={13} /><span>{e.label}</span>
                  {e.sources.length > 0 && <span className="sk-shared-count">{e.sources.length} sources</span>}</div>
              );
              if (e.type !== "artifact") return null;
              return <div key={i} className="sk-shared-step"><FileText size={13} /><span>Made {e.title}</span></div>;
            })}
            <p className="sk-shared-foot">Shared from {BRAND.workName}. Files made in this conversation stay private to its owner.</p>
          </>
        )}
      </main>
    </div>
  );
}
