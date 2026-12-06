import { useEffect, useRef, useState } from "react";
import { Link2, MoreHorizontal, Pencil, Star, StarOff, Trash2 } from "lucide-react";

// A chat in the sidebar's Recents, with a ⋯ menu to rename or delete it. Same component in Saker and Saker Code.
export default function ChatRow({ title, active, onOpen, href, onRename, onDelete, starred, onStar, onShare, children }: {
  title: string;
  /** Starred chats stay at the top of the sidebar. */
  starred?: boolean;
  onStar?: (starred: boolean) => Promise<void> | void;
  /** Copy a read-only link to this chat. */
  onShare?: () => Promise<void> | void;
  active?: boolean;
  href?: string;
  onOpen?: () => void;
  onRename: (title: string) => Promise<void> | void;
  onDelete: () => Promise<void> | void;
  children?: React.ReactNode;
}) {
  const [menu, setMenu] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(title);
  const root = useRef<HTMLLIElement>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setMenu(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setMenu(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [menu]);
  useEffect(() => { if (editing) { input.current?.focus(); input.current?.select(); } }, [editing]);

  async function save() {
    const next = draft.trim();
    setEditing(false);
    if (next && next !== title) await onRename(next);
    else setDraft(title);
  }

  return (
    <li ref={root} className="sk-chat" data-active={active || undefined} data-menu={menu || undefined}>
      {editing ? (
        <input ref={input} className="sk-chat-edit" value={draft} maxLength={200} aria-label="Chat name"
               onChange={(e) => setDraft(e.target.value)} onBlur={() => void save()}
               onKeyDown={(e) => { if (e.key === "Enter") void save(); if (e.key === "Escape") { setDraft(title); setEditing(false); } }} />
      ) : href ? (
        <a className="sk-chat-open" href={href} aria-current={active ? "page" : undefined} title={title}>
          <span>{title}</span>{children}
        </a>
      ) : (
        <button type="button" className="sk-chat-open" onClick={onOpen} aria-current={active ? "page" : undefined} title={title}>
          <span>{title}</span>{children}
        </button>
      )}
      {!editing && (
        <button type="button" className="sk-chat-more" aria-label={`More for ${title}`} aria-haspopup="menu" aria-expanded={menu}
                onClick={() => setMenu((m) => !m)}>
          <MoreHorizontal size={15} />
        </button>
      )}
      {menu && (
        <div className="sk-chat-menu" role="menu">
          {onStar && (
            <button type="button" role="menuitem" onClick={() => { setMenu(false); void onStar(!starred); }}>
              {starred ? <StarOff size={14} /> : <Star size={14} />}<span>{starred ? "Unstar" : "Star"}</span>
            </button>
          )}
          {onShare && (
            <button type="button" role="menuitem" onClick={() => { setMenu(false); void onShare(); }}>
              <Link2 size={14} /><span>Share link</span>
            </button>
          )}
          <button type="button" role="menuitem" onClick={() => { setMenu(false); setDraft(title); setEditing(true); }}>
            <Pencil size={14} /><span>Rename</span>
          </button>
          <button type="button" role="menuitem" className="is-danger" onClick={() => { setMenu(false); void onDelete(); }}>
            <Trash2 size={14} /><span>Delete</span>
          </button>
        </div>
      )}
    </li>
  );
}
