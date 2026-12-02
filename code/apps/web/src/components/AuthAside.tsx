import { useLocation } from "react-router-dom";
import { usePageTitle } from "../lib/pageTitle";

export default function AuthAside() {
  usePageTitle(useLocation().pathname);
  return (
    <aside className="auth-aside">
      <h2>Agents that keep working after you leave</h2>
      <p>Hand an agent a task, close your laptop, and come back to a change that passed your tests.</p>
      <ul>
        <li>Changes proven with your test suite</li>
        <li>Models from Anthropic, OpenAI, Google and xAI</li>
        <li>Skills, extensions and MCP servers</li>
      </ul>
    </aside>
  );
}
