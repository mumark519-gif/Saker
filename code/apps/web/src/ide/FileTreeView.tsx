import { createContext, useContext, useEffect, useState } from "react";
import {
  ChevronRight, File, FileCode2, FileImage, FileJson, FileText, Folder, FolderOpen, Pencil, Settings2, Trash2,
} from "lucide-react";
import { TreeNode } from "./fileTree";

type Handlers = {
  activePath: string | null;
  onOpen: (path: string) => void;
  onRename?: (path: string) => void;
  onDelete?: (path: string) => void;
  /** Git status per path: "M" modified, "U" untracked, "A" staged. */
  decorations?: Record<string, string>;
  /** Changes whenever "Collapse all" is pressed. */
  collapseSignal?: number;
};

const CODE = new Set(["ts", "tsx", "js", "jsx", "mjs", "cjs", "py", "go", "rs", "java", "kt", "rb", "php", "c", "h", "cpp", "cs", "swift", "sh", "sql", "css", "scss", "html", "vue", "svelte"]);
const IMAGE = new Set(["png", "jpg", "jpeg", "gif", "svg", "webp", "ico"]);

export function FileIcon({ name }: { name: string }) {
  const ext = name.includes(".") ? name.split(".").pop()!.toLowerCase() : "";
  if (ext === "json" || ext === "lock") return <FileJson size={14} className="ft-ico ft-json" />;
  if (CODE.has(ext)) return <FileCode2 size={14} className={`ft-ico ft-${ext}`} />;
  if (IMAGE.has(ext)) return <FileImage size={14} className="ft-ico ft-img" />;
  if (["md", "txt", "rst"].includes(ext)) return <FileText size={14} className="ft-ico ft-doc" />;
  if (["yml", "yaml", "toml", "ini", "env", "cfg"].includes(ext) || name.startsWith(".")) return <Settings2 size={14} className="ft-ico ft-cfg" />;
  return <File size={14} className="ft-ico" />;
}

type Menu = { x: number; y: number; path: string } | null;
type Ctx = Handlers & { onMenu: (e: React.MouseEvent, path: string) => void; dirtyDirs: Set<string> };
const TreeCtx = createContext<Ctx>({ activePath: null, onOpen: () => undefined, onMenu: () => undefined, dirtyDirs: new Set() });

const STEP = 16; // px per indent level

export default function FileTreeView({ nodes, ...h }: Handlers & { nodes: TreeNode[] }) {
  const [menu, setMenu] = useState<Menu>(null);
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setMenu(null); };
    window.addEventListener("click", close);
    window.addEventListener("keydown", esc);
    return () => { window.removeEventListener("click", close); window.removeEventListener("keydown", esc); };
  }, [menu]);
  const onMenu = (e: React.MouseEvent, path: string) => {
    if (!h.onRename && !h.onDelete) return;
    e.preventDefault();
    setMenu({ x: e.clientX, y: e.clientY, path });
  };
  // A folder is marked when anything inside it has Git changes.
  const dirtyDirs = new Set<string>();
  for (const p of Object.keys(h.decorations || {})) {
    const parts = p.replace(/\/$/, "").split("/");
    for (let i = 1; i <= parts.length; i++) dirtyDirs.add(parts.slice(0, i).join("/"));
  }
  return (
    <TreeCtx.Provider value={{ ...h, onMenu, dirtyDirs }}>
      <div className="ft" role="tree">
        <Tree nodes={sortNodes(nodes)} depth={0} />
      </div>
      {menu && (
        <div className="ft-menu" role="menu" style={{ left: menu.x, top: menu.y }}>
          {h.onRename && <button role="menuitem" onClick={() => h.onRename?.(menu.path)}><Pencil size={13} />Rename</button>}
          {h.onDelete && <button role="menuitem" className="danger" onClick={() => h.onDelete?.(menu.path)}><Trash2 size={13} />Delete</button>}
        </div>
      )}
    </TreeCtx.Provider>
  );
}

function Guides({ depth }: { depth: number }) {
  return <>{Array.from({ length: depth }, (_, i) => <span key={i} className="ft-guide" style={{ left: 17 + i * STEP }} aria-hidden />)}</>;
}

function Tree({ nodes, depth }: { nodes: TreeNode[]; depth: number }) {
  const h = useContext(TreeCtx);
  return (
    <>
      {nodes.map((node) => {
        if (node.type === "dir") return <Dir key={node.path} node={node} depth={depth} />;
        const mark = h.decorations?.[node.path];
        return (
          <button key={node.path} type="button" role="treeitem" title={node.path}
                  className={`kide-tree-item ft-file ${h.activePath === node.path ? "active" : ""} ${mark ? `ft-git-${mark}` : ""}`}
                  style={{ paddingLeft: 10 + depth * STEP + 18 }}
                  onClick={() => h.onOpen(node.path)} onContextMenu={(e) => h.onMenu(e, node.path)}>
            <Guides depth={depth} />
            <FileIcon name={node.name} />
            <span className="ft-name">{node.name}</span>
            {mark && <span className="ft-mark">{mark}</span>}
          </button>
        );
      })}
    </>
  );
}

function Dir({ node, depth }: { node: TreeNode; depth: number }) {
  const h = useContext(TreeCtx);
  const [open, setOpen] = useState(depth < 1);
  useEffect(() => { if (h.collapseSignal) setOpen(false); }, [h.collapseSignal]);
  const changed = h.dirtyDirs.has(node.path);
  return (
    <div role="group">
      <button type="button" role="treeitem" aria-expanded={open} title={node.path}
              className={`kide-tree-item ft-dir ${changed ? "ft-dir-changed" : ""}`}
              style={{ paddingLeft: 10 + depth * STEP }}
              onClick={() => setOpen((v) => !v)} onContextMenu={(e) => h.onMenu(e, node.path)}>
        <Guides depth={depth} />
        <ChevronRight size={14} className={`ft-chev ${open ? "open" : ""}`} />
        {open ? <FolderOpen size={14} className="ft-ico ft-folder" /> : <Folder size={14} className="ft-ico ft-folder" />}
        <span className="ft-name">{node.name}</span>
        {changed && <span className="ft-dot" aria-label="Contains changes" />}
      </button>
      {open && node.children && <Tree nodes={sortNodes(node.children)} depth={depth + 1} />}
    </div>
  );
}

/** Folders first, then files, each alphabetically (case-insensitive). */
export function sortNodes(nodes: TreeNode[]) {
  return [...nodes].sort((a, b) => (a.type === b.type ? a.name.localeCompare(b.name, undefined, { sensitivity: "base" }) : a.type === "dir" ? -1 : 1));
}
