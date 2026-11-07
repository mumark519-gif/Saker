import { parseChatSources } from "../lib/chatProtocol";

export default function ChatSources({ value }: { value: unknown }) {
  const sources = parseChatSources(value);
  if (!sources.length) return null;
  return <details className="chat-sources">
    <summary>Retrieved sources · {sources.length}</summary>
    <p>Selected search excerpts, not independent verification of every claim. Publication dates and current freshness have not been verified.</p>
    <ol>{sources.map(source => <li key={source.url}>
      <a href={source.url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">{source.title || new URL(source.url).hostname}</a>
      <small>{new URL(source.url).hostname}</small>
      <small>{source.retrieved_at ? <>Search retrieved <time dateTime={source.retrieved_at}>{source.retrieved_at}</time></> : "Search retrieval time unavailable"}</small>
      {source.content && <p>{source.content}</p>}
    </li>)}</ol>
  </details>;
}
