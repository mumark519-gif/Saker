export default function Docs() {
  return (
    <div className="page">
      <h1>Documentation & support</h1>
      <p className="muted">Kernel AI is an AI coding platform with two surfaces sharing one agent engine.</p>
      <ul>
        <li><strong>Kernel Agent</strong> — autonomous task workspace</li>
        <li><strong>Kernel IDE</strong> — professional editor + agent sidebar</li>
        <li><strong>Shared engine</strong> — tools, sandbox, models, usage, permissions</li>
      </ul>
      <p>Local docs live in the repository under <code>docs/</code>:</p>
      <ul>
        <li>ARCHITECTURE.md</li>
        <li>SECURITY.md</li>
        <li>DEPLOYMENT.md</li>
        <li>ACCEPTANCE_CRITERIA.md</li>
      </ul>
      <p className="muted">Support: open an issue in your Kernel AI repository once published, or contact your workspace admin.</p>
    </div>
  );
}
