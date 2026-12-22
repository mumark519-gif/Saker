import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronRight, Clipboard, FilePlus2, FolderPlus, CopyPlus, Pencil, Search, SquareTerminal, Trash2,
} from "lucide-react";
import { TreeNode } from "./fileTree";

type Handlers = {
  activePath: string | null;
  onOpen: (path: string) => void;
  /** Rename by asking for a new path (used when inline rename isn't wired). */
  onRename?: (path: string) => void;
  /** Rename in place: the new full path. */
  onRenameTo?: (path: string, to: string) => void | Promise<void>;
  onDelete?: (path: string) => void;
  /** Start a new file or folder inside this folder ("" for the project root). */
  onNewFile?: (dir: string) => void;
  onNewFolder?: (dir: string) => void;
  /** Open a terminal in this folder. */
  onOpenTerminal?: (dir: string) => void;
  /** Copy a file next to itself. */
  onDuplicate?: (path: string) => void;
  /** Search only inside this folder. */
  onFindIn?: (dir: string) => void;
  /** Files dropped from the computer into this folder. */
  onUpload?: (dir: string, files: File[]) => void;
  /** Keep the file open (a double click), rather than letting the next one replace it. */
  onKeep?: (path: string) => void;
  /** Absolute path of the project on disk, for "Copy path". */
  rootPath?: string | null;
  /** Git status per path: "M" modified, "U" untracked, "A" staged, "D" deleted. */
  decorations?: Record<string, string>;
  /** Changes whenever "Collapse all" is pressed. */
  collapseSignal?: number;
};

// ---------------------------------------------------------------- file icons
// Small coloured badges per file type, in the spirit of VS Code's and Cursor's icon themes.
type Badge = { text: string; bg: string; fg?: string };
const BY_EXT: Record<string, Badge> = {
  ts: { text: "TS", bg: "#3178c6" }, tsx: { text: "TSX", bg: "#3178c6" }, mts: { text: "TS", bg: "#3178c6" }, cts: { text: "TS", bg: "#3178c6" },
  js: { text: "JS", bg: "#e8c547", fg: "#1f1e1d" }, jsx: { text: "JSX", bg: "#e8c547", fg: "#1f1e1d" }, mjs: { text: "JS", bg: "#e8c547", fg: "#1f1e1d" }, cjs: { text: "JS", bg: "#e8c547", fg: "#1f1e1d" },
  py: { text: "PY", bg: "#3c78aa" }, pyi: { text: "PY", bg: "#3c78aa" }, ipynb: { text: "NB", bg: "#e8772e" },
  go: { text: "GO", bg: "#00a7d0" }, rs: { text: "RS", bg: "#c4653b" }, java: { text: "JV", bg: "#d9534f" }, kt: { text: "KT", bg: "#8e5bd8" },
  rb: { text: "RB", bg: "#c0392b" }, php: { text: "PHP", bg: "#7a86b8" }, cs: { text: "C#", bg: "#68217a" }, swift: { text: "SW", bg: "#f05138" },
  c: { text: "C", bg: "#5c6bc0" }, h: { text: "H", bg: "#7986cb" }, cpp: { text: "C++", bg: "#00599c" }, hpp: { text: "H++", bg: "#00599c" },
  dart: { text: "DT", bg: "#0175c2" }, lua: { text: "LUA", bg: "#2c2d72" }, r: { text: "R", bg: "#276dc3" }, scala: { text: "SC", bg: "#dc322f" },
  ex: { text: "EX", bg: "#6e4a7e" }, exs: { text: "EX", bg: "#6e4a7e" }, zig: { text: "ZIG", bg: "#f7a41d", fg: "#1f1e1d" },
  html: { text: "<>", bg: "#e34c26" }, htm: { text: "<>", bg: "#e34c26" }, vue: { text: "VUE", bg: "#41b883" }, svelte: { text: "SV", bg: "#ff3e00" }, astro: { text: "AS", bg: "#ff5d01" },
  css: { text: "#", bg: "#2965f1" }, scss: { text: "S", bg: "#cd6799" }, sass: { text: "S", bg: "#cd6799" }, less: { text: "LS", bg: "#1d365d" },
  json: { text: "{}", bg: "#c7a033", fg: "#1f1e1d" }, jsonc: { text: "{}", bg: "#c7a033", fg: "#1f1e1d" },
  yml: { text: "YML", bg: "#b34a4a" }, yaml: { text: "YML", bg: "#b34a4a" }, toml: { text: "TML", bg: "#9c4221" }, xml: { text: "XML", bg: "#e37933" },
  ini: { text: "INI", bg: "#6b7280" }, cfg: { text: "CFG", bg: "#6b7280" }, conf: { text: "CFG", bg: "#6b7280" },
  md: { text: "M↓", bg: "#4a8fd8" }, mdx: { text: "MDX", bg: "#4a8fd8" }, txt: { text: "TXT", bg: "#6b7280" }, rst: { text: "RST", bg: "#6b7280" },
  sh: { text: "$_", bg: "#3d9a4f" }, bash: { text: "$_", bg: "#3d9a4f" }, zsh: { text: "$_", bg: "#3d9a4f" }, ps1: { text: "PS", bg: "#2671be" }, bat: { text: "BAT", bg: "#3d9a4f" },
  sql: { text: "SQL", bg: "#e38c00" }, prisma: { text: "PR", bg: "#2d3748" }, graphql: { text: "GQL", bg: "#e535ab" }, gql: { text: "GQL", bg: "#e535ab" },
  png: { text: "IMG", bg: "#26a69a" }, jpg: { text: "IMG", bg: "#26a69a" }, jpeg: { text: "IMG", bg: "#26a69a" }, gif: { text: "GIF", bg: "#26a69a" },
  webp: { text: "IMG", bg: "#26a69a" }, ico: { text: "ICO", bg: "#26a69a" }, svg: { text: "SVG", bg: "#ffb13b", fg: "#1f1e1d" },
  pdf: { text: "PDF", bg: "#d32f2f" }, zip: { text: "ZIP", bg: "#8d6e63" }, lock: { text: "LCK", bg: "#5f6368" }, log: { text: "LOG", bg: "#5f6368" },
  csv: { text: "CSV", bg: "#1e8e3e" }, env: { text: "ENV", bg: "#e8c547", fg: "#1f1e1d" }, wasm: { text: "WA", bg: "#654ff0" },
};
const BY_NAME: Record<string, Badge> = {
  "package.json": { text: "NPM", bg: "#cb3837" }, "package-lock.json": { text: "NPM", bg: "#7f2a29" }, "pnpm-lock.yaml": { text: "PN", bg: "#f69220" },
  "yarn.lock": { text: "YN", bg: "#2c8ebb" }, "bun.lockb": { text: "BUN", bg: "#3b3b3b" }, "tsconfig.json": { text: "TS", bg: "#235a97" },
  "dockerfile": { text: "DKR", bg: "#1d63ed" }, "docker-compose.yml": { text: "DKR", bg: "#1d63ed" }, "docker-compose.yaml": { text: "DKR", bg: "#1d63ed" },
  ".gitignore": { text: "GIT", bg: "#f05033" }, ".gitattributes": { text: "GIT", bg: "#f05033" }, ".gitmodules": { text: "GIT", bg: "#f05033" },
  ".env": { text: "ENV", bg: "#e8c547", fg: "#1f1e1d" }, ".env.local": { text: "ENV", bg: "#e8c547", fg: "#1f1e1d" }, ".env.example": { text: "ENV", bg: "#a68b2f" },
  "readme.md": { text: "i", bg: "#3b82f6" }, "license": { text: "©", bg: "#c9a227", fg: "#1f1e1d" }, "license.md": { text: "©", bg: "#c9a227", fg: "#1f1e1d" },
  "makefile": { text: "MK", bg: "#6d8086" }, "cargo.toml": { text: "RS", bg: "#c4653b" }, "cargo.lock": { text: "RS", bg: "#7d3f24" },
  "go.mod": { text: "GO", bg: "#00a7d0" }, "go.sum": { text: "GO", bg: "#00718d" }, "requirements.txt": { text: "PY", bg: "#3c78aa" },
  "pyproject.toml": { text: "PY", bg: "#3c78aa" }, ".prettierrc": { text: "PR", bg: "#56b3b4" }, ".eslintrc": { text: "ES", bg: "#4b32c3" },
  "vite.config.ts": { text: "VT", bg: "#646cff" }, "vite.config.js": { text: "VT", bg: "#646cff" }, ".editorconfig": { text: "EC", bg: "#6b7280" },
  ".npmrc": { text: "NPM", bg: "#cb3837" }, ".nvmrc": { text: "NODE", bg: "#3c873a" }, "claude.md": { text: "AI", bg: "#20b486" }, "agents.md": { text: "AI", bg: "#20b486" },
};

export function fileBadge(name: string): Badge {
  const lower = name.toLowerCase();
  if (BY_NAME[lower]) return BY_NAME[lower];
  if (lower.startsWith(".env")) return BY_NAME[".env"];
  if (lower.startsWith("dockerfile")) return BY_NAME.dockerfile;
  if (/\.(test|spec)\.[jt]sx?$/.test(lower)) return { text: "✓", bg: "#2e9e6a" };
  if (lower.endsWith(".d.ts")) return { text: "DTS", bg: "#2a5f99" };
  const ext = lower.includes(".") ? lower.split(".").pop()! : "";
  return BY_EXT[ext] || { text: "", bg: "transparent" };
}

export function FileIcon({ name }: { name: string }) {
  const b = fileBadge(name);
  if (!b.text) {
    return (
      <svg className="ft-ico ft-ico-plain" width="15" height="15" viewBox="0 0 16 16" aria-hidden>
        <path d="M4 1.75h5.2L12.5 5v9.25H4z" fill="none" stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round" />
        <path d="M9 1.75V5.3h3.5" fill="none" stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round" />
      </svg>
    );
  }
  return (
    <span className="ft-badge" style={{ background: b.bg, color: b.fg || "#fff" }} data-len={b.text.length} aria-hidden>
      {b.text}
    </span>
  );
}

const FOLDER_TINT: Record<string, string> = {
  src: "#5b9bd5", app: "#5b9bd5", lib: "#5b9bd5", components: "#7cb342", pages: "#ef6c00", routes: "#ef6c00", api: "#8e24aa",
  test: "#2e9e6a", tests: "#2e9e6a", __tests__: "#2e9e6a", spec: "#2e9e6a", public: "#26a69a", assets: "#26a69a", static: "#26a69a",
  styles: "#cd6799", docs: "#4a8fd8", scripts: "#3d9a4f", config: "#6b7280", ".github": "#8b949e", ".vscode": "#2f80ed",
  node_modules: "#7f8c3a", dist: "#8d6e63", build: "#8d6e63", hooks: "#ab47bc", utils: "#00897b", types: "#3178c6", server: "#e53935",
};
function FolderIcon({ name, open }: { name: string; open: boolean }) {
  const tint = FOLDER_TINT[name.toLowerCase()] || "#d9a441";
  return open ? (
    <svg className="ft-ico" width="16" height="16" viewBox="0 0 16 16" aria-hidden>
      <path d="M1.5 3.5h4.2l1.4 1.5h6.4v1.5H4.2L2.4 12.5H1.5z" fill={tint} opacity=".55" />
      <path d="M3.9 6.5h11.1l-2.2 6H1.7z" fill={tint} />
    </svg>
  ) : (
    <svg className="ft-ico" width="16" height="16" viewBox="0 0 16 16" aria-hidden>
      <path d="M1.5 3.5h4.2l1.4 1.5h7.4v7.5H1.5z" fill={tint} />
      <path d="M1.5 6h13" stroke="rgba(0,0,0,.18)" strokeWidth="1" />
    </svg>
  );
}

// ---------------------------------------------------------------- tree
type Menu = { x: number; y: number; path: string; dir: boolean } | null;
type Ctx = Handlers & {
  onMenu: (e: React.MouseEvent, path: string, dir: boolean) => void;
  dirtyDirs: Set<string>;
  focus: string | null;
  setFocus: (p: string) => void;
  renaming: string | null;
  setRenaming: (p: string | null) => void;
  open: Set<string>;
  toggle: (p: string, on?: boolean) => void;
  dragOver: string | null;
  setDragOver: (p: string | null) => void;
};
const TreeCtx = createContext<Ctx | null>(null);

const STEP = 12; // px per indent level, like VS Code

const parentOf = (p: string) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "");

export default function FileTreeView({ nodes, ...h }: Handlers & { nodes: TreeNode[] }) {
  const [menu, setMenu] = useState<Menu>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<string>>(() => new Set(nodes.filter((n) => n.type === "dir").length <= 3 ? nodes.filter((n) => n.type === "dir").map((n) => n.path) : []));
  const root = useRef<HTMLDivElement>(null);

  const toggle = (p: string, on?: boolean) => setOpen((s) => {
    const n = new Set(s);
    const next = on ?? !n.has(p);
    if (next) n.add(p); else n.delete(p);
    return n;
  });

  // Collapse all.
  useEffect(() => { if (h.collapseSignal) setOpen(new Set()); }, [h.collapseSignal]);
  // Reveal the file you're editing: open every folder above it.
  useEffect(() => {
    if (!h.activePath) return;
    setFocus(h.activePath);
    const parts = h.activePath.split("/");
    if (parts.length < 2) return;
    setOpen((s) => {
      const n = new Set(s);
      for (let i = 1; i < parts.length; i++) n.add(parts.slice(0, i).join("/"));
      return n.size === s.size ? s : n;
    });
  }, [h.activePath]);

  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setMenu(null); };
    window.addEventListener("click", close);
    window.addEventListener("blur", close);
    window.addEventListener("keydown", esc);
    return () => { window.removeEventListener("click", close); window.removeEventListener("blur", close); window.removeEventListener("keydown", esc); };
  }, [menu]);

  const onMenu = (e: React.MouseEvent, path: string, dir: boolean) => {
    e.preventDefault();
    setFocus(path);
    // Keep the menu on screen.
    const x = Math.min(e.clientX, window.innerWidth - 230);
    const y = Math.min(e.clientY, window.innerHeight - 280);
    setMenu({ x, y, path, dir });
  };

  // A folder is marked when anything inside it has Git changes.
  const dirtyDirs = useMemo(() => {
    const out = new Set<string>();
    for (const p of Object.keys(h.decorations || {})) {
      const parts = p.replace(/\/$/, "").split("/");
      for (let i = 1; i < parts.length; i++) out.add(parts.slice(0, i).join("/"));
    }
    return out;
  }, [h.decorations]);

  // The rows as they appear on screen, for the arrow keys.
  const visible = useMemo(() => {
    const out: { path: string; dir: boolean }[] = [];
    const walk = (list: TreeNode[]) => {
      for (const n of sortNodes(list)) {
        out.push({ path: n.path, dir: n.type === "dir" });
        if (n.type === "dir" && open.has(n.path) && n.children) walk(n.children);
      }
    };
    walk(nodes);
    return out;
  }, [nodes, open]);

  function onKeyDown(e: React.KeyboardEvent) {
    if (renaming) return;
    const i = visible.findIndex((r) => r.path === focus);
    const cur = visible[i];
    const go = (j: number) => {
      const r = visible[Math.max(0, Math.min(visible.length - 1, j))];
      if (!r) return;
      setFocus(r.path);
      root.current?.querySelector<HTMLElement>(`[data-path="${CSS.escape(r.path)}"]`)?.focus();
    };
    if (e.key === "ArrowDown") { e.preventDefault(); go(i + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); go(i - 1); }
    else if (e.key === "Home") { e.preventDefault(); go(0); }
    else if (e.key === "End") { e.preventDefault(); go(visible.length - 1); }
    else if (e.key === "ArrowRight" && cur?.dir) { e.preventDefault(); if (!open.has(cur.path)) toggle(cur.path, true); else go(i + 1); }
    else if (e.key === "ArrowLeft" && cur) {
      e.preventDefault();
      if (cur.dir && open.has(cur.path)) toggle(cur.path, false);
      else { const p = parentOf(cur.path); if (p) go(visible.findIndex((r) => r.path === p)); }
    }
    else if (e.key === "Enter" && cur) { e.preventDefault(); if (cur.dir) toggle(cur.path); else h.onOpen(cur.path); }
    else if (e.key === "F2" && cur && (h.onRenameTo || h.onRename)) { e.preventDefault(); if (h.onRenameTo) setRenaming(cur.path); else h.onRename?.(cur.path); }
    else if ((e.key === "Delete" || (e.key === "Backspace" && (e.metaKey || e.ctrlKey))) && cur && h.onDelete) { e.preventDefault(); h.onDelete(cur.path); }
  }

  // Drop on the empty space below the tree: move to the project root.
  const rootDrop = {
    onDragOver: (e: React.DragEvent) => { if (h.onRenameTo && (e.dataTransfer.types.includes("application/x-saker-path") || (h.onUpload && e.dataTransfer.types.includes("Files")))) { e.preventDefault(); setDragOver(""); } },
    onDragLeave: () => setDragOver(null),
    onDrop: (e: React.DragEvent) => {
      const from = e.dataTransfer.getData("application/x-saker-path");
      setDragOver(null);
      if (h.onUpload && e.dataTransfer.files.length) { e.preventDefault(); h.onUpload("", Array.from(e.dataTransfer.files)); return; }
      if (!from || !h.onRenameTo || !from.includes("/")) return;
      e.preventDefault();
      void h.onRenameTo(from, from.split("/").pop()!);
    },
  };

  const m = menu;
  const menuDir = m ? (m.dir ? m.path : parentOf(m.path)) : "";
  const copy = (text: string) => { void navigator.clipboard?.writeText(text).catch(() => undefined); };
  const absolute = (p: string) => (h.rootPath ? `${h.rootPath.replace(/[\\/]+$/, "")}/${p}` : p);

  return (
    <TreeCtx.Provider value={{ ...h, onMenu, dirtyDirs, focus, setFocus, renaming, setRenaming, open, toggle, dragOver, setDragOver }}>
      <div className={`ft ${dragOver === "" ? "ft-drop-root" : ""}`} role="tree" ref={root} onKeyDown={onKeyDown}
           onContextMenu={(e) => { if (e.target === e.currentTarget && (h.onNewFile || h.onNewFolder)) { e.preventDefault(); setMenu({ x: e.clientX, y: e.clientY, path: "", dir: true }); } }}
           {...rootDrop}>
        <Tree nodes={sortNodes(nodes)} depth={0} />
        <div className="ft-tail" {...rootDrop} />
      </div>
      {m && (
        <div className="ft-menu" role="menu" style={{ left: m.x, top: m.y }} onClick={(e) => e.stopPropagation()}>
          {h.onNewFile && <button role="menuitem" onClick={() => { setMenu(null); h.onNewFile?.(menuDir); }}><FilePlus2 size={13} />New file…</button>}
          {h.onNewFolder && <button role="menuitem" onClick={() => { setMenu(null); h.onNewFolder?.(menuDir); }}><FolderPlus size={13} />New folder…</button>}
          {h.onOpenTerminal && <button role="menuitem" onClick={() => { setMenu(null); h.onOpenTerminal?.(menuDir); }}><SquareTerminal size={13} />Open in terminal</button>}
          {h.onFindIn && m.dir && <button role="menuitem" onClick={() => { setMenu(null); h.onFindIn?.(menuDir); }}><Search size={13} />Search in this folder</button>}
          {m.path && (
            <>
              <hr />
              {h.onDuplicate && !m.dir && <button role="menuitem" onClick={() => { setMenu(null); h.onDuplicate?.(m.path); }}><CopyPlus size={13} />Duplicate</button>}
              <button role="menuitem" onClick={() => { setMenu(null); copy(absolute(m.path)); }}><Clipboard size={13} />Copy path</button>
              <button role="menuitem" onClick={() => { setMenu(null); copy(m.path); }}><Clipboard size={13} />Copy relative path</button>
              {(h.onRenameTo || h.onRename) && <hr />}
              {(h.onRenameTo || h.onRename) && (
                <button role="menuitem" onClick={() => { setMenu(null); if (h.onRenameTo) setRenaming(m.path); else h.onRename?.(m.path); }}>
                  <Pencil size={13} />Rename<kbd>F2</kbd>
                </button>
              )}
              {h.onDelete && <button role="menuitem" className="danger" onClick={() => { setMenu(null); h.onDelete?.(m.path); }}><Trash2 size={13} />Delete<kbd>Del</kbd></button>}
            </>
          )}
        </div>
      )}
    </TreeCtx.Provider>
  );
}

function Guides({ depth }: { depth: number }) {
  return <>{Array.from({ length: depth }, (_, i) => <span key={i} className="ft-guide" style={{ left: 14 + i * STEP }} aria-hidden />)}</>;
}

function RenameBox({ path, isDir }: { path: string; isDir: boolean }) {
  const h = useContext(TreeCtx)!;
  const name = path.split("/").pop() || path;
  const [value, setValue] = useState(name);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.focus();
    // Select the name without its extension, like VS Code.
    const dot = isDir ? -1 : name.lastIndexOf(".");
    el.setSelectionRange(0, dot > 0 ? dot : name.length);
  }, []);
  const done = (commit: boolean) => {
    h.setRenaming(null);
    const v = value.trim();
    if (!commit || !v || v === name || /[\\/]/.test(v) && v.includes("..")) return;
    const dir = parentOf(path);
    void h.onRenameTo?.(path, dir ? `${dir}/${v}` : v);
  };
  return (
    <input ref={input} className="ft-rename" value={value} aria-label={`Rename ${name}`}
           onChange={(e) => setValue(e.target.value)} onClick={(e) => e.stopPropagation()}
           onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); }}
           onBlur={() => done(true)} />
  );
}

function Tree({ nodes, depth }: { nodes: TreeNode[]; depth: number }) {
  const h = useContext(TreeCtx)!;
  return (
    <>
      {nodes.map((node) => {
        if (node.type === "dir") return <Dir key={node.path} node={node} depth={depth} />;
        const mark = h.decorations?.[node.path];
        const active = h.activePath === node.path;
        return (
          <div key={node.path} role="treeitem" aria-selected={active} tabIndex={h.focus === node.path || (!h.focus && depth === 0) ? 0 : -1}
               data-path={node.path} title={node.path} draggable={!!h.onRenameTo}
               onDragStart={(e) => { e.dataTransfer.setData("application/x-saker-path", node.path); e.dataTransfer.effectAllowed = "move"; }}
               className={`kide-tree-item ft-file ${active ? "active" : ""} ${h.focus === node.path ? "focused" : ""} ${mark ? `ft-git-${mark}` : ""}`}
               style={{ paddingLeft: 8 + depth * STEP + 16 }}
               onClick={() => { h.setFocus(node.path); h.onOpen(node.path); }} onDoubleClick={() => h.onKeep?.(node.path)} onContextMenu={(e) => h.onMenu(e, node.path, false)}>
            <Guides depth={depth} />
            <FileIcon name={node.name} />
            {h.renaming === node.path ? <RenameBox path={node.path} isDir={false} /> : <span className="ft-name">{node.name}</span>}
            {mark && <span className="ft-mark" title={MARK_LABEL[mark] || mark}>{mark}</span>}
          </div>
        );
      })}
    </>
  );
}

const MARK_LABEL: Record<string, string> = { M: "Modified", U: "Untracked", A: "Added", D: "Deleted", R: "Renamed" };

function Dir({ node, depth }: { node: TreeNode; depth: number }) {
  const h = useContext(TreeCtx)!;
  const open = h.open.has(node.path);
  const changed = h.dirtyDirs.has(node.path);
  const drop = h.dragOver === node.path;
  return (
    <div role="group" className={drop ? "ft-drop" : ""}>
      <div role="treeitem" aria-expanded={open} tabIndex={h.focus === node.path ? 0 : -1} data-path={node.path} title={node.path}
           draggable={!!h.onRenameTo}
           onDragStart={(e) => { e.dataTransfer.setData("application/x-saker-path", node.path); e.dataTransfer.effectAllowed = "move"; }}
           onDragOver={(e) => {
             if (!h.onRenameTo || !(e.dataTransfer.types.includes("application/x-saker-path") || (h.onUpload && e.dataTransfer.types.includes("Files")))) return;
             e.preventDefault(); e.stopPropagation(); h.setDragOver(node.path);
           }}
           onDragLeave={() => h.setDragOver(null)}
           onDrop={(e) => {
             e.preventDefault(); e.stopPropagation(); h.setDragOver(null);
             if (h.onUpload && e.dataTransfer.files.length) { h.onUpload(node.path, Array.from(e.dataTransfer.files)); h.toggle(node.path, true); return; }
             const from = e.dataTransfer.getData("application/x-saker-path");
             if (!from || from === node.path || node.path.startsWith(`${from}/`) || parentOf(from) === node.path) return;
             void h.onRenameTo?.(from, `${node.path}/${from.split("/").pop()}`);
             h.toggle(node.path, true);
           }}
           className={`kide-tree-item ft-dir ${changed ? "ft-dir-changed" : ""} ${h.focus === node.path ? "focused" : ""}`}
           style={{ paddingLeft: 8 + depth * STEP }}
           onClick={() => { h.setFocus(node.path); h.toggle(node.path); }} onContextMenu={(e) => h.onMenu(e, node.path, true)}>
        <Guides depth={depth} />
        <ChevronRight size={14} className={`ft-chev ${open ? "open" : ""}`} />
        <FolderIcon name={node.name} open={open} />
        {h.renaming === node.path ? <RenameBox path={node.path} isDir /> : <span className="ft-name">{node.name}</span>}
        {changed && <span className="ft-dot" aria-label="Contains changes" />}
      </div>
      {open && node.children && <Tree nodes={sortNodes(node.children)} depth={depth + 1} />}
    </div>
  );
}

/** Folders first, then files, each alphabetically (case-insensitive). */
export function sortNodes(nodes: TreeNode[]) {
  return [...nodes].sort((a, b) => (a.type === b.type ? a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true }) : a.type === "dir" ? -1 : 1));
}
