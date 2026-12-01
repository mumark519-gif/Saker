import { Link } from "react-router-dom";
import { BRAND } from "../../brand";

export function WorkProduct() {
  return (
    <div className="page marketing-page sk-page">
      <h1>{BRAND.workName}</h1>
      <p className="lead muted">Give {BRAND.ai} an outcome. It plans the steps, does them, and hands back the result with a proof receipt.</p>
      <div className="sk-steps">
        <div><h3>Describe it</h3><p>“Find hotels in Lahore for two nights under $120 and shortlist three.” No prompt tricks needed.</p></div>
        <div><h3>Choose how</h3><p><strong>Work</strong> lets {BRAND.ai} run on its own. <strong>Cowork</strong> shows each step for you to approve or steer. Switch any time, even mid-task.</p></div>
        <div><h3>Get proof</h3><p>Every finished task has a receipt: each step, the evidence behind it, and the final check.</p></div>
      </div>
      <h2>Built for real work</h2>
      <div className="feature-strip">
        <div><h3>Steer mid-task</h3><p>Add a note like “only official sources” and it applies to every remaining step.</p></div>
        <div><h3>Routines</h3><p>Run the same task every Monday or every month, with proof for each run.</p></div>
        <div><h3>Your files</h3><p>Give {BRAND.ai} notes and documents to work from inside a project.</p></div>
        <div><h3>Approvals by default</h3><p>Steps that act on websites or your accounts always wait for you.</p></div>
        <div><h3>Honest record</h3><p>Your proven success rate counts only tasks that passed verification.</p></div>
        <div><h3>Jump to Code</h3><p>Software tasks go to {BRAND.name} with one click from the top switcher.</p></div>
      </div>
      <div className="cta-row">
        <a href={BRAND.workUrl}><button className="primary" type="button">Open {BRAND.workName}</button></a>
        <Link to="/pricing?product=work"><button type="button">See Work pricing</button></Link>
      </div>
    </div>
  );
}

export function CodeProduct() {
  return (
    <div className="page marketing-page sk-page">
      <h1>{BRAND.name}</h1>
      <p className="lead muted">A coding agent and IDE that runs your tests itself before it says “done.” If the check fails, it fixes the code, not the test.</p>
      <div className="sk-steps">
        <div><h3>Web: Agents</h3><p>Queue long-running tasks from the browser. They keep going after you close the tab.</p></div>
        <div><h3>Desktop: IDE</h3><p>Open a folder or repo, edit in Monaco, use the terminal, and work beside the agent.</p></div>
        <div><h3>Proof of done</h3><p>An independent final test run decides whether a change counts as proven.</p></div>
      </div>
      <h2>What's inside</h2>
      <div className="feature-strip">
        <div><h3>Plan, Ask, Agent, Debug</h3><p>Pick how much the agent does, from answering questions to shipping a change.</p></div>
        <div><h3>Multi-model</h3><p>OpenAI, Anthropic, Gemini and xAI models through one gateway, when your server has the keys.</p></div>
        <div><h3>GitHub</h3><p>Connect, import and push with encrypted tokens.</p></div>
        <div><h3>Skills and MCP</h3><p>Project skills as SKILL.md files and server-side MCP connectors.</p></div>
        <div><h3>Sandboxed runs</h3><p>Commands run in an isolated sandbox that fails closed.</p></div>
        <div><h3>Checkpoints</h3><p>Pause, resume and roll back agent work safely.</p></div>
      </div>
      <div className="cta-row">
        <Link to="/signup"><button className="primary" type="button">Start coding free</button></Link>
        <Link to="/download"><button type="button">Download the desktop IDE</button></Link>
        <Link to="/pricing"><button type="button">See Code pricing</button></Link>
      </div>
    </div>
  );
}
