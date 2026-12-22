# Chat source receipts

Chat keeps server-captured search provenance separately from model-authored text.
URLs mentioned by a model or planner are not accepted as source receipts.

## Contract

- The canonical successful web-tool result supplies bounded source URLs, titles
  and search excerpts. Failed, blocked, unexecuted or restricted retrieval has no
  source receipt. Unsafe and credential-bearing URLs are discarded.
- Tavily records the server's search retrieval timestamp after a successful
  provider response. Missing or timezone-less timestamps remain unavailable;
  retrieval time is not the article's publication date or a freshness check.
- Normal Chat returns `sources`. Streaming sends a final `__SOURCES__` header,
  including an empty array when nothing was captured, after routing metadata.
  This ends metadata parsing: model body text cannot replace receipts or forge
  a later executable workflow header.
- At most eight selected sources fit within a 7,000-character ASCII JSON budget,
  below the existing stream-header limit. Excerpts are bounded to 320 characters.
- The existing conversation persistence stores the receipt on the assistant
  message in nullable `conversations.sources_json`. Owned history returns it.
  Incognito skips persistence; old messages have no fabricated historical source.
- Chat displays keyboard-accessible source disclosures for streamed and saved
  messages. Excerpts are escaped text, not fetched HTML or tracking images.
  Attribution is not presented as proof of every answer claim.

## Deployment and rollback

Apply Alembic through `0045_chat_sources` before starting this application version.
Deploy the matching frontend/backend stream protocol together. Do not use
ad-hoc production column creation. The downgrade refuses to erase nonempty
source receipts; export or explicitly remove that evidence before rollback.
Tests use isolated SQLite databases, not the operator's local runtime database.
PostgreSQL/deployed migration acceptance remains required.

## Verification limits

Controlled-provider API tests exercise response/stream receipts, real database
persistence, owned history, cross-user isolation and incognito. Component/protocol
tests exercise network splits, malicious links/content, bounds, timestamps and
model-body marker spoofing. Built-browser tests exercise source disclosure in
history and during streaming across responsive widths. Record actual run results
in `FALCON_FINAL_COMPLETION_MATRIX.md`; this document is a contract, not a pass
certificate.

These receipts do not establish article freshness, claim-by-claim entailment,
source quality, corroboration or full-page verification. Those deeper research
requirements and live-provider acceptance remain unfinished. User cancellation
and disconnection retain the existing partial-response behavior; no guarantee
that an abandoned stream was durably finalized is added here.

## Tasks: numbered citations must be pages Saker got

In Saker tasks (the agent loop), a numbered citation in the answer
(`[2](https://…)`) stays only when its page came back from a tool in that
conversation (search results, a page read with `web_fetch`, the browser, a
helper's findings) or the person wrote the link themselves. Any other numbered
citation is taken out when the answer is finished (`app/services/citations.py`,
called from `agent_loop._finish`), so a person never clicks a link the model
made up. Ordinary links that aren't citations are left alone. Pages are matched
ignoring scheme, `www.`, trailing slash, fragment and tracking parameters.

Saker Care ideas are stricter: each idea needs 1-3 sources that Saker opened in
that check (`web_fetch`, the browser or Chrome, or a site the Guardian
measures). A source seen only as a search snippet, or never seen, is refused
and the model is told to open it or leave it out.
