import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { lazy, Suspense } from "react";
import { useAuth } from "./lib/auth";
import { useTheme } from "./lib/theme";
import Landing from "./pages/Landing";
import { ChangelogPage, CodeProduct, EnterprisePage, WorkProduct } from "./pages/marketing/ProductPages";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import Projects from "./pages/Projects";
import NotFoundPage from "./pages/marketing/NotFoundPage";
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
import { AcceptableUsePage, ContactPage, PrivacyPage, SecurityPage, SubprocessorsPage, TermsPage } from "./pages/marketing/LegalPages";
import StatusPage from "./pages/StatusPage";
import VerifyEmail from "./pages/VerifyEmail";
import ResetPassword from "./pages/ResetPassword";

// The editor pages bundle Monaco, so they load on demand.
const AgentWorkspace = lazy(() => import("./pages/AgentWorkspace"));
const IdeDesktopGate = lazy(() => import("./pages/IdeDesktopGate"));
const PageLoading = () => <div className="page-loading" aria-live="polite">Loading…</div>;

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
      <Link className="brand" to="/">Saker <span>Code</span></Link>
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
          <Route path="/product" element={<Navigate to="/code" replace />} />
          <Route path="/work" element={<WorkProduct />} />
          <Route path="/code" element={<CodeProduct />} />
          <Route path="/features" element={<Navigate to="/code" replace />} />
          <Route path="/features/ai-coding" element={<Navigate to="/code" replace />} />
          <Route path="/features/autonomous-agents" element={<Navigate to="/code" replace />} />
          <Route path="/features/ide" element={<Navigate to="/code" replace />} />
          <Route path="/features/models" element={<Navigate to="/code" replace />} />
          <Route path="/features/marketplace" element={<Navigate to="/code" replace />} />
          <Route path="/features/github" element={<Navigate to="/code" replace />} />
          <Route path="/pricing" element={<PricingPage />} />
          <Route path="/download" element={<DownloadPage />} />
          <Route path="/download/windows" element={<DownloadPage />} />
          <Route path="/download/macos" element={<DownloadPage />} />
          <Route path="/download/linux" element={<DownloadPage />} />
          <Route path="/enterprise" element={<EnterprisePage />} />
          <Route path="/security" element={<SecurityPage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="/terms" element={<TermsPage />} />
          <Route path="/acceptable-use" element={<AcceptableUsePage />} />
          <Route path="/subprocessors" element={<SubprocessorsPage />} />
          <Route path="/documentation" element={<Docs />} />
          <Route path="/changelog" element={<ChangelogPage />} />
          <Route path="/status" element={<StatusPage />} />
          <Route path="/contact" element={<ContactPage />} />
          <Route path="*" element={<NotFoundPage />} />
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
          <Route path="agents" element={<Suspense fallback={<PageLoading />}><AgentWorkspace /></Suspense>} />
          <Route path="agents/:projectId" element={<Suspense fallback={<PageLoading />}><AgentWorkspace /></Suspense>} />
          <Route path="artifacts" element={<Navigate to="/app/agents" replace />} />
          <Route path="history" element={<Navigate to="/app/agents" replace />} />
          <Route path="projects" element={<Projects />} />
          <Route path="models" element={<AppModels />} />
          <Route path="usage" element={<AppUsage />} />
          <Route path="billing" element={<Billing />} />
          <Route path="settings" element={<Settings />} />
          <Route path="settings/:section" element={<Settings />} />
          <Route path="ide" element={<Navigate to="/app/projects" replace />} />
          <Route path="*" element={<Navigate to="/app" replace />} />
        </Route>
        <Route path="/app/ide/:projectId" element={<Private><Suspense fallback={<PageLoading />}><IdeDesktopGate /></Suspense></Private>} />

        {/* Legacy routes */}
        <Route path="/dashboard" element={<Private><Navigate to="/app" replace /></Private>} />
        <Route path="/projects" element={<Private><Navigate to="/app/projects" replace /></Private>} />
        <Route path="/agent" element={<Private><Navigate to="/app/agents" replace /></Private>} />
        <Route path="/agent/:projectId" element={<Private><Navigate to="/app/agents" replace /></Private>} />
        <Route path="/ide/:projectId" element={<Private><Suspense fallback={<PageLoading />}><IdeDesktopGate /></Suspense></Private>} />
        <Route path="/settings" element={<Private><Navigate to="/app/settings" replace /></Private>} />
        <Route path="/billing" element={<Private><Navigate to="/app/billing" replace /></Private>} />
        <Route path="/legacy-dashboard" element={<Private><Navigate to="/app" replace /></Private>} />
      </Routes>
    </div>
  );
}
