# Kernel AI vs Cursor / Claude Code / Codex

Vision target: dual **Kernel Agent** + **Kernel IDE** on one shared engine — not a clone UI, but equivalent coding power.

## Capability map

| Capability | Cursor | Claude Code | Codex | Kernel (before) | Kernel (this pass) |
|---|---|---|---|---|---|
| Ask / Plan / Agent modes | Yes | Plan + agent | Agent | Partial | Full modes |
| Debug-oriented agent | Partial | Via prompts | Via prompts | Partial | Debug mode |
| Multi-file tools | Yes | Yes | Yes | write/read/search | + edit patch, glob, delete |
| Diff review apply/reject | Yes | CLI review | PR/diff | Missing | Diff review panel |
| Checkpoints / restore | Yes | Partial | Partial | Missing | Task checkpoints |
| Project rules | .cursor/rules | CLAUDE.md | AGENTS.md | Missing | `.kernel/rules.md` |
| Inline edit (Cmd+K) | Yes | N/A | N/A | Missing | Inline edit |
| @ file mentions | Yes | Mentions | Mentions | Missing | @path mentions |
| Nested explorer | Yes | N/A | N/A | Flat | Nested tree |
| Command palette | Yes | Slash cmds | Slash | Missing | Ctrl/Cmd+P/K palette |
| Status bar | Yes | N/A | N/A | Missing | Status bar |
| Drag-resize panels | Yes | N/A | N/A | Toggle only | Drag splitters |
| Sandboxed terminal | Partial | Local | Sandbox | Fail-closed Docker | Same + IDE term |
| Approval for dangerous ops | Yes | Yes | Yes | Commands | Commands + edit summary |
| Autocomplete Tab | Yes | N/A | N/A | No | Ghost-text API + Monaco inline |
| Cloud agents | Yes | cloud sessions | Cloud | Lease workers | Cloud workers |
| CLI headless agent | Partial | Yes | Yes | Missing | `apps/cli` Kernel CLI |
| Voice | No | No | No | Added | Kept |

## Explicit non-goals (still)

- VS Code / Open VSX marketplace proxy
- Pixel-perfect Cursor clone chrome
- Live SSO / SCIM without IdP config
