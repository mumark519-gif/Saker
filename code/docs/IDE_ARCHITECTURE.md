# Saker Code IDE Architecture

**Updated:** 2026-11-15

## Layout

Activity bar · file explorer · Monaco editor · agent panel · bottom panel · status bar.

Panels use `useResizable` with localStorage persistence. Collapse/show via View menu and shortcuts.

## What is real

- Project file tree CRUD via FastAPI workspace boundaries
- Monaco multi-tab edit + save
- Sandboxed terminal execute + approval gate
- Shared agent (Ask/Plan/Agent/Debug) with mode-enforced tools
- Diff activity from task `file_changes`
- Checkpoints restore

## What is partial / not implemented

- Full LSP (go-to-definition, rename symbol) — Monaco syntax only unless LSP added
- Real debugger adapters
- Native PTY (current: command execute API)
- Cloud “This PC / Cloud” environment switch — Cloud option marked unavailable
- Outline / Timeline status buttons open explorer/git panels, not LSP outline

## Entry

The desktop shell renders `apps/web/src/pages/IdeWorkspace.tsx` in Tauri.
The web route is guarded by `IdeDesktopGate` and directs users to the desktop download.
