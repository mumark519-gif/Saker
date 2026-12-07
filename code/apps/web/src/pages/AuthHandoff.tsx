import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { usePageTitle } from "../lib/pageTitle";
import { BRAND } from "../brand";
import Login from "./Login";
import Signup from "./Signup";
import { safeNext, sharedSignIn, signInUrl } from "../lib/sharedSignIn";

function Waiting({ text, error, onRetry }: { text: string; error?: string; onRetry?: () => void }) {
  // Switching between Saker Work and Saker Code should feel like one app: a quick switch shows nothing at all,
  // and a slow one shows only a quiet spinner (the words are for screen readers).
  const [slow, setSlow] = useState(false);
  useEffect(() => { const t = window.setTimeout(() => setSlow(true), 700); return () => window.clearTimeout(t); }, []);
  return (
    <div className="handoff-screen" role="status" aria-label={error ? undefined : text}>
      {error ? (
        <div className="handoff-card">
          <strong>Couldn't sign you in</strong>
          <p>{error}</p>
          {onRetry && <button type="button" className="primary" onClick={onRetry}>Sign in again</button>}
        </div>
      ) : (
        slow && <span className="handoff-spinner" aria-hidden="true" />
      )}
    </div>
  );
}

/** /login and /signup: one Saker sign-in, shared with Saker Work. */
export function SakerSignIn({ mode }: { mode: "login" | "register" }) {
  const [params] = useSearchParams();
  const location = useLocation();
  usePageTitle(mode === "register" ? "/signup" : "/login");
  const next = safeNext(params.get("next") || (location.state as { from?: string } | null)?.from);
  useEffect(() => {
    if (sharedSignIn) window.location.replace(signInUrl(next, mode));
  }, [mode, next]);
  if (!sharedSignIn) return mode === "register" ? <Signup /> : <Login />;
  return <Waiting text="Taking you to Saker sign-in…" />;
}

/** /auth/continue#token=…&next=… : finish a sign-in that happened in Saker Work. */
export function AuthContinue() {
  const navigate = useNavigate();
  const { refresh, user } = useAuth();
  const [error, setError] = useState("");
  const started = useRef(false);
  usePageTitle("/login", "Signing in · Saker Code");
  const hash = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  const next = safeNext(hash.get("next"));

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const token = hash.get("token");
    window.history.replaceState({}, "", window.location.pathname);
    if (!token) {
      if (user) { navigate(next, { replace: true }); return; }
      setError("This sign-in link is incomplete.");
      return;
    }
    api.handoff(token)
      .then(() => refresh())
      .then(() => navigate(next, { replace: true }))
      .catch((err) => setError(err instanceof Error ? err.message : "Sign in again to continue."));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return <Waiting text="Opening Saker Code" error={error} onRetry={() => window.location.assign(signInUrl(next))} />;
}

/** /auth/signout?from=work : Saker Work signed out, so sign out here too and go back. */
export function AuthSignOut() {
  const started = useRef(false);
  usePageTitle("/login", "Signing out · Saker");
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    void api.logout().catch(() => undefined).finally(() => window.location.replace(`${BRAND.workUrl.replace(/\/$/, "")}/#/`));
  }, []);
  return <Waiting text="Signing you out…" />;
}
