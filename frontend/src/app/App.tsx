import { useEffect, useState } from "react";
import AuthScreen from "../components/AuthScreen";
import { getToken } from "../lib/api";
import WorkApp from "../work/WorkApp";

// Apply the saved or system theme before first paint of any screen, including sign-in.
const savedTheme = localStorage.getItem("saker_theme");
document.documentElement.dataset.theme = savedTheme === "dark" || savedTheme === "light" ? savedTheme
  : window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";

export default function App() {
  const [authed, setAuthed] = useState(Boolean(getToken()));
  useEffect(() => {
    const expired = () => setAuthed(false);
    window.addEventListener("falcon:auth-expired", expired);
    return () => window.removeEventListener("falcon:auth-expired", expired);
  }, []);
  useEffect(() => { document.title = authed ? "Saker Work" : "Sign in to Saker"; }, [authed]);
  if (!authed) return <AuthScreen onAuthed={() => setAuthed(true)} />;
  return <WorkApp onSignOut={() => setAuthed(false)} />;
}
