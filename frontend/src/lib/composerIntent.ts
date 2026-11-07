export type ComposerPlan = {
  web: boolean;
  research: boolean;
  analysis: boolean;
  cowork: boolean;
  actions: Array<"Research" | "Analyze" | "Create">;
  note: string;
};

const QUESTION = /^(what|why|who|where|when|how|is|are|can|could|should|would|do|does|did)\b/i;

/** Choose web search, deep research, analysis, or Work from the message itself. */
export function inferComposerPlan(text: string): ComposerPlan {
  const value = text.trim();
  const empty: ComposerPlan = { web: false, research: false, analysis: false, cowork: false, actions: [], note: "" };
  if (!value) return empty;
  const question = QUESTION.test(value);
  const current = /\b(latest|current|today|tonight|tomorrow|news|price|availability|deadline)\b/i.test(value);
  const errand = /\b(hotel|flight|scholarship|reservation|appointment)\b/i.test(value);
  const research = /\b(research|investigate|literature|deep dive|multi-source)\b/i.test(value);
  const analysis = /\b(analy[sz]e|calculate|dataset|spreadsheet|statistics|valuation)\b/i.test(value);
  const action = /\b(book|reserve|apply for|submit|schedule|enroll|sign up)\b/i.test(value);
  const web = question ? current : current || errand || research;
  const cowork = !question && (action || errand);
  const actions: ComposerPlan["actions"] = [];
  if (research) actions.push("Research");
  if (analysis) actions.push("Analyze");
  const skill = question && !research && !analysis && !current ? ""
    : research ? "Deep Research"
    : analysis ? "Data Analysis"
    : /\bscholarship|application\b/i.test(value) ? "Application Writer"
    : /\b(code|bug|repository|github)\b/i.test(value) ? "Coding Agent"
    : /\b(stock|valuation|earnings|portfolio)\b/i.test(value) ? "Finance Analyst"
    : /\bnews\b/i.test(value) ? "News Briefing"
    : /\b(hotel|flight|itinerary)\b/i.test(value) ? "Travel Planner"
    : /\b(slides?|presentation|deck)\b/i.test(value) ? "Slide Maker"
    : /\b(image|illustration|picture)\b/i.test(value) ? "Image Director"
    : "";
  const parts = [
    cowork ? "Work" : "",
    web ? "Web search" : "",
    research ? "Deep research" : "",
    analysis ? "Data analysis" : "",
    skill && skill !== "Deep Research" && skill !== "Data Analysis" ? `Skill · ${skill}` : "",
  ].filter(Boolean);
  return {
    web,
    research,
    analysis,
    cowork,
    actions,
    note: parts.length ? `${parts.join(" · ")} — selected from this message.` : "",
  };
}
