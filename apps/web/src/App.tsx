import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./lib/auth";
import { useTheme } from "./lib/theme";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import Dashboard from "./pages/Dashboard";
import Projects from "./pages/Projects";
import AgentWorkspace from "./pages/AgentWorkspace";
import IdeWorkspace from "./pages/IdeWorkspace";
import Settings from "./pages/Settings";
import Billing from "./pages/Billing";
import Docs from "./pages/Docs";

function Nav() {
  const { user, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const loc = useLocation();
  const hide = loc.pathname.startsWith("/ide/") || loc.pathname.startsWith("/agent");
  if (hide) {
    return (
      <header className="topnav">
        <Link className="brand" to="/dashboard">
          Kernel <span>AI</span>
        </Link>
        <nav className="navlinks">
          <Link to="/agent" className={loc.pathname.startsWith("/agent") ? "active" : ""}>
            Kernel Agent
          </Link>
          <Link to="/projects">Open in IDE</Link>
          <Link to="/dashboard">Dashboard</Link>
        </nav>
        <button className="ghost" onClick={toggle}>{theme === "dark" ? "Light" : "Dark"}</button>
        {user && <button className="ghost" onClick={() => void logout()}>Log out</button>}
      </header>
    );
  }
  return (
    <header className="topnav">
      <Link className="brand" to="/">
        Kernel <span>AI</span>
      </Link>
      <nav className="navlinks">
        {user ? (
          <>
            <Link to="/dashboard">Dashboard</Link>
            <Link to="/agent">Kernel Agent</Link>
            <Link to="/projects">Projects</Link>
            <Link to="/billing">Billing</Link>
            <Link to="/settings">Settings</Link>
            <Link to="/docs">Docs</Link>
          </>
        ) : (
          <>
            <Link to="/docs">Docs</Link>
            <Link to="/login">Log in</Link>
          </>
        )}
      </nav>
      <button className="ghost" onClick={toggle}>{theme === "dark" ? "Light" : "Dark"}</button>
      {user ? (
        <button className="ghost" onClick={() => void logout()}>Log out</button>
      ) : (
        <Link to="/signup"><button className="primary">Get started</button></Link>
      )}
    </header>
  );
}

function Private({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <div className="page muted">Loading…</div>;
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

export default function App() {
  return (
    <div className="shell">
      <Nav />
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<Login />} />
        <Route path="/signup" element={<Signup />} />
        <Route path="/docs" element={<Docs />} />
        <Route path="/dashboard" element={<Private><Dashboard /></Private>} />
        <Route path="/projects" element={<Private><Projects /></Private>} />
        <Route path="/agent" element={<Private><AgentWorkspace /></Private>} />
        <Route path="/agent/:projectId" element={<Private><AgentWorkspace /></Private>} />
        <Route path="/ide/:projectId" element={<Private><IdeWorkspace /></Private>} />
        <Route path="/settings" element={<Private><Settings /></Private>} />
        <Route path="/settings/*" element={<Private><Settings /></Private>} />
        <Route path="/billing" element={<Private><Billing /></Private>} />
      </Routes>
    </div>
  );
}
