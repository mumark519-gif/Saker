# Response experience acceptance ledger

This ledger distinguishes implementation from acceptance evidence. It is not a
release-completion claim. Scope: the premium conversational response objective.

## Implemented paths

- `frontend/src/components/ResponseContent.tsx` is the shared historical and
  streaming response renderer used by `ChatView.tsx`. It handles Markdown,
  mathematics, syntax highlighting, copy controls, scoped footnotes, accessible
  tables, long-code disclosure, and optional strict numeric-table previews.
- Untrusted HTML is not rendered. Images become links rather than automatic
  tracking requests. Unsafe or credential-bearing URLs are rejected. Chart
  previews preserve table values and explicitly disclaim independent verification.
- The existing Own Module chooses presentation guidance without an additional
  model call. Execution, evidence, uncertainty, finance, coding, research,
  comparison, diagnosis, guides, and direct-answer guidance remain within the
  existing planning/provider architecture.
- Chat request generations guard against stale navigation writes. Interrupted
  output is retained and labeled; copy results depend on actual clipboard success.
  Editing populates an empty draft without changing history or sending a request.
- Deferred renderer loading preserves readable text during loading and failure;
  retry uses the existing deferred-view boundary.

## Evidence and remaining gates

Targeted automated suites cover formatting and malformed content, URL privacy,
footnote isolation, chart eligibility, clipboard failures and stale completion,
draft protection, partial-stream recovery, UTF-8 chunking, reader cleanup,
request-scope isolation, and renderer-load failure. Backend tests cover response
guidance, selected-context isolation, and legacy conversation schema compatibility.
These checks do not by themselves prove browser behavior or external integrations.

The reproducible browser command is `npm run test:response:e2e` from `frontend`.
It owns an isolated credential-free API and production frontend. Its fixture cases
cover persisted rendering, desktop/mobile layout, scoped citations, editing, and
keyboard chart disclosure. An earlier run failed during service startup;
the subsequent run reached the UI and its first four cases passed. Desktop and
mobile screenshots were inspected; chart screenshot framing was subsequently
adjusted to scroll the expanded figure into view. The fifth case exercises the
unintercepted local-core chat stream, duplicate count, actions, and history reload;
its first run failed before submission because the New chat decorative plus was
included in its accessible name. The icon is now hidden from assistive technology,
the locator is corrected, and the subsequent full run passed all five cases
(3.1 minutes). The expanded mobile chart screenshot was inspected and shows
signed bars, exact source values, keyboard focus, and the verification disclaimer.
Runtime logs also exposed enriched-prompt contamination of tool planning: policy
text caused unnecessary web retries on a simple explanation. Chat orchestration
now receives the raw request for planning while final synthesis retains the full
Own Module context and observed orchestration evidence. Regression tests and a
focused live-stream rerun are pending after that fix. This does not establish external-model answer quality
or full integration acceptance.

The full frontend unit command `node --test --test-reporter=dot tests/*.test.mjs`
completed with exit code 0 on 2026-10-17. The selected backend regression command
also completed with exit code 0 (response guidance, schema compatibility, source
provenance, retrieval restrictions, Finance/News context, chat, and Work handoff).
It emitted dependency/datetime deprecation warnings, not test failures. A later
policy fix preserves domain/artifact evidence obligations across presentation
strategies; its five focused `ResponseGuidanceTests` passed independently.
The diagnostic browser run observed application startup complete and HTTP 200 at
the old 120-second readiness boundary, but timed out before acceptance could run.
The API readiness allowance is now 240 seconds; UI assertions are unchanged.
The current `npm run build` (including `tsc --noEmit`) completed with exit code 0.
No lint script is
currently defined in the frontend package. Live streaming through the complete UI,
cancellation/navigation races in the browser, and supported integration workflows
still need explicit runtime acceptance evidence.

## Deliberate limitations to preserve in the final report

- Helpful-response feedback is local UI feedback, not a training pipeline.
- “Ask again” sends another prompt and preserves history; it is not branched
  regeneration. True regeneration remains an explicit requirement to resolve.
- Interrupted-response status is client-local, not a persisted server status.
- Synthetic seeded history verifies rendering only, not generated-answer quality,
  live financial accuracy, successful tool execution, or citation provenance.
- Existing Finance, Code, Work, research, voice, project, knowledge, memory,
  connector, artifact, Maps, and News integrations require their own evidence;
  renderer coverage is not end-to-end integration acceptance.
- The current build splits response rendering (352.22 kB) from mathematics
  (258.66 kB); the main JS chunk is 439.93 kB before gzip. Performance acceptance
  must still include cold loading, not only warmed navigation.
- No foundation model training, dataset acquisition, production deployment, or
  external-service credential validation is established by this work.

Final acceptance must map every objective requirement to current source, test,
runtime, or rendered evidence and report remaining failures separately.
