/** Turn raw provider/server errors into plain sentences. Never show JSON or stack traces on screen. */
export function friendlyError(raw: unknown): string {
  const msg = String((raw instanceof Error ? raw.message : raw) ?? "").trim();
  if (!msg) return "Something went wrong. Please try again.";
  const m = msg.toLowerCase();
  if (m.includes("rate limit") || m.includes(" 429") || m.includes("overloaded") || m.includes(" 529"))
    return "The model is busy right now. Wait a moment and try again.";
  if (m.includes("credit") && (m.includes("out of") || m.includes("insufficient") || m.includes("not enough")))
    return "You've reached your usage limit for now. It resets soon; the usage dial shows when. To keep going now, add extra usage, upgrade your plan, or add your own model key.";
  if (m.includes("context") && (m.includes("too long") || m.includes("too many tokens") || m.includes("maximum")))
    return "This conversation is too long for the model. Start a new chat and try again.";
  if (m.includes("invalid api key") || m.includes("authentication") || m.includes(" 401"))
    return "The model key isn't working. Check it in Settings, or switch to another model.";
  if (m.includes("timed out") || m.includes("timeout") || m.includes("time limit"))
    return "This took too long and was stopped. Try again, or break the task into smaller steps.";
  if (m.includes("failed to fetch") || m.includes("networkerror") || m.includes("lost touch"))
    return "Lost connection to Saker. Check your internet and try again.";
  if (m.includes("providers failed") || m.includes("provider") || m.includes("error 4") || m.includes("error 5") || /[{}[\]"]/.test(msg))
    return "The model couldn't answer this time. Try again, or pick a different model.";
  // Short, plain messages from our own API are fine to show as they are.
  return msg.length > 180 ? "Something went wrong. Please try again." : msg;
}

/** The plain reason something didn't send, then a note on what happens next ("Your message is back in the box."). */
export function friendlyErrorWith(err: unknown, note: string): string {
  const why = friendlyError(err).trim();
  return `${why}${/[.!?]$/.test(why) ? "" : "."} ${note}`;
}
