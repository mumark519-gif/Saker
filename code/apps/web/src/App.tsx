import SharedChat from "./pages/SharedChat";
import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { lazy, Suspense } from "react";
import { useAuth } from "./lib/auth";
import { useTheme } from "./lib/theme";
import Landing from "./pages/Landing";
import { ChangelogPage, CodeProduct, EnterprisePage, WorkProduct } from "./pages/marketing/ProductPages";
import Projects from "./pages/Projects";
import IdeStart from "./pages/IdeStart";
import NotFoundPage from "./pages/marketing/NotFoundPage";
import Settings from "./pages/Settings";
import Docs from "./pages/Docs";
import MarketingLayout from "./layouts/MarketingLayout";
import AppShell from "./layouts/AppShell";
import AppChat from "./pages/app/AppChat";
import AppModels from "./pages/app/AppModels";
import CustomizePage from "./pages/app/CustomizePage";
import AutomationsPage from "./pages/app/AutomationsPage";
import ReviewsPage from "./pages/app/ReviewsPage";
import PricingPage from "./pages/marketing/PricingPage";
import CheckoutPage from "./pages/marketing/CheckoutPage";
import DownloadPage from "./pages/marketing/DownloadPage";
import { AcceptableUsePage, ContactPage, PrivacyPage, RefundPage, SecurityPage, SubprocessorsPage, TermsPage } from "./pages/marketing/LegalPages";
import StatusPage from "./pages/StatusPage";
import VerifyEmail from "./pages/VerifyEmail";
import { AuthContinue, AuthSignOut, SakerSignIn } from "./pages/AuthHandoff";
import { sharedSignIn } from "./lib/sharedSignIn";
import ResetPassword from "./pages/ResetPassword";
import { BRAND } from "./brand";
import { isDesktopShell } from "./lib/desktop";

// The editor pages bundle Monaco, so they load on demand.
const AgentWorkspace = lazy(() => import("./pages/AgentWorkspace"));
const IdeDesktopGate = lazy(() => import("./pages/IdeDesktopGate"));
const PageLoading = () => <div className="page-loading" aria-live="polite">Loading…</div>;

function Private({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <div className="page muted">Loading…</div>;
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} replace />;
  return <>{children}</>;
}


export default function App() {
  return (
    <div className="shell">
      <Routes>
        {/* Checkout stands on its own: no site menu or footer to pull people away while paying. */}
        <Route path="/checkout" element={<CheckoutPage />} />
        <Route element={<MarketingLayout />}>
          {/* The desktop app opens straight into Code, never the marketing site. */}
          <Route path="/" element={isDesktopShell() ? <Navigate to="/app" replace /> : <Landing />} />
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
          <Route path="/download" element={BRAND.desktopApp ? <DownloadPage /> : <Navigate to="/code" replace />} />
          <Route path="/download/windows" element={BRAND.desktopApp ? <DownloadPage /> : <Navigate to="/code" replace />} />
          <Route path="/download/macos" element={BRAND.desktopApp ? <DownloadPage /> : <Navigate to="/code" replace />} />
          <Route path="/download/linux" element={BRAND.desktopApp ? <DownloadPage /> : <Navigate to="/code" replace />} />
          <Route path="/enterprise" element={<EnterprisePage />} />
          <Route path="/security" element={<SecurityPage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="/terms" element={<TermsPage />} />
          <Route path="/refunds" element={<RefundPage />} />
          <Route path="/acceptable-use" element={<AcceptableUsePage />} />
          <Route path="/subprocessors" element={<SubprocessorsPage />} />
          <Route path="/documentation" element={<Docs />} />
          <Route path="/changelog" element={<ChangelogPage />} />
          <Route path="/status" element={<StatusPage />} />
          <Route path="/contact" element={<ContactPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>

        <Route path="/login" element={<SakerSignIn mode="login" />} />
        <Route path="/signup" element={<SakerSignIn mode="register" />} />
        <Route path="/verify-email" element={sharedSignIn ? <SakerSignIn mode="login" /> : <VerifyEmail />} />
        <Route path="/reset-password" element={sharedSignIn ? <SakerSignIn mode="login" /> : <ResetPassword />} />
        <Route path="/auth/continue" element={<AuthContinue />} />
        <Route path="/share/:token" element={<SharedChat />} />
        <Route path="/auth/signout" element={<AuthSignOut />} />
        <Route path="/docs" element={<Navigate to="/documentation" replace />} />

        <Route path="/app" element={<Private><AppShell /></Private>}>
          <Route index element={<AppChat />} />
          <Route path="chat" element={<AppChat />} />
          <Route path="home" element={<Navigate to="/app" replace />} />
          <Route path="automations" element={<AutomationsPage />} />
          <Route path="reviews" element={<ReviewsPage />} />
          <Route path="customize" element={<CustomizePage />} />
          <Route path="customize/:section" element={<CustomizePage />} />
          <Route path="agents" element={<Suspense fallback={<PageLoading />}><AgentWorkspace /></Suspense>} />
          <Route path="agents/:projectId" element={<Suspense fallback={<PageLoading />}><AgentWorkspace /></Suspense>} />
          <Route path="artifacts" element={<Navigate to="/app/agents" replace />} />
          <Route path="history" element={<Navigate to="/app/agents" replace />} />
          <Route path="projects" element={<Projects />} />
          <Route path="models" element={<AppModels />} />
          <Route path="usage" element={<Navigate to="/app/settings/usage" replace />} />
          <Route path="billing" element={<Navigate to="/app/settings/plans" replace />} />
          <Route path="settings" element={<Settings />} />
          <Route path="settings/:section" element={<Settings />} />
          <Route path="*" element={<Navigate to="/app" replace />} />
        </Route>
        <Route path="/app/ide" element={<Private><IdeStart /></Private>} />
        <Route path="/app/ide/:projectId" element={<Private><Suspense fallback={<PageLoading />}><IdeDesktopGate /></Suspense></Private>} />

        {/* Legacy routes */}
        <Route path="/dashboard" element={<Private><Navigate to="/app" replace /></Private>} />
        <Route path="/projects" element={<Private><Navigate to="/app/projects" replace /></Private>} />
        <Route path="/agent" element={<Private><Navigate to="/app/agents" replace /></Private>} />
        <Route path="/agent/:projectId" element={<Private><Navigate to="/app/agents" replace /></Private>} />
        <Route path="/ide/:projectId" element={<Private><Suspense fallback={<PageLoading />}><IdeDesktopGate /></Suspense></Private>} />
        <Route path="/settings" element={<Private><Navigate to="/app/settings" replace /></Private>} />
        <Route path="/billing" element={<Private><Navigate to="/app/billing" replace /></Private>} />
      </Routes>
    </div>
  );
}
