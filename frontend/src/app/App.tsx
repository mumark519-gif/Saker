import { useEffect, useState } from "react";
import AuthScreen from "../components/AuthScreen";
import { getToken } from "../lib/api";
import WorkApp from "../work/WorkApp";

export default function App() {
  const [authed, setAuthed] = useState(Boolean(getToken()));
  useEffect(() => {
    const expired = () => setAuthed(false);
    window.addEventListener("falcon:auth-expired", expired);
    return () => window.removeEventListener("falcon:auth-expired", expired);
  }, []);
  useEffect(() => { document.title = authed ? "Falcon Work" : "Sign in to Falcon Work"; }, [authed]);
  if (!authed) return <AuthScreen onAuthed={() => setAuthed(true)} />;
  return <WorkApp onSignOut={() => setAuthed(false)} />;
}
