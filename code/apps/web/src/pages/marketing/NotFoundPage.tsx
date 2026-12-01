import { Link } from "react-router-dom";

export default function NotFoundPage() {
  return (
    <div className="mk-page mk-notfound">
      <p className="mk-notfound-code">404</p>
      <h1>We can't find that page.</h1>
      <p className="mk-lead">The link may be old, or the page may have moved.</p>
      <div className="mk-notfound-actions">
        <Link className="mk-btn mk-btn-primary" to="/">Go to the home page</Link>
        <Link className="mk-btn mk-btn-secondary" to="/documentation">Read the docs</Link>
      </div>
    </div>
  );
}
