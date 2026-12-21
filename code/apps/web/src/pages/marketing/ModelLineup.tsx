import { Link } from "react-router-dom";
import BrandIcon from "../../components/BrandIcon";

// The models in Saker and Saker Code, the same list as the picker in both apps
// (code/apps/api/app/ai/registry.py and work/app/services/work_models.py). "max" marks the Max-and-above models.
type Row = { name: string; line: string; max?: boolean };
const LINEUP: { brand: string; maker: string; models: Row[] }[] = [
  { brand: "anthropic", maker: "Claude by Anthropic", models: [
    { name: "Claude Fable 5.2", line: "Most capable, for the hardest work", max: true },
    { name: "Claude Opus 5.6", line: "For complex work" },
    { name: "Claude Sonnet 5.6", line: "Most efficient for everyday tasks" },
    { name: "Claude Haiku 5.5", line: "Fastest, for quick tasks" },
  ] },
  { brand: "openai", maker: "GPT by OpenAI", models: [
    { name: "GPT-6.3 Astra", line: "OpenAI's most capable, for complex work", max: true },
    { name: "GPT-6.2 Sol", line: "Most efficient for everyday tasks" },
  ] },
  { brand: "gemini", maker: "Gemini by Google", models: [
    { name: "Gemini 4 Carbon", line: "Google's model for complex work" },
    { name: "Gemini 4 Neon", line: "Google's model for deeper analysis" },
    { name: "Gemini 4 Hydrogen", line: "Google's fastest, for quick tasks" },
  ] },
  { brand: "xai", maker: "Grok by xAI", models: [
    { name: "Grok 4.7", line: "xAI's model for code and agents" },
  ] },
];

/** The best models from Anthropic, OpenAI, Google and xAI, in Saker and Saker Code alike. */
export function ModelLineup() {
  return (
    <section className="hx-section" id="models">
      <header className="hx-head">
        <h2 className="lp-h2">The best models, in one place</h2>
        <p className="hx-sub">Pick a model for each task, or leave it on Auto and Saker picks the most efficient one. The same models in Saker and Saker Code.</p>
      </header>
      <div className="hx-caps hx-models">
        {LINEUP.map((g) => (
          <div key={g.brand} className="hx-cap">
            <h3><BrandIcon brand={g.brand} size={20} />{g.maker}</h3>
            <ul>
              {g.models.map((m) => (
                <li key={m.name}>
                  <strong>{m.name}</strong>{m.max && <span className="hx-model-tag">Max</span>}
                  <span>{m.line}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <p className="hx-plans-foot">Claude Fable 5.2 and GPT-6.3 Astra are on Max and above. In Saker Code, your own API key for that provider works on any plan. <Link to="/pricing">Compare plans</Link></p>
    </section>
  );
}
