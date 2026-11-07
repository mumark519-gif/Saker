# Chat retrieval restrictions

The current raw user message, not retrieved documents or conversation history,
determines request-scoped source restrictions. This policy restricts access; it
does not grant tool permissions or replace approval, entitlement or sandbox checks.

## Execution path

- `chat_service` recognizes explicit no-web/files-only requests before automatic
  Finance admission and before fetching selected-company evidence.
- Files-only requests omit long-term memory retrieval and selected Finance/News
  evidence. Document retrieval remains user-scoped through the existing service.
- `_run_orchestration` binds the raw message to the canonical tool policy using a
  context variable. Existing request flags and enriched prompts cannot lift it.
- The orchestrator disables automatic web hints and removes disallowed planned
  and advised tool steps. Its execution metadata includes `source_policy`.
- The canonical tool permission check also denies disallowed calls before provider
  execution, including reintroduced/retried steps and `approved=True` requests.
- The scope resets even on failure and is isolated between concurrent contexts.
- The research-context formatter consumes bounded captured tool results only; it
  cannot start another search, page read or model call. Its old private retrieval
  helpers had no external callers and were removed after a reference check.
  Search excerpts are not represented as observed pages or verified current facts.

Restricted scopes permit document search and sandboxed calculation, not arbitrary
registered tools. Ordinary Auto requests retain existing routing and permissions.
No-web means no new external retrieval; it is not a promise of local-only model
inference. Files-only grounding instructions require truthful disclosure when
document evidence is absent, rather than invented current facts.

## Verification and limitations

`tests/test_chat_retrieval_restrictions.py` covers the negative freshness heuristic,
Finance admission, actual request preparation, model/UI overrides, canonical tool
execution, repeated attempts, nested cleanup and concurrent isolation. External
provider handlers are controlled fixtures; these are not live-provider tests.

Recognition is conservative English phrase matching, not comprehensive natural
language understanding. This is a current-message Chat boundary, shared by normal
and streaming preparation/orchestration. It does not establish persisted account
search preferences or propagate a new durable authorization contract to separately
created Work jobs, scheduled agents, connector jobs or all other product APIs.
Those surfaces still need their own explicit persisted source-policy contract and
verification. It does not prove the factual quality of model output.
