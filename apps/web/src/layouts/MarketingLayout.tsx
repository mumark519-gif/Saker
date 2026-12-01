import { Link, Outlet } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { useTheme } from "../lib/theme";

export default function MarketingLayout() {
  const { user } = useAuth();
  const { theme, toggle } = useTheme();
  return (
    <div className="shell marketing-shell">
      <header className="topnav">
        <Link className="brand" to="/">Falcon <span>Build</span></Link>
        <nav className="navlinks">
          <Link to="/product">Product</Link>
          <Link to="/pricing">Pricing</Link>
          <Link to="/download">Download</Link>
          <Link to="/documentation">Docs</Link>
          <Link to="/enterprise">Enterprise</Link>
          {user ? <Link to="/app">Open app</Link> : <Link to="/login">Log in</Link>}
        </nav>
        <button className="ghost" onClick={toggle} type="button">{theme === "dark" ? "Light" : "Dark"}</button>
        {user ? (
          <Link to="/app"><button className="primary" type="button">Open app</button></Link>
        ) : (
          <Link to="/signup"><button className="primary" type="button">Get started</button></Link>
        )}
      </header>
      <Outlet />
      <footer className="site-footer">
        <div>
          <strong>Falcon Build</strong>
          <p className="muted">AI coding platform — Agent + IDE + Desktop.</p>
        </div>
        <div className="footer-cols">
          <Link to="/product">Product</Link>
          <Link to="/features">Features</Link>
          <Link to="/pricing">Pricing</Link>
          <Link to="/download">Download</Link>
          <Link to="/security">Security</Link>
          <Link to="/privacy">Privacy</Link>
          <Link to="/terms">Terms</Link>
          <Link to="/contact">Contact</Link>
          <Link to="/status">Status</Link>
          <Link to="/changelog">Changelog</Link>
        </div>
      </footer>
    </div>
  );
}
