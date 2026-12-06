import { useEffect, useRef, useState } from "react";
import { Bell } from "lucide-react";
import { when, workApi, type Notice } from "./api";
import { showSystemNotice } from "./systemNotify";

export default function NotificationBell() {
  const [items, setItems] = useState<Notice[]>([]);
  const [unread, setUnread] = useState(0);
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  const seen = useRef<Set<string> | null>(null);
  const load = () => workApi.notifications().then(r => {
    // New unread notices since the last check also show as a system notification (first load only remembers them).
    if (seen.current) {
      for (const n of r.notifications) {
        if (!n.read_at && !seen.current.has(n.id)) showSystemNotice(n.id, n.title, n.message, n.work_job_id ? `#/run/${n.work_job_id}` : undefined);
      }
    }
    seen.current = new Set(r.notifications.map(n => n.id));
    setItems(r.notifications); setUnread(r.unread_count);
  }).catch(() => undefined);
  useEffect(() => {
    void load();
    const timer = window.setInterval(load, 30000);
    return () => window.clearInterval(timer);
  }, []);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  async function openNotice(notice: Notice) {
    if (!notice.read_at) await workApi.markRead(notice.id).catch(() => undefined);
    setOpen(false);
    if (notice.work_job_id) window.location.hash = `#/run/${notice.work_job_id}`;
    void load();
  }

  return (
    <div className="fw-bell" ref={root}>
      <button type="button" className="fw-icon-btn" aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
              aria-expanded={open} onClick={() => setOpen(v => !v)}>
        <Bell size={17} />
        {unread > 0 && <span className="fw-bell-dot" aria-hidden />}
      </button>
      {open && (
        <div className="fw-bell-pop" role="dialog" aria-label="Notifications">
          <header><strong>Notifications</strong><a href="#/settings/notifications" onClick={() => setOpen(false)}>Settings</a></header>
          {items.length === 0 ? <p className="fw-empty">You're all caught up. Saker tells you here when a task needs you or finishes.</p> : (
            <ul>{items.map(n => (
              <li key={n.id} data-unread={!n.read_at || undefined}>
                <button type="button" onClick={() => void openNotice(n)}>
                  <strong>{n.title}</strong>
                  <span>{n.message}</span>
                  <time>{when(n.created_at)}</time>
                </button>
              </li>))}
            </ul>)}
        </div>
      )}
    </div>
  );
}
