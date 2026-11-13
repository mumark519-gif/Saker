import { Link } from "react-router-dom";

export function StaticPage({
  title,
  lead,
  children,
}: {
  title: string;
  lead?: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="page marketing-page">
      <h1>{title}</h1>
      {lead && <p className="lead muted">{lead}</p>}
      <div className="prose">{children}</div>
      <div className="cta-row" style={{ marginTop: "2rem" }}>
        <Link to="/signup"><button className="primary" type="button">Get started</button></Link>
        <Link to="/pricing"><button type="button">View pricing</button></Link>
      </div>
    </div>
  );
}
