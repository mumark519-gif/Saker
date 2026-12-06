import { useLocation } from "react-router-dom";
import { usePageTitle } from "../lib/pageTitle";

export default function AuthAside() {
  usePageTitle(useLocation().pathname);
  return (
    <aside className="auth-aside">
      <h2>Agents that keep working after you leave</h2>
      <p>Hand an agent a task, close your laptop, and come back to a change ready for you to review.</p>
      <ul>
        <li>Every change shown as a diff you review</li>
        <li>Models from Anthropic, OpenAI, Google and xAI</li>
        <li>Skills, extensions and MCP servers</li>
      </ul>
    </aside>
  );
}
