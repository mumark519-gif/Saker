import { useCallback, useEffect, useRef, useState } from "react";
import AuthScreen from "../components/AuthScreen";
import { ApiError, exchangeHandoff, getToken, handoffToCode, logout, renewSessionIfDue } from "../lib/api";
import { clearPendingChrome, peekPendingChrome, savePendingChrome } from "../lib/sharedSignIn";
import { clearIncoming, clearPendingDesktop, hasPendingCode, peekPendingDesktop, readIncoming, savePendingCode, savePendingDesktop, sharedSignIn, takePendingCode } from "../lib/sharedSignIn";
import { ChromeConnect, DesktopHandoff, DesktopSignIn, desktopBrowserSignIn } from "../components/DesktopSignIn";
import WorkApp from "../work/WorkApp";
import PublicReceipt from "../work/PublicReceipt";
import SharedConversation from "../work/SharedConversation";
import { BRAND } from "../work/brand";

// Apply the saved or system theme before first paint of any screen, including sign-in.
const savedTheme = localStorage.getItem("saker_theme");
document.documentElement.dataset.theme = savedTheme === "dark" || savedTheme === "light" ? savedTheme
  : window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";

const receiptToken = () => window.location.hash.match(/^#\/receipt\/([\w.-]+)$/)?.[1] ?? null;
const sharedToken = () => window.location.hash.match(/^#\/shared\/([\w.-]+)$/)?.[1] ?? null;

// Read once, before anything rewrites the address.
const incoming = readIncoming();
// The desktop app hands a finished sign-in to the page that is already open: only the part after # changes,
// so nothing loads. Load again, and the line above picks it up.
window.addEventListener("hashchange", () => { if (readIncoming()) window.location.reload(); });

export default function App() {
  const [receipt, setReceipt] = useState(receiptToken);
  const [shared, setShared] = useState(sharedToken);
  useEffect(() => {
    const onHash = () => { setReceipt(receiptToken()); setShared(sharedToken()); };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const [authed, setAuthed] = useState(Boolean(getToken()) && incoming?.kind !== "signout");
  const [busy, setBusy] = useState<string | null>(incoming && incoming.kind !== "desktop" && incoming.kind !== "chrome" ? "Signing you in…" : null);
  const [chromeLink, setChromeLink] = useState<{ ext: string; state: string } | null>(() => incoming?.kind === "chrome" ? { ext: incoming.ext, state: incoming.state } : peekPendingChrome());
  // In the browser: Saker for desktop asked to be signed in (cleared once handed over or cancelled).
  const [desktopState, setDesktopState] = useState<string | null>(() => incoming?.kind === "desktop" ? incoming.state : peekPendingDesktop());
  // In the app: sign in through the browser unless the person chose the form.
  const [formInApp, setFormInApp] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [mfaChallenge, setMfaChallenge] = useState("");
  const [authMode, setAuthMode] = useState<"login" | "register">(incoming?.kind === "continue" ? incoming.mode : "login");
  const [forCode, setForCode] = useState(incoming?.kind === "continue" || hasPendingCode());
  const started = useRef(false);

  useEffect(() => {
    const expired = () => setAuthed(false);
    window.addEventListener("falcon:auth-expired", expired);
    return () => window.removeEventListener("falcon:auth-expired", expired);
  }, []);

  // Keep the sign-in fresh while Saker is open, and when you come back to the tab.
  useEffect(() => {
    if (!authed) return;
    void renewSessionIfDue();
    const onVisible = () => { if (document.visibilityState === "visible") void renewSessionIfDue(); };
    const timer = window.setInterval(() => void renewSessionIfDue(), 6 * 60 * 60 * 1000);
    document.addEventListener("visibilitychange", onVisible);
    return () => { window.clearInterval(timer); document.removeEventListener("visibilitychange", onVisible); };
  }, [authed]);

  const goToCode = useCallback(async (next: string) => {
    setBusy("Opening Saker Code…");
    try {
      window.location.replace(await handoffToCode(next));
    } catch (err) {
      setBusy(null);
      setForCode(false);
      setAuthError(err instanceof ApiError ? err.message : "Couldn't open Saker Code. Try again from the app switch.");
    }
  }, []);

  useEffect(() => {
    if (started.current || !incoming) return;
    started.current = true;
    clearIncoming();
    if (incoming.kind === "signout") {
      logout();
      setAuthed(false);
      if (incoming.from === "code") { window.location.replace(BRAND.siteUrl); return; }
      setBusy(null);
      return;
    }
    if (incoming.kind === "chrome") {
      savePendingChrome({ ext: incoming.ext, state: incoming.state });
      return;
    }
    if (incoming.kind === "desktop") {
      savePendingDesktop(incoming.state);
      return;
    }
    if (incoming.kind === "continue") {
      if (getToken()) { void goToCode(incoming.next); return; }
      savePendingCode(incoming.next);
      setBusy(null);
      return;
    }
    exchangeHandoff(incoming.token)
      .then((result) => {
        if (result.mfa_required && result.mfa_challenge) setMfaChallenge(result.mfa_challenge);
        else setAuthed(true);
      })
      .catch((err) => setAuthError(err instanceof ApiError ? err.message : "Couldn't sign you in. Sign in again."))
      .finally(() => setBusy(null));
  }, [goToCode]);

  const onAuthed = useCallback(() => {
    const next = takePendingCode();
    if (next) { void goToCode(next); return; }
    setAuthed(true);
  }, [goToCode]);

  const onSignOut = useCallback(() => {
    setAuthed(false);
    // Signing out here signs you out of Saker Code too.
    if (sharedSignIn) window.location.assign(`${BRAND.codeUrl}/auth/signout?from=work`);
  }, []);

  useEffect(() => { if (!receipt) document.title = authed ? "Saker Work" : "Sign in to Saker"; }, [authed, receipt]);
  // Shared receipts are public: they open with or without an account.
  if (receipt) return <PublicReceipt token={receipt} />;
  if (shared) return <SharedConversation token={shared} />;
  if (busy) return <QuietWait label={busy} />;
  if (authed && chromeLink) {
    return <ChromeConnect ext={chromeLink.ext} state={chromeLink.state} onDone={() => { clearPendingChrome(); setChromeLink(null); }} />;
  }
  if (authed && desktopState) {
    return <DesktopHandoff state={desktopState} onDone={() => { clearPendingDesktop(); setDesktopState(null); }} />;
  }
  if (!authed && !formInApp && !desktopState && desktopBrowserSignIn()) {
    return <DesktopSignIn onUseForm={() => setFormInApp(true)} />;
  }
  if (!authed) {
    return (
      <AuthScreen
        onAuthed={onAuthed}
        product={forCode ? "code" : "work"}
        initialMode={authMode}
        initialError={authError}
        initialMfaChallenge={mfaChallenge}
        onModeChange={setAuthMode}
      />
    );
  }
  return <WorkApp onSignOut={onSignOut} />;
}

/** Moving between Saker Work and Saker Code: nothing on screen if it's quick, a quiet spinner if it isn't. */
function QuietWait({ label }: { label: string }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => { const t = window.setTimeout(() => setSlow(true), 700); return () => window.clearTimeout(t); }, []);
  return <div className="auth-premium-wait" role="status" aria-label={label}>{slow && <span className="auth-premium-spinner" aria-hidden="true" />}</div>;
}
