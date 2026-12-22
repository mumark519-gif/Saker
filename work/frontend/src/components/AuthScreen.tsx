import "@fontsource-variable/newsreader";
import { useOnReturn } from "../lib/onReturn";
import { useEffect, useId, useRef, useState } from "react";
import { takeSignIn } from "../lib/arrival";
import { inAppBrowser, openInChromeLink } from "../lib/inAppBrowser";
import { SakerMark } from "./SakerMark";
import { BRAND } from "../work/brand";
import {
  login, register, completeMfaLogin, verifyEmail, resendVerification, ApiError,
  getSocialProviders, getSocialAuthorizationUrl, exchangeSocialTicket,
  requestPasswordReset, resetPassword, requestEmailCode, verifyEmailCode,
} from "../lib/api";
import { loadGoogleAds, trackSignUp } from "../lib/googleAds";

const looksLikeEmail = (value: string) => /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(value.trim());

/** A rough password strength (0-4), for the meter when creating an account. */
function strength(password: string): number {
  if (!password) return 0;
  let score = 0;
  if (password.length >= 12) score += 1;
  if (password.length >= 16) score += 1;
  if (/[a-z]/.test(password) && /[A-Z]/.test(password)) score += 1;
  if (/\d/.test(password) && /[^A-Za-z0-9]/.test(password)) score += 1;
  if (/^(.)\1+$/.test(password) || /password|123456|qwerty|saker/i.test(password)) score = Math.min(score, 1);
  return Math.min(4, score);
}
const STRENGTH = ["Too short", "Weak", "Okay", "Strong", "Very strong"];

/** Six boxes for a code: type, paste or let the phone fill it from the email. */
function CodeBoxes({ value, onChange, onDone, disabled }: { value: string; onChange: (v: string) => void; onDone: (v: string) => void; disabled?: boolean }) {
  const boxes = useRef<(HTMLInputElement | null)[]>([]);
  const digits = value.padEnd(6, " ").slice(0, 6).split("");
  const set = (next: string) => {
    const clean = next.replace(/\D/g, "").slice(0, 6);
    onChange(clean);
    if (clean.length === 6) onDone(clean);
    boxes.current[Math.min(clean.length, 5)]?.focus();
  };
  return (
    <div className="auth-code-boxes" role="group" aria-label="6-digit code">
      {digits.map((d, i) => (
        <input key={i} ref={(el) => { boxes.current[i] = el; }} inputMode="numeric" pattern="[0-9]*" maxLength={6}
          autoComplete={i === 0 ? "one-time-code" : "off"} aria-label={`Digit ${i + 1}`} disabled={disabled}
          value={d.trim()} autoFocus={i === 0}
          onFocus={(e) => e.target.select()}
          onChange={(e) => {
            const raw = e.target.value.replace(/\D/g, "");
            if (raw.length >= 6) { set(raw.slice(-6)); return; } // filled by the phone from the email
            // Typing over a box that already has a digit: keep only the new digit, so the rest of the code stays put.
            const typed = raw.length === 2 && d.trim() ? (raw[0] === d ? raw[1] : raw[0]) : raw;
            if (typed.length > 1) { set(value.slice(0, i) + typed); return; } // a few digits pasted at once
            set(value.slice(0, i) + typed + value.slice(i + 1));
          }}
          onKeyDown={(e) => {
            if (e.key === "Backspace" && !d.trim() && i > 0) { boxes.current[i - 1]?.focus(); onChange(value.slice(0, i - 1)); }
            if (e.key === "ArrowLeft" && i > 0) boxes.current[i - 1]?.focus();
            if (e.key === "ArrowRight" && i < 5) boxes.current[i + 1]?.focus();
          }}
          onPaste={(e) => { e.preventDefault(); set(e.clipboardData.getData("text")); }} />
      ))}
    </div>
  );
}

function GoogleMark() {
  return (
    <svg className="auth-provider-mark" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.4h6.5c-.3 1.5-1.2 2.8-2.5 3.6v3h4c2.3-2.2 3.5-5.3 3.5-8.7z" />
      <path fill="#34A853" d="M12 24c3.2 0 5.9-1.1 7.9-2.9l-4-3c-1.1.8-2.5 1.2-3.9 1.2-3 0-5.6-2-6.5-4.8H1.4v3.1C3.4 21.3 7.4 24 12 24z" />
      <path fill="#FBBC05" d="M5.5 14.5c-.2-.7-.4-1.4-.4-2.1s.1-1.4.4-2.1V7.2H1.4C.5 8.9 0 10.4 0 12.4s.5 3.5 1.4 5.2l4.1-3.1z" />
      <path fill="#EA4335" d="M12 4.8c1.7 0 3.3.6 4.5 1.8l3.4-3.4C17.9 1.2 15.2 0 12 0 7.4 0 3.4 2.7 1.4 6.8l4.1 3.1C6.4 6.8 9 4.8 12 4.8z" />
    </svg>
  );
}

function GitHubMark() {
  return (
    <svg className="auth-provider-mark" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="currentColor" d="M12 .5C5.4.5 0 5.9 0 12.5c0 5.3 3.4 9.8 8.2 11.4.6.1.8-.3.8-.6v-2.1c-3.3.7-4-1.6-4-1.6-.5-1.3-1.3-1.7-1.3-1.7-1-.7.1-.7.1-.7 1.1.1 1.7 1.2 1.7 1.2 1 .1.7 1.6 2.8 1.1.1-.8.4-1.3.8-1.6-2.7-.3-5.5-1.3-5.5-6 0-1.3.5-2.4 1.2-3.3-.1-.3-.5-1.5.1-3.1 0 0 1-.3 3.3 1.2a11.4 11.4 0 0 1 6 0c2.3-1.5 3.3-1.2 3.3-1.2.6 1.6.2 2.8.1 3.1.8.9 1.2 2 1.2 3.3 0 4.7-2.8 5.7-5.5 6 .4.4.8 1.1.8 2.2v3.2c0 .3.2.7.8.6A12 12 0 0 0 24 12.5C24 5.9 18.6.5 12 .5z" />
    </svg>
  );
}

type AuthProps = {
  onAuthed: () => void;
  /** Which product the person is heading to. One sign-in covers both. */
  product?: "work" | "code";
  initialMode?: "login" | "register";
  initialError?: string | null;
  initialMfaChallenge?: string;
  onModeChange?: (mode: "login" | "register") => void;
};

export default function AuthScreen({
  onAuthed, product = "work", initialMode = "login", initialError = null, initialMfaChallenge = "", onModeChange,
}: AuthProps) {
  const [mode, setModeState] = useState<"login" | "register">(initialMode);
  const setMode = (next: "login" | "register") => { setModeState(next); onModeChange?.(next); };
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(initialError);
  const [busy, setBusy] = useState(false);
  const [socialBusy, setSocialBusy] = useState<"google" | "github" | null>(null);
  useOnReturn(() => setSocialBusy(null));
  const [mfaChallenge, setMfaChallenge] = useState(initialMfaChallenge);
  const [mfaCode, setMfaCode] = useState("");
  const [verificationPending, setVerificationPending] = useState(false);
  const [verificationToken, setVerificationToken] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const verificationStarted = useRef(false);
  const [socialProviders, setSocialProviders] = useState<Record<string, boolean>>({});
  const titleId = useId();
  const [resetToken] = useState(() => new URLSearchParams(window.location.search).get("reset_token") || "");
  const [forgot, setForgot] = useState(false);
  const [resetDone, setResetDone] = useState(false);
  // Sign in with a code sent by email (no password), like Claude.
  const [codeStep, setCodeStep] = useState<"off" | "email" | "code">("off");
  const [codeEmail, setCodeEmail] = useState("");
  const [code, setCode] = useState("");
  const [resendIn, setResendIn] = useState(0);
  const [capsLock, setCapsLock] = useState(false);
  // Inside Instagram's, Facebook's or another app's built-in browser, Google refuses to sign anyone in.
  const [inApp] = useState(() => (typeof navigator === "undefined" ? null : inAppBrowser(navigator.userAgent)));
  const chromeLink = inApp ? openInChromeLink(navigator.userAgent, window.location.href) : null;
  const copyLink = async () => {
    const link = `${window.location.origin}/`;
    try {
      await navigator.clipboard.writeText(link);
      setNotice("Link copied. Paste it into Safari or Chrome, then continue with Google there.");
    } catch {
      setNotice(`Open ${link} in Safari or Chrome, then continue with Google there.`);
    }
  };
  useEffect(() => {
    if (resendIn <= 0) return;
    const t = window.setTimeout(() => setResendIn((n) => n - 1), 1000);
    return () => window.clearTimeout(t);
  }, [resendIn]);

  const sendCode = async (address: string) => {
    setError(null);
    setNotice(null);
    if (!looksLikeEmail(address)) { setCodeEmail(address); setCodeStep("email"); if (address) setError("Enter a valid email address."); return; }
    setBusy(true);
    try {
      const sent = await requestEmailCode(address.trim());
      setCodeEmail(address.trim());
      setCode(sent.code && sent.delivery !== "email" ? sent.code : "");
      setCodeStep("code");
      setResendIn(30);
      if (sent.delivery !== "email") setNotice("Email isn't set up on this server, so the code is filled in for you.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't send a code. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const checkCode = async (value: string) => {
    if (value.length !== 6 || busy) return;
    setError(null);
    setBusy(true);
    try {
      const result = await verifyEmailCode(codeEmail, value);
      if (result.new_account) await trackSignUp();
      if (result.mfa_required && result.mfa_challenge) { setCodeStep("off"); setMfaChallenge(result.mfa_challenge); return; }
      onAuthed();
    } catch (err) {
      setCode("");
      setError(err instanceof ApiError ? err.message : "That code didn't work. Try again.");
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    loadGoogleAds(); // only on Saker's live site; see lib/googleAds.ts
    void getSocialProviders().then(setSocialProviders).catch(() => setSocialProviders({}));
    const token = new URLSearchParams(window.location.search).get("token");
    const oauthTicket = new URLSearchParams(window.location.hash.replace(/^#/, "")).get("oauth_ticket");
    const oauthError = new URLSearchParams(window.location.hash.replace(/^#/, "")).get("oauth_error");
    if (oauthError) {
      window.history.replaceState({}, "", window.location.pathname);
      setError(oauthError);
    }
    if (oauthTicket && !verificationStarted.current) {
      verificationStarted.current = true;
      window.history.replaceState({}, "", window.location.pathname);
      setBusy(true);
      exchangeSocialTicket(oauthTicket).then(async (result) => {
        if (result.new_account) await trackSignUp();
        if (result.mfa_required && result.mfa_challenge) setMfaChallenge(result.mfa_challenge);
        else onAuthed();
      }).catch((err) => setError(err instanceof ApiError ? err.message : "Social sign-in failed."))
        .finally(() => setBusy(false));
      return;
    }
    if (!token || verificationStarted.current) return;
    verificationStarted.current = true;
    setBusy(true);
    verifyEmail(token)
      .then(() => {
        setNotice("Email verified. You can sign in.");
        window.history.replaceState({}, "", window.location.pathname);
      })
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : "Email verification failed.");
      })
      .finally(() => setBusy(false));
  }, [onAuthed]);

  // From the saker.llc homepage: start Google (or GitHub) right away, or carry over the email typed there.
  const arrived = useRef(takeSignIn());
  useEffect(() => {
    const a = arrived.current;
    if (!a) return;
    if (a.email) {
      setEmail(a.email);
      if (a.signup) setMode("register");
      else setUsername(a.email);  // signing in: "Username or email" takes the email too
    }
    if (a.start === "google" && inApp) arrived.current = null; // Google would refuse here; the screen says why
    else if (a.start && socialProviders[a.start]) { arrived.current = null; void startSocial(a.start); }
    else if (!a.start) arrived.current = null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [socialProviders]);

  const startSocial = async (provider: "google" | "github") => {
    setError(null);
    setNotice(null);
    if (provider === "google" && inApp) {
      if (chromeLink) window.location.assign(chromeLink);
      else void copyLink();
      return;
    }
    if (!socialProviders[provider]) {
      setError(
        provider === "google"
          ? "Google sign-in isn't available right now. Continue with email."
          : "GitHub sign-in isn't available right now. Continue with email.",
      );
      return;
    }
    setSocialBusy(provider);
    try {
      window.location.assign(await getSocialAuthorizationUrl(provider));
    } catch (err) {
      setSocialBusy(null);
      setError(err instanceof ApiError ? err.message : "Social sign-in is unavailable.");
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);

    if (!username.trim() || !password || (mode === "register" && !email.trim())) {
      setError(mode === "register" ? "Enter a username, email and password." : "Enter your username or email and your password.");
      return;
    }
    if (mode === "register" && password.length < 12) {
      setError("Use at least 12 characters and avoid common passwords or account details.");
      return;
    }

    setBusy(true);
    try {
      if (mode === "register") {
        const registration = await register(username.trim(), email.trim(), password);
        await trackSignUp();
        if (registration.email_verification_required) {
          setVerificationPending(true);
          setVerificationToken(registration.verification_token || "");
          setNotice(
            registration.delivery === "email"
              ? "Check your email for a verification link."
              : "Account created. Use the button below to verify your email and continue.",
          );
          return;
        }
      } else {
        const result = await login(username.trim(), password);
        if (result.email_verification_required) {
          setVerificationPending(true);
          setVerificationToken("");
          setNotice("Verify your email to finish signing in. Didn't get the email? Send it again below.");
          return;
        }
        if (result.mfa_required && result.mfa_challenge) {
          setMfaChallenge(result.mfa_challenge);
          return;
        }
      }
      onAuthed();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const submitMfa = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!mfaCode.trim()) {
      setError("Enter your authenticator or recovery code.");
      return;
    }
    setBusy(true);
    try {
      await completeMfaLogin(mfaChallenge, mfaCode.trim());
      onAuthed();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "MFA verification failed.");
    } finally {
      setBusy(false);
    }
  };

  const sendReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!username.trim()) { setError("Enter your username or email."); return; }
    setBusy(true);
    try {
      await requestPasswordReset(username.trim());
      setNotice("If an account matches, we've emailed a link to reset your password. It expires in 2 hours.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't send the reset link. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const saveNewPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (password.length < 12) { setError("Use at least 12 characters."); return; }
    setBusy(true);
    try {
      await resetPassword(resetToken, password);
      window.history.replaceState({}, "", window.location.pathname + window.location.hash);
      setResetDone(true);
      setPassword("");
      setNotice("Password updated. Sign in with your new password.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "This reset link has expired. Request a new one.");
    } finally {
      setBusy(false);
    }
  };

  if (resetToken && !resetDone) {
    return (
      <div className="auth-premium" data-mode="login" data-product={product}>
        <div className="auth-premium-atmosphere" aria-hidden="true" />
        <main className="auth-premium-stage" aria-labelledby={titleId}>
          <header className="auth-premium-brand">
            <div className="auth-premium-mark" aria-hidden="true"><SakerMark size={22} /></div>
            <div><strong>Saker</strong><span>Work</span></div>
          </header>
          <section className="auth-premium-panel">
            <div className="auth-premium-copy">
              <h1 id={titleId}>Choose a new password</h1>
              <p>You'll be signed out everywhere else.</p>
            </div>
            {error && <div className="auth-premium-alert error" role="alert">{error}</div>}
            <form className="auth-premium-form" onSubmit={saveNewPassword}>
              <label>
                <span>New password</span>
                <div className="auth-password-field">
                  <input type={showPassword ? "text" : "password"} minLength={12} placeholder="At least 12 characters"
                    value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" autoFocus />
                  <button type="button" className="auth-password-toggle" onClick={() => setShowPassword((v) => !v)}>{showPassword ? "Hide" : "Show"}</button>
                </div>
              </label>
              <button className="auth-premium-submit" type="submit" disabled={busy}>{busy ? "Saving…" : "Save new password"}</button>
            </form>
          </section>
        </main>
      </div>
    );
  }

  const heading = codeStep === "code"
    ? "Check your email"
    : codeStep === "email"
      ? mode === "register" ? "Sign up with your email" : "Sign in with a code"
    : mfaChallenge
    ? "Verify it’s you"
    : forgot
      ? "Reset your password"
    : verificationPending
      ? "Confirm your email"
      : mode === "login"
        ? "Welcome back"
        : "Create your account";

  const supporting = codeStep === "code"
    ? `We sent a 6-digit code to ${codeEmail}. It expires in 10 minutes.`
    : codeStep === "email"
      ? "We'll email you a 6-digit code. No password needed."
    : mfaChallenge
    ? "Enter a current authenticator code or one unused recovery code."
    : forgot
      ? "Enter your username or email and we'll send you a link."
    : verificationPending
      ? `Verify ${email || "your email"} before signing in.`
      : mode === "login"
        ? product === "code"
          ? "Sign in to continue to Saker Code. One account for Work and Code."
          : "Sign in to pick up your tasks where Saker left off."
        : "One Saker account for Saker Work and Saker Code.";

  return (
    <div className="auth-premium" data-mode={mode} data-product={product}>
      <div className="auth-premium-atmosphere" aria-hidden="true" />
      <main className="auth-premium-stage" aria-labelledby={titleId}>
        <header className="auth-premium-brand">
          <div className="auth-premium-mark" aria-hidden="true"><SakerMark size={22} /></div>
          <div>
            <strong>Saker</strong>
            <span>Work</span>
          </div>
        </header>

        <section className="auth-premium-panel">
          {!verificationPending && !mfaChallenge && !forgot && codeStep === "off" && (
            <div className="auth-premium-tabs" role="tablist" aria-label="Account mode">
              <button
                type="button"
                role="tab"
                aria-selected={mode === "login"}
                className={mode === "login" ? "active" : ""}
                onClick={() => { setMode("login"); setError(null); setNotice(null); }}
              >
                Sign in
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "register"}
                className={mode === "register" ? "active" : ""}
                onClick={() => { setMode("register"); setError(null); setNotice(null); }}
              >
                Create account
              </button>
            </div>
          )}

          <div className="auth-premium-copy">
            <h1 id={titleId}>{heading}</h1>
            <p>{supporting}</p>
          </div>

          {error && <div className="auth-premium-alert error" role="alert">{error}</div>}
          {notice && <div className="auth-premium-alert success" role="status">{notice}</div>}

          {!verificationPending && !mfaChallenge && !forgot && codeStep === "off" && (
            <div className="auth-premium-social">
              {inApp && (
                <p className="auth-inapp" role="note">
                  Google doesn't allow sign-in inside {inApp === "this app" ? "an app's built-in browser" : `${inApp}'s browser`}.
                  {chromeLink ? " Open Saker in Chrome to use Google, or continue with email below." : " Open Saker in Safari or Chrome to use Google, or continue with email below."}
                </p>
              )}
              <button
                type="button"
                className="auth-social-primary"
                disabled={busy || socialBusy !== null}
                onClick={() => void startSocial("google")}
              >
                <GoogleMark />
                <span>
                  {inApp
                    ? chromeLink ? "Open in Chrome to use Google" : "Copy link to open in your browser"
                    : socialBusy === "google" ? "Redirecting to Google…" : mode === "login" ? "Continue with Google" : "Sign up with Google"}
                </span>
              </button>
              <button
                type="button"
                className="auth-social-secondary"
                disabled={busy || socialBusy !== null}
                onClick={() => void startSocial("github")}
              >
                <GitHubMark />
                <span>{socialBusy === "github" ? "Redirecting to GitHub…" : "Continue with GitHub"}</span>
              </button>
            </div>
          )}

          {!verificationPending && !mfaChallenge && !forgot && codeStep === "off" && (
            <div className="auth-premium-divider" role="separator" aria-label="Or continue with email">
              <span>or continue with email</span>
            </div>
          )}

          {codeStep === "email" ? (
            <form className="auth-premium-form" onSubmit={(e) => { e.preventDefault(); void sendCode(codeEmail); }}>
              <label>
                <span>Email</span>
                <input type="email" placeholder="you@company.com" value={codeEmail} onChange={(e) => setCodeEmail(e.target.value)}
                  autoComplete="email" autoFocus />
              </label>
              <button className="auth-premium-submit" type="submit" disabled={busy}>{busy ? "Sending…" : "Email me a code"}</button>
              <button type="button" className="auth-premium-link" onClick={() => { setCodeStep("off"); setError(null); }}>
                {mode === "register" ? "Use a password instead" : "Sign in with a password"}
              </button>
            </form>
          ) : codeStep === "code" ? (
            <form className="auth-premium-form" onSubmit={(e) => { e.preventDefault(); void checkCode(code); }}>
              <CodeBoxes value={code} onChange={setCode} onDone={(v) => void checkCode(v)} disabled={busy} />
              <button className="auth-premium-submit" type="submit" disabled={busy || code.length !== 6}>{busy ? "Checking…" : "Continue"}</button>
              <div className="auth-code-row">
                <button type="button" className="auth-premium-link" disabled={busy || resendIn > 0} onClick={() => void sendCode(codeEmail)}>
                  {resendIn > 0 ? `Send a new code in ${resendIn}s` : "Send a new code"}
                </button>
                <button type="button" className="auth-premium-link" onClick={() => { setCodeStep("email"); setCode(""); setError(null); setNotice(null); }}>
                  Use a different email
                </button>
              </div>
              <p className="auth-code-hint">Can't find it? Check your spam or promotions folder. If you asked for more than one, any code from the last 10 minutes works.</p>
            </form>
          ) : forgot ? (
            <form className="auth-premium-form" onSubmit={sendReset}>
              <label>
                <span>Username or email</span>
                <input type="text" placeholder="you@company.com" value={username}
                  onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus />
              </label>
              <button className="auth-premium-submit" type="submit" disabled={busy}>{busy ? "Sending…" : "Send reset link"}</button>
              <button type="button" className="auth-premium-link" onClick={() => { setForgot(false); setError(null); setNotice(null); }}>
                Back to sign in
              </button>
            </form>
          ) : verificationPending ? (
            <div className="auth-premium-stack">
              {verificationToken && (
                <button
                  className="auth-premium-submit"
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    setError(null);
                    try {
                      await verifyEmail(verificationToken);
                      setVerificationPending(false);
                      setVerificationToken("");
                      setMode("login");
                      setNotice("Email verified. Sign in to continue.");
                    } catch (err) {
                      setError(err instanceof ApiError ? err.message : "Email verification failed.");
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  {busy ? "Verifying…" : "Verify development account"}
                </button>
              )}
              <button
                type="button"
                className="auth-premium-ghost"
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  setError(null);
                  try {
                    const result = await resendVerification(username.trim());
                    setVerificationToken(result.verification_token || "");
                    setNotice(result.message);
                  } catch (err) {
                    setError(err instanceof ApiError ? err.message : "Could not resend verification.");
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Resend verification email
              </button>
              <button
                type="button"
                className="auth-premium-link"
                onClick={() => {
                  setVerificationPending(false);
                  setVerificationToken("");
                  setMode("login");
                  setError(null);
                }}
              >
                Back to sign in
              </button>
            </div>
          ) : mfaChallenge ? (
            <form className="auth-premium-form" onSubmit={submitMfa}>
              <label>
                <span>Security code</span>
                <input
                  type="text"
                  placeholder="Authenticator or recovery code"
                  value={mfaCode}
                  onChange={(e) => setMfaCode(e.target.value)}
                  autoComplete="one-time-code"
                  autoFocus
                />
              </label>
              <button className="auth-premium-submit" type="submit" disabled={busy}>
                {busy ? "Verifying…" : "Verify and continue"}
              </button>
              <button
                type="button"
                className="auth-premium-link"
                onClick={() => { setMfaChallenge(""); setMfaCode(""); setError(null); }}
              >
                Use a different account
              </button>
            </form>
          ) : (
            <form className="auth-premium-form" onSubmit={submit}>
              <label>
                <span>{mode === "login" ? "Username or email" : "Username"}</span>
                <input
                  type="text"
                  placeholder={mode === "login" ? "you@company.com" : "your username"}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  autoComplete="username"
                />
              </label>
              {mode === "register" && (
                <label>
                  <span>Email</span>
                  <input
                    type="email"
                    placeholder="you@company.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    autoComplete="email"
                  />
                </label>
              )}
              <label>
                <span>Password</span>
                <div className="auth-password-field">
                  <input
                    type={showPassword ? "text" : "password"}
                    minLength={mode === "register" ? 12 : undefined}
                    placeholder={mode === "register" ? "At least 12 characters" : "Your password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete={mode === "register" ? "new-password" : "current-password"}
                    onKeyUp={(e) => setCapsLock(e.getModifierState?.("CapsLock") ?? false)}
                    onBlur={() => setCapsLock(false)}
                  />
                  <button type="button" className="auth-password-toggle" onClick={() => setShowPassword((value) => !value)}>
                    {showPassword ? "Hide" : "Show"}
                  </button>
                </div>
                {capsLock && <small className="auth-caps" role="status">Caps Lock is on</small>}
                {mode === "register" && password && (
                  <div className="auth-strength" data-level={strength(password)} aria-live="polite">
                    <div className="auth-strength-bar"><span /><span /><span /><span /></div>
                    <small>{password.length < 12 ? `${12 - password.length} more character${12 - password.length === 1 ? "" : "s"}` : STRENGTH[strength(password)]}</small>
                  </div>
                )}
                {mode === "register" && !password && <small>12+ characters. Avoid common passwords and your username or email.</small>}
                {mode === "login" && (
                  <button type="button" className="auth-premium-link auth-forgot" onClick={() => { setForgot(true); setError(null); setNotice(null); }}>
                    Forgot password?
                  </button>
                )}
              </label>
              <button className="auth-premium-submit" type="submit" disabled={busy || socialBusy !== null}>
                {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
              </button>
              <button type="button" className="auth-premium-ghost auth-code-button" disabled={busy || socialBusy !== null}
                onClick={() => void sendCode(mode === "login" ? (looksLikeEmail(username) ? username : "") : email)}>
                {mode === "login" ? "Email me a sign-in code" : "Sign up with just a code (no password)"}
              </button>
            </form>
          )}
        </section>

        <footer className="auth-premium-footer">
          <p>Private by default. Every finished task comes with proof.</p>
          <p className="auth-legal">
            {mode === "register" ? "By creating an account you agree to the " : ""}
            <a href={`${BRAND.siteUrl}/terms`} target="_blank" rel="noreferrer">Terms</a>
            {" and "}
            <a href={`${BRAND.siteUrl}/privacy`} target="_blank" rel="noreferrer">Privacy Policy</a>.
          </p>
        </footer>
      </main>

      <aside className="auth-premium-showcase" aria-hidden="true">
        {product === "code" ? (
          <div className="auth-showcase-card">
            <h2>From issue to pull request, <em>without babysitting.</em></h2>
            <p>Pick a repository or a folder on your computer, describe the change, and close the tab. Saker writes the code, runs your tests and opens the pull request.</p>
            <ul>
              <li>Clone any GitHub repo, or work in a folder on your computer</li>
              <li>Its own terminal and browser in the cloud</li>
              <li>The same account and plan as Saker Work</li>
            </ul>
          </div>
        ) : (
          <div className="auth-showcase-card">
            <h2>AI that gets it <em>done.</em></h2>
            <p>Hand Saker the task: research, a website to update, your inbox, a video to edit, a code change. It works on its own computer, checks its work, and hands it back finished.</p>
            <ul>
              <li>Watch its browser and terminal, live</li>
              <li>Nothing goes out without your OK</li>
              <li>Saker Care keeps looking after your projects</li>
            </ul>
          </div>
        )}
      </aside>
    </div>
  );
}
