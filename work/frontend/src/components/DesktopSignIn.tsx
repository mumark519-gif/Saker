import { useEffect, useState } from "react";
import { ExternalLink, Laptop, Loader2 } from "lucide-react";
import { SakerMark } from "./SakerMark";
import { workRequest as request } from "../lib/api";
import "../styles/desktop-signin.css";

// Signing in to Saker for desktop works like Claude's desktop app: the app opens your browser, you sign in
// (or create and confirm your account) there, and the browser sends you back to the app signed in.
//
//   app:     saker://signin              → the app opens https://work.saker.llc/#/desktop-signin?state=…
//   browser: Open Saker for desktop      → saker://auth?token=…&state=…  (one-time, two minutes)
//   app:     checks the state, then opens #/handoff?token=… here, which signs the app in.

type DesktopInfo = { version?: string; platform?: string };

function desktop(): DesktopInfo | null {
  return (window as unknown as { __SAKER_DESKTOP__?: DesktopInfo }).__SAKER_DESKTOP__ ?? null;
}

/** Saker for desktop 1.3 or later (earlier versions don't know saker://signin). */
export function desktopBrowserSignIn(): boolean {
  const v = desktop()?.version;
  if (!v) return false;
  const [a, b] = v.split(".").map((n) => Number(n) || 0);
  return a > 1 || (a === 1 && b >= 3);
}

/** In the app: the first screen when signed out. */
export function DesktopSignIn({ onUseForm }: { onUseForm: () => void }) {
  const [waiting, setWaiting] = useState(false);
  const open = () => {
    setWaiting(true);
    window.location.href = "saker://signin";
  };
  return (
    <div className="dsk-auth">
      <main className="dsk-auth-card" aria-labelledby="dsk-auth-title">
        <span className="dsk-auth-mark"><SakerMark size={30} /></span>
        {waiting ? (
          <>
            <h1 id="dsk-auth-title">Continue in your browser</h1>
            <p>We opened your browser to sign in. Finish there, and Saker brings you back here signed in.</p>
            <div className="dsk-auth-wait" role="status"><Loader2 size={16} className="dsk-spin" aria-hidden />Waiting for your browser…</div>
            <div className="dsk-auth-actions">
              <button type="button" className="dsk-btn dsk-btn-quiet" onClick={open}><ExternalLink size={15} aria-hidden />Open the browser again</button>
              <button type="button" className="dsk-btn dsk-btn-text" onClick={() => setWaiting(false)}>Cancel</button>
            </div>
          </>
        ) : (
          <>
            <h1 id="dsk-auth-title">Welcome to Saker</h1>
            <p>Sign in or create your account in your browser. It keeps your passwords and Google sign-in, and you only do it once.</p>
            <div className="dsk-auth-actions">
              <button type="button" className="dsk-btn dsk-btn-go" onClick={open} autoFocus>Continue with your browser<ExternalLink size={15} aria-hidden /></button>
            </div>
            <button type="button" className="dsk-btn dsk-btn-text dsk-auth-here" onClick={onUseForm}>Sign in here instead</button>
          </>
        )}
      </main>
      <p className="dsk-auth-fine">By continuing you agree to Saker's <a href="https://saker.llc/terms" target="_blank" rel="noreferrer">Terms</a> and <a href="https://saker.llc/privacy" target="_blank" rel="noreferrer">Privacy Policy</a>.</p>
    </div>
  );
}

/** In the browser, signed in: confirm, then hand the sign-in to the app. */
export function DesktopHandoff({ state, onDone }: { state: string; onDone: () => void }) {
  const [phase, setPhase] = useState<"ask" | "busy" | "sent" | "error">("ask");
  const [error, setError] = useState("");
  const [who, setWho] = useState("");
  const [link, setLink] = useState("");

  useEffect(() => {
    void request("/account/me").then((r) => r.json()).then((me: { email?: string; display_name?: string; username?: string }) => {
      setWho(me.email || me.display_name || me.username || "");
    }).catch(() => undefined);
  }, []);

  async function send() {
    setPhase("busy");
    setError("");
    try {
      const data = await (await request("/account/handoff/desktop", { method: "POST", body: "{}" })).json();
      const url = `saker://auth?token=${encodeURIComponent(String(data.token))}&state=${encodeURIComponent(state)}`;
      setLink(url);
      window.location.href = url;
      setPhase("sent");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't sign the app in. Try again.");
      setPhase("error");
    }
  }

  return (
    <div className="dsk-auth">
      <main className="dsk-auth-card" aria-labelledby="dsk-hand-title">
        <span className="dsk-auth-mark"><Laptop size={26} /></span>
        {phase === "sent" ? (
          <>
            <h1 id="dsk-hand-title">You're signed in to Saker for desktop</h1>
            <p>Go back to the app. You can close this tab.</p>
            <div className="dsk-auth-actions">
              <a className="dsk-btn dsk-btn-quiet" href={link}>Didn't open? Open Saker</a>
              <button type="button" className="dsk-btn dsk-btn-text" onClick={onDone}>Stay here</button>
            </div>
          </>
        ) : (
          <>
            <h1 id="dsk-hand-title">Sign in to Saker for desktop?</h1>
            <p>{who ? <>The app will be signed in as <strong>{who}</strong>.</> : "The app will be signed in to this account."} Only continue if you started this from the Saker app.</p>
            {error && <div className="dsk-auth-error" role="alert">{error}</div>}
            <div className="dsk-auth-actions">
              <button type="button" className="dsk-btn dsk-btn-go" onClick={() => void send()} disabled={phase === "busy"}>
                {phase === "busy" ? <Loader2 size={15} className="dsk-spin" aria-hidden /> : null}Open Saker for desktop
              </button>
              <button type="button" className="dsk-btn dsk-btn-text" onClick={onDone}>Cancel</button>
            </div>
          </>
        )}
      </main>
    </div>
  );
}

/** In the browser, signed in: link the Saker for Chrome extension that opened this tab. */
export function ChromeConnect({ ext, state, onDone }: { ext: string; state: string; onDone: () => void }) {
  const [phase, setPhase] = useState<"ask" | "busy" | "done" | "error">("ask");
  const [error, setError] = useState("");
  async function connect() {
    setPhase("busy");
    setError("");
    try {
      const { workApi } = await import("../work/api");
      const { code } = await workApi.chromeCode("chrome");
      const runtime = (window as unknown as { chrome?: { runtime?: { sendMessage?: (id: string, m: unknown, cb: (r: { ok?: boolean; error?: string } | undefined) => void) => void } } }).chrome?.runtime;
      if (!runtime?.sendMessage) throw new Error("Open this page in Chrome, where Saker for Chrome is installed.");
      const reply = await new Promise<{ ok?: boolean; error?: string } | undefined>((resolve) => runtime.sendMessage!(ext, { type: "saker-link", code, state }, resolve));
      if (!reply?.ok) throw new Error(reply?.error || "Saker for Chrome didn't answer. Open its side panel and try again.");
      setPhase("done");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setPhase("error");
    }
  }
  return (
    <div className="dsk-auth">
      <main className="dsk-auth-card" aria-labelledby="chr-title">
        <span className="dsk-auth-mark"><SakerMark size={30} /></span>
        {phase === "done" ? (
          <>
            <h1 id="chr-title">Saker for Chrome is ready</h1>
            <p>Go back to the Saker side panel and tell it what to do. You can close this tab.</p>
            <div className="dsk-auth-actions"><button type="button" className="dsk-btn dsk-btn-quiet" onClick={() => window.close()}>Close this tab</button>
              <button type="button" className="dsk-btn dsk-btn-text" onClick={onDone}>Open Saker here</button></div>
          </>
        ) : (
          <>
            <h1 id="chr-title">Connect Saker for Chrome?</h1>
            <p>Saker can then work in this Chrome: on tabs you share with it and sites where you're signed in. It asks before each new website, and before it sends, buys or posts anything.</p>
            {error && <div className="dsk-auth-error" role="alert">{error}</div>}
            <div className="dsk-auth-actions">
              <button type="button" className="dsk-btn dsk-btn-go" onClick={() => void connect()} disabled={phase === "busy"}>
                {phase === "busy" ? <Loader2 size={15} className="dsk-spin" aria-hidden /> : null}Connect
              </button>
              <button type="button" className="dsk-btn dsk-btn-text" onClick={onDone}>Not now</button>
            </div>
          </>
        )}
      </main>
    </div>
  );
}
