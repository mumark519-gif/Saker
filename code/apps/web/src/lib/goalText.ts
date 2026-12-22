/** What the person typed. The editor and Debug mode put instructions for the agent in front of it; those never show. */
export function goalText(goal: string): string {
  return goal
    .replace(/^[A-Z]+ MODE\b[^\n]*\n+User request:\n/, "")
    .replace(/^DEBUG MODE\. Diagnose carefully\.\n/, "");
}
