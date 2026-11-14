import { Link, NavLink, Outlet } from "react-router-dom";
import {
  Bot,
  Boxes,
  CreditCard,
  FolderGit2,
  History,
  LayoutDashboard,
  MessageSquare,
  Settings,
  Sparkles,
  Gauge,
} from "lucide-react";
import { useAuth } from "../lib/auth";
import { useTheme } from "../lib/theme";
import { useEffect, useState } from "react";
import { api } from "../lib/api";

const items = [
  { to: "/app", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/app/chat", label: "Chat", icon: MessageSquare },
  { to: "/app/projects", label: "Projects", icon: FolderGit2 },
  { to: "/app/agents", label: "Agents", icon: Bot },
  { to: "/app/models", label: "Models", icon: Sparkles },
  { to: "/app/history", label: "History", icon: History },
  { to: "/app/usage", label: "Usage", icon: Gauge },
  { to: "/app/billing", label: "Billing", icon: CreditCard },
  { to: "/app/settings/general", label: "Settings", icon: Settings },
];

export default function AppShell() {
  const { user, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const [credits, setCredits] = useState<number | null>(null);

  useEffect(() => {
    void api.credits().then((c) => setCredits(c.balance)).catch(() => setCredits(null));
  }, []);

  return (
    <div className="app-shell">
      <aside className="app-rail">
        <Link className="brand" to="/app">Kernel <span>AI</span></Link>
        <nav>
          {items.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => (isActive ? "rail-link active" : "rail-link")}>
              <item.icon size={16} />
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="rail-foot">
          <div className="credit-chip">
            <Boxes size={14} />
            <span>{credits == null ? "—" : credits.toLocaleString()} credits</span>
          </div>
          <button className="ghost" type="button" onClick={toggle}>{theme === "dark" ? "Light" : "Dark"}</button>
          <button className="ghost" type="button" onClick={() => void logout()}>Log out</button>
          <div className="muted" style={{ fontSize: "0.75rem" }}>{user?.email}</div>
        </div>
      </aside>
      <main className="app-main">
        <Outlet />
      </main>
    </div>
  );
}
