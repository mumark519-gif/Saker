import { Link, NavLink, Outlet } from "react-router-dom";
import { BRAND } from "../brand";
import { useAuth } from "../lib/auth";
import { useTheme } from "../lib/theme";

export default function MarketingLayout() {
  const { user } = useAuth();
  const { theme, toggle } = useTheme();
  return (
    <div className="shell marketing-shell">
      <header className="topnav">
        <Link className="brand saker-brand" to="/" aria-label={`${BRAND.ai} home`}>
          <SakerMark />{BRAND.ai}
        </Link>
        <nav className="navlinks">
          <NavLink to="/work">Work</NavLink>
          <NavLink to="/code">Code</NavLink>
          <NavLink to="/pricing">Pricing</NavLink>
          <NavLink to="/enterprise">Enterprise</NavLink>
          <NavLink to="/documentation">Docs</NavLink>
          {user ? <Link to="/app">Open Code</Link> : <Link to="/login">Log in</Link>}
        </nav>
        <button className="ghost" onClick={toggle} type="button" aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
          {theme === "dark" ? "Light" : "Dark"}
        </button>
        <a href={BRAND.workUrl}><button type="button" className="ghost nav-try-work">Try Work</button></a>
        {user ? (
          <Link to="/app"><button className="primary" type="button">Open Code</button></Link>
        ) : (
          <Link to="/signup"><button className="primary" type="button">Get started</button></Link>
        )}
      </header>
      <Outlet />
      <footer className="site-footer">
        <div>
          <strong className="saker-brand"><SakerMark />{BRAND.ai}</strong>
          <p className="muted">Work, Cowork and Code, with proof on every task. Made by {BRAND.company}.</p>
        </div>
        <div className="footer-cols">
          <Link to="/work">{BRAND.workName}</Link>
          <Link to="/code">{BRAND.name}</Link>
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

// The Saker mark: a stooping falcon in three strokes, with the cere in the accent color.
export function SakerMark({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden className="saker-mark">
      <path d="M2 7c4 0 7 1.5 10 5 3-3.5 6-5 10-5-3 2.5-5 5.5-6.5 9.5L12 22l-3.5-5.5C7 12.5 5 9.5 2 7z" fill="currentColor" />
      <circle cx="12" cy="11.2" r="1.4" fill="#f0b323" />
    </svg>
  );
}
