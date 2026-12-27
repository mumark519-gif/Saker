# Claude keeps its thinking between steps

Claude thinks before each step of a task. Saker used to throw that thinking away, so on the next step Claude had to
work out its plan again from the tool results alone. Now the thinking goes back with the conversation, unchanged, so
every step builds on the reasoning before it. Long tasks stay on plan, and Claude spends fewer tokens re-deriving it.

## How it works

- `agent_loop._call_one` (Claude only) keeps `thinking` and `redacted_thinking` blocks in the reply, in order, with
  their signatures. They are stored in the task's model history (`agent.messages`) and never shown to the person:
  the transcript, the answer, shared links and citation checks don't read them.
- Each Claude request sends `thinking: {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior":
  "drop_block"}}` with the beta header `thinking-binding-controls-2026-08-01`. Thinking is tied to everything
  before it. When Saker changes something earlier on purpose (older tool results shortened in batches, apps loaded
  mid-task with `find_app_tools`, a new message with a new clock), the API drops just the thinking that no longer fits
  instead of refusing the request.
- A step that forces a tool call has no thinking, so it sends none back.
- GPT, Gemini and Grok never see Claude's thinking. Their converters only read text, tool calls and tool results.
- Helpers (`run_helpers`) and Saker Care checks use the same call, so they keep their thinking too.

## Safety net

- If Anthropic refuses a request because of the kept thinking, the step is sent again at once exactly as before
  (no thinking sent back). Kept thinking then stays off for an hour on that server, and a warning is logged.
- Set `SAKER_KEEP_THINKING=0` on the server to turn it off without changing code.

## Not yet

- Saker Code's agent (`code/apps/api/app/ai/adapters.py`) passes history in a provider-neutral format and still
  drops thinking. It needs the same blocks carried through its message format.
