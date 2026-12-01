import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./lib/auth";
import { useTheme } from "./lib/theme";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import Projects from "./pages/Projects";
import AgentWorkspace from "./pages/AgentWorkspace";
import IdeDesktopGate from "./pages/IdeDesktopGate";
import IdeWorkspace from "./pages/IdeWorkspace";
import Settings from "./pages/Settings";
import Billing from "./pages/Billing";
import Docs from "./pages/Docs";
import MarketingLayout from "./layouts/MarketingLayout";
import AppShell from "./layouts/AppShell";
import AppDashboard from "./pages/app/AppDashboard";
import AppChat from "./pages/app/AppChat";
import AppModels from "./pages/app/AppModels";
import AppUsage from "./pages/app/AppUsage";
import CustomizePage from "./pages/app/CustomizePage";
import AutomationsPage from "./pages/app/AutomationsPage";
import ArtifactsPage from "./pages/app/ArtifactsPage";
import PricingPage from "./pages/marketing/PricingPage";
import DownloadPage from "./pages/marketing/DownloadPage";
import { StaticPage } from "./pages/marketing/StaticPage";
import StatusPage from "./pages/StatusPage";
import VerifyEmail from "./pages/VerifyEmail";
import ResetPassword from "./pages/ResetPassword";

function Private({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <div className="page muted">Loading…</div>;
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function LegacyNav() {
  const { user, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const loc = useLocation();
  const hide = loc.pathname.startsWith("/ide/") || loc.pathname.startsWith("/agent") || loc.pathname.startsWith("/app");
  if (hide) return null;
  return (
    <header className="topnav">
      <Link className="brand" to="/">Falcon <span>Build</span></Link>
      <nav className="navlinks">
        {user ? (
          <>
            <Link to="/app">Open app</Link>
            <Link to="/app/projects">Projects</Link>
          </>
        ) : (
          <>
            <Link to="/product">Product</Link>
            <Link to="/pricing">Pricing</Link>
            <Link to="/login">Log in</Link>
          </>
        )}
      </nav>
      <button className="ghost" onClick={toggle} type="button">{theme === "dark" ? "Light" : "Dark"}</button>
      {user ? (
        <button className="ghost" onClick={() => void logout()} type="button">Log out</button>
      ) : (
        <Link to="/signup"><button className="primary" type="button">Get started</button></Link>
      )}
    </header>
  );
}

export default function App() {
  return (
    <div className="shell">
      <Routes>
        <Route element={<MarketingLayout />}>
          <Route path="/" element={<Landing />} />
          <Route path="/product" element={<StaticPage title="Product" lead="Falcon Build combines autonomous cloud agents with a professional IDE on one shared engine."><p>Use Falcon Build Agent for long-running, browser-independent coding tasks. Use Falcon Build IDE for editor-first workflows with the same tools, models, and project context.</p></StaticPage>} />
          <Route path="/features" element={<StaticPage title="Features" lead="AI coding, autonomous agents, IDE, multi-model routing, skills, marketplace, GitHub, desktop."><p>Falcon Build covers the same product lanes developers know from Cursor, Claude Code, and Codex: agent loops, IDE assistance, cloud tasks, skills/plugins, usage metering, and solo vs business plans — implemented as original Falcon Build surfaces, not copied UI.</p></StaticPage>} />
          <Route path="/features/ai-coding" element={<StaticPage title="AI coding" lead="Chat, inline edit, multi-file tools, and verified tool results." />} />
          <Route path="/features/autonomous-agents" element={<StaticPage title="Autonomous agents" lead="Cloud workers with leases, pause/resume, approvals, and checkpoints that continue if the browser closes." />} />
          <Route path="/features/ide" element={<StaticPage title="Falcon Build IDE" lead="Monaco, nested file tree, diffs, Ask/Plan/Agent/Debug, command palette, sidebar agent." />} />
          <Route path="/features/models" element={<StaticPage title="Models" lead="OpenAI, Anthropic, Gemini, xAI through a provider gateway — only when credentials are configured." />} />
          <Route path="/features/marketplace" element={<StaticPage title="Marketplace, skills & MCP" lead="Browse first-party plugins and skill packs. Author project skills as SKILL.md. MCP connectors stay server-side."><p>Open <Link to="/app/settings/marketplace">Settings → Marketplace</Link> after sign-in.</p></StaticPage>} />
          <Route path="/features/github" element={<StaticPage title="GitHub" lead="OAuth connect and import when a GitHub OAuth app is configured." />} />
          <Route path="/pricing" element={<PricingPage />} />
          <Route path="/download" element={<DownloadPage />} />
          <Route path="/download/windows" element={<DownloadPage />} />
          <Route path="/download/macos" element={<DownloadPage />} />
          <Route path="/download/linux" element={<DownloadPage />} />
          <Route path="/enterprise" element={<StaticPage title="Enterprise" lead="Team workspaces, admin controls, SSO readiness, and custom limits. Contact sales — no fake compliance badges." />} />
          <Route path="/security" element={<StaticPage title="Security" lead="Sessions, CSRF, sandbox fail-closed, encrypted GitHub tokens, credit ledger integrity." />} />
          <Route path="/privacy" element={<StaticPage title="Privacy" lead="We minimize data collection. Provider keys never ship to browsers or desktop bundles." />} />
          <Route path="/terms" element={<StaticPage title="Terms" lead="Proprietary software. Usage subject to plan entitlements and acceptable use." />} />
          <Route path="/documentation" element={<Docs />} />
          <Route path="/changelog" element={<StaticPage title="Changelog" lead="See git history and docs/IMPLEMENTATION_TRACKER.md for verified milestones." />} />
          <Route path="/status" element={<StatusPage />} />
          <Route path="/contact" element={<StaticPage title="Contact" lead="Sales and support contact channels will be published when configured." />} />
        </Route>

        <Route path="/login" element={<><LegacyNav /><Login /></>} />
        <Route path="/signup" element={<><LegacyNav /><Signup /></>} />
        <Route path="/verify-email" element={<><LegacyNav /><VerifyEmail /></>} />
        <Route path="/reset-password" element={<><LegacyNav /><ResetPassword /></>} />
        <Route path="/docs" element={<Navigate to="/documentation" replace />} />

        <Route path="/app" element={<Private><AppShell /></Private>}>
          <Route index element={<AppChat />} />
          <Route path="chat" element={<AppChat />} />
          <Route path="home" element={<AppDashboard />} />
          <Route path="automations" element={<AutomationsPage />} />
          <Route path="customize" element={<CustomizePage />} />
          <Route path="customize/:section" element={<CustomizePage />} />
          <Route path="agents" element={<AgentWorkspace />} />
          <Route path="agents/:projectId" element={<AgentWorkspace />} />
          <Route path="artifacts" element={<Navigate to="/app/agents" replace />} />
          <Route path="history" element={<Navigate to="/app/agents" replace />} />
          <Route path="projects" element={<Projects />} />
          <Route path="models" element={<AppModels />} />
          <Route path="usage" element={<AppUsage />} />
          <Route path="billing" element={<Billing />} />
          <Route path="settings" element={<Settings />} />
          <Route path="settings/:section" element={<Settings />} />
        </Route>
        <Route path="/app/ide/:projectId" element={<Private><IdeDesktopGate /></Private>} />

        {/* Legacy routes */}
        <Route path="/dashboard" element={<Private><Navigate to="/app" replace /></Private>} />
        <Route path="/projects" element={<Private><Navigate to="/app/projects" replace /></Private>} />
        <Route path="/agent" element={<Private><Navigate to="/app/agents" replace /></Private>} />
        <Route path="/agent/:projectId" element={<Private><Navigate to="/app/agents" replace /></Private>} />
        <Route path="/ide/:projectId" element={<Private><IdeDesktopGate /></Private>} />
        <Route path="/settings" element={<Private><Navigate to="/app/settings" replace /></Private>} />
        <Route path="/billing" element={<Private><Navigate to="/app/billing" replace /></Private>} />
        <Route path="/legacy-dashboard" element={<Private><Navigate to="/app" replace /></Private>} />
      </Routes>
    </div>
  );
}
