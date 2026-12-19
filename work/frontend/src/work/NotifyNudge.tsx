import { useEffect, useState } from "react";
import { Bell, X } from "lucide-react";
import { pushState, turnOnPush } from "./pushNotify";

const KEY = "saker_notify_nudge";

// Like the Claude app: while Saker works, offer once to send a notification when it's done (so you can leave).
// Shows only where notifications can work and are off, and never again after "Not now" or turning them on.
export default function NotifyNudge() {
  const [show, setShow] = useState(false);
  const [state, setState] = useState<"idle" | "busy" | "blocked">("idle");

  useEffect(() => {
    let gone = false;
    try { if (localStorage.getItem(KEY)) return; } catch { return; }
    const timer = window.setTimeout(() => {
      pushState().then(s => { if (!gone && s === "off") setShow(true); }).catch(() => undefined);
    }, 4000); // only for tasks that take a while
    return () => { gone = true; window.clearTimeout(timer); };
  }, []);

  function done() {
    try { localStorage.setItem(KEY, "1"); } catch { /* fine */ }
    setShow(false);
  }

  async function turnOn() {
    setState("busy");
    const next = await turnOnPush().catch(() => "off" as const);
    if (next === "on") done();
    else setState(next === "blocked" ? "blocked" : "idle");
  }

  if (!show) return null;
  return (
    <div className="sk-nudge" role="status">
      <Bell size={16} aria-hidden="true" />
      <span>{state === "blocked" ? "Notifications are blocked for Saker. Allow them in your phone or browser settings." : "Get a notification when Saker is done, so you can leave this screen."}</span>
      {state !== "blocked" && <button type="button" className="sk-nudge-on" onClick={() => void turnOn()} disabled={state === "busy"}>Turn on</button>}
      <button type="button" className="sk-nudge-close" onClick={done} aria-label="Not now" title="Not now"><X size={15} /></button>
    </div>
  );
}
