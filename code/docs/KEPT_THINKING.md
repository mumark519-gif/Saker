# Saker Code: Claude keeps its own turns and thinking between steps

Before, the Code agent wrote each step back into the conversation as plain text ("I called these tools: …") and all
the results as one JSON list. Claude never saw its own tool calls or which result belonged to which call, and its
thinking was thrown away, so every step had to work the plan out again.

## How it works

- `adapters._anthropic_chat` returns `CompletionResult.native`: Claude's turn as it came back (thinking with its
  signature, text, tool calls with ids). Tool calls now carry their `id`.
- `engine._results_turn` stores that turn on the assistant message (`_native`) and each result, paired by id, on the
  next user message (`_results`), next to the same text form as before. Only when every call was run and answered in
  order; a cut-off reply or calls parsed from text stay text.
- `adapters._anthropic_messages` sends a native pair as `tool_use` / `tool_result` blocks when every tool it names is
  still offered. Thinking goes back only to the same model. Anything else (shortened older steps, changed tools, a
  different provider) goes as text, exactly as GPT, Gemini and Grok always see it.
- Requests send `thinking: {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}}` with the
  beta header `thinking-binding-controls-2026-08-01`, like Saker Work (`work/docs/KEPT_THINKING.md`), so shortening
  older steps drops only the thinking that no longer fits.
- `subagents.compact` removes the native form from the steps it shortens.

## Safety net

- If Anthropic refuses a request over the kept thinking (400 that mentions it), the step is sent again at once without
  thinking (tool calls still paired), and kept thinking stays off for an hour on that server, with a warning logged.
- `SAKER_KEEP_THINKING=0` turns it off without changing code.

## Not yet

- Helpers (`run_subagent`) still keep their short histories as text.
- Ask/Plan/Review answers that stream tokens don't use tools and don't need it.
