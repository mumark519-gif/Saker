import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { usePageTitle } from "../lib/pageTitle";
import { ChevronDown, Code2, Menu, Moon, Sun, Workflow, X } from "lucide-react";
import { BRAND } from "../brand";
import { useAuth } from "../lib/auth";
import { useTheme } from "../lib/theme";

export default function MarketingLayout() {
  const { user } = useAuth();
  const { theme, setPref } = useTheme();
  const [menu, setMenu] = useState(false);
  const [products, setProducts] = useState(false);
  const productsRef = useRef<HTMLDivElement>(null);
  const location = useLocation();
  usePageTitle(location.pathname);

  useEffect(() => { setMenu(false); setProducts(false); window.scrollTo(0, 0); }, [location.pathname]);
  useEffect(() => {
    if (!products) return;
    const close = (e: MouseEvent) => { if (!productsRef.current?.contains(e.target as Node)) setProducts(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setProducts(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [products]);

  return (
    <div className="mk">
      <header className="mk-nav">
        <div className="mk-nav-inner">
          <Link className="mk-logo" to="/" aria-label={`${BRAND.ai} home`}>
            <SakerMark size={24} /><span>{BRAND.ai}</span>
          </Link>
          <nav className={`mk-links ${menu ? "is-open" : ""}`} aria-label="Main">
            <div className="mk-products" ref={productsRef}>
              <button type="button" className="mk-link" aria-expanded={products} aria-haspopup="true" onClick={() => setProducts((v) => !v)}>
                Products <ChevronDown size={14} aria-hidden />
              </button>
              {products && (
                <div className="mk-products-pop">
                  <Link to="/work" className="mk-product">
                    <span className="mk-product-icon"><Workflow size={18} /></span>
                    <span><strong>{BRAND.workName}</strong><span>Research, reports, email and calendar work, finished and proven.</span></span>
                  </Link>
                  <Link to="/code" className="mk-product">
                    <span className="mk-product-icon"><Code2 size={18} /></span>
                    <span><strong>{BRAND.name}</strong><span>Agents and an IDE that run your tests before calling a change done.</span></span>
                  </Link>
                </div>
              )}
            </div>
            <NavLink className="mk-link mk-only-mobile" to="/work">{BRAND.workName}</NavLink>
            <NavLink className="mk-link mk-only-mobile" to="/code">{BRAND.name}</NavLink>
            <NavLink className="mk-link" to="/pricing">Pricing</NavLink>
            <NavLink className="mk-link" to="/enterprise">Enterprise</NavLink>
            <NavLink className="mk-link" to="/security">Security</NavLink>
            <NavLink className="mk-link" to="/documentation">Docs</NavLink>
          </nav>
          <div className="mk-actions">
            <button type="button" className="mk-icon-btn" onClick={() => setPref(theme === "dark" ? "light" : "dark")}
                    aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
              {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
            </button>
            {user ? (
              <Link to="/app" className="mk-btn mk-btn-primary">Open {BRAND.name}</Link>
            ) : (
              <>
                <Link to="/login" className="mk-link mk-login">Log in</Link>
                <Link to="/signup" className="mk-btn mk-btn-primary">Sign up</Link>
              </>
            )}
            <button type="button" className="mk-icon-btn mk-menu-btn" aria-label={menu ? "Close menu" : "Open menu"} aria-expanded={menu} onClick={() => setMenu((v) => !v)}>
              {menu ? <X size={18} /> : <Menu size={18} />}
            </button>
          </div>
        </div>
      </header>
      <main><Outlet /></main>
      <footer className="mk-footer">
        <div className="mk-footer-inner">
          <div className="mk-footer-brand">
            <Link className="mk-logo" to="/"><SakerMark size={22} /><span>{BRAND.ai}</span></Link>
            <p>AI that gets work done and proves it.</p>
            <p className="mk-footer-small">© {new Date().getFullYear()} {BRAND.legalName}</p>
          </div>
          <FooterCol title="Products" links={[["/work", BRAND.workName], ["/code", BRAND.name], ["/pricing", "Pricing"], ["/download", "Download"], ["/enterprise", "Enterprise"]]} />
          <FooterCol title="Resources" links={[["/documentation", "Docs"], ["/status", "Status"], ["/changelog", "Changelog"], ["/contact", "Contact"]]} />
          <FooterCol title="Trust" links={[["/security", "Security"], ["/privacy", "Privacy"], ["/terms", "Terms"], ["/refunds", "Refunds"], ["/acceptable-use", "Acceptable use"], ["/subprocessors", "Subprocessors"]]} />
        </div>
      </footer>
    </div>
  );
}

function FooterCol({ title, links }: { title: string; links: [string, string][] }) {
  return (
    <nav className="mk-footer-col" aria-label={title}>
      <h2>{title}</h2>
      {links.map(([to, label]) => <Link key={to} to={to}>{label}</Link>)}
    </nav>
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
