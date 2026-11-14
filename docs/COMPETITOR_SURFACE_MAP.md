# Competitor surface map → Kernel coverage

Original Kernel product coverage mapped to Cursor / Claude Code / Codex lanes.
We do **not** copy competitor copyrighted marketing text.

| Surface | Cursor | Claude Code | Codex | Kernel status |
|---|---|---|---|---|
| Marketing homepage | ✓ | ✓ | ✓ | PASS (rebuilt enterprise homepage) |
| Individual vs Business pricing | ✓ | ✓ | ✓ | PASS (API catalog + matrix + FAQ) |
| Feature comparison table | ✓ | ✓ | ✓ | PASS (`FEATURE_MATRIX`) |
| Pricing FAQ | ✓ | ✓ | ✓ | PASS |
| Signup / login | ✓ | ✓ | ✓ | PASS (enterprise auth screens) |
| Download desktop | ✓ | ✓ | ✓ | PARTIAL (honest pending artifacts) |
| App settings sidebar | ✓ | ✓ | ✓ | PASS (models/plans/usage/skills/marketplace/…) |
| Models settings | ✓ | ✓ | ✓ | PASS (live configured flags) |
| Usage / credits | ✓ | ✓ | ✓ | PASS (wallet + ledger) |
| Skills | Customize | SKILL.md | skills | PASS (bundled + project SKILL.md) |
| Marketplace / plugins | ✓ | plugins | plugins | PARTIAL (first-party catalog; no Open VSX fleet) |
| MCP connectors | ✓ | ✓ | ✓ | PARTIAL (catalog + GitHub gate) |
| Cloud agents | ✓ | cloud sessions | cloud | PASS (lease workers) |
| IDE + agent sidebar | ✓ | extensions | IDE ext | PASS (shared engine) |
| Team admin / SSO / SCIM | ✓ | ✓ | ✓ | PARTIAL (documented readiness; not live SSO) |
| Signed installers | ✓ | ✓ | ✓ | BLOCKED (no Rust/certs on this host) |
| Live payments | ✓ | ✓ | ✓ | BLOCKED (merchant config) |
| Full LSP / VS Code marketplace proxy | ✓ | n/a | n/a | NOT IMPLEMENTED |

**Honesty rule:** Kernel can be broader, but must not claim PASS for blocked external dependencies.
