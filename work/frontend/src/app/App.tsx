import { useEffect, useState } from "react";
import AuthScreen from "../components/AuthScreen";
import { getToken } from "../lib/api";
import WorkApp from "../work/WorkApp";
import PublicReceipt from "../work/PublicReceipt";

// Apply the saved or system theme before first paint of any screen, including sign-in.
const savedTheme = localStorage.getItem("saker_theme");
document.documentElement.dataset.theme = savedTheme === "dark" || savedTheme === "light" ? savedTheme
  : window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";

const receiptToken = () => window.location.hash.match(/^#\/receipt\/([\w.-]+)$/)?.[1] ?? null;

export default function App() {
  const [receipt, setReceipt] = useState(receiptToken);
  useEffect(() => {
    const onHash = () => setReceipt(receiptToken());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const [authed, setAuthed] = useState(Boolean(getToken()));
  useEffect(() => {
    const expired = () => setAuthed(false);
    window.addEventListener("falcon:auth-expired", expired);
    return () => window.removeEventListener("falcon:auth-expired", expired);
  }, []);
  useEffect(() => { if (!receipt) document.title = authed ? "Saker Work" : "Sign in to Saker"; }, [authed, receipt]);
  // Shared receipts are public: they open with or without an account.
  if (receipt) return <PublicReceipt token={receipt} />;
  if (!authed) return <AuthScreen onAuthed={() => setAuthed(true)} />;
  return <WorkApp onSignOut={() => setAuthed(false)} />;
}
