import { useEffect, useState } from "react";
import {
  ChevronRight, File, FileCode2, FileImage, FileJson, FileText, Folder, FolderOpen, Pencil, Settings2, Trash2,
} from "lucide-react";
import { TreeNode } from "./fileTree";

type Handlers = {
  activePath: string | null;
  onOpen: (path: string) => void;
  onRename?: (path: string) => void;
  onDelete?: (path: string) => void;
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

export default function FileTreeView({ nodes, depth = 0, ...h }: Handlers & { nodes: TreeNode[]; depth?: number }) {
  const [menu, setMenu] = useState<Menu>(null);
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setMenu(null); };
    window.addEventListener("click", close);
    window.addEventListener("keydown", esc);
    return () => { window.removeEventListener("click", close); window.removeEventListener("keydown", esc); };
  }, [menu]);
  const openMenu = (e: React.MouseEvent, path: string) => {
    if (!h.onRename && !h.onDelete) return;
    e.preventDefault();
    setMenu({ x: e.clientX, y: e.clientY, path });
  };
  return (
    <>
      <Tree nodes={nodes} depth={depth} onMenu={openMenu} {...h} />
      {menu && (
        <div className="ft-menu" role="menu" style={{ left: menu.x, top: menu.y }}>
          {h.onRename && <button role="menuitem" onClick={() => h.onRename?.(menu.path)}><Pencil size={13} />Rename</button>}
          {h.onDelete && <button role="menuitem" className="danger" onClick={() => h.onDelete?.(menu.path)}><Trash2 size={13} />Delete</button>}
        </div>
      )}
    </>
  );
}

function Tree({ nodes, depth, onMenu, ...h }: Handlers & { nodes: TreeNode[]; depth: number; onMenu: (e: React.MouseEvent, path: string) => void }) {
  return (
    <>
      {nodes.map((node) => node.type === "dir"
        ? <Dir key={node.path} node={node} depth={depth} onMenu={onMenu} {...h} />
        : (
          <button key={node.path} type="button" title={node.path}
                  className={`kide-tree-item ${h.activePath === node.path ? "active" : ""}`}
                  style={{ paddingLeft: `${0.55 + depth * 0.8 + 1}rem` }}
                  onClick={() => h.onOpen(node.path)} onContextMenu={(e) => onMenu(e, node.path)}>
            <FileIcon name={node.name} />
            <span className="ft-name">{node.name}</span>
          </button>
        ))}
    </>
  );
}

function Dir({ node, depth, onMenu, ...h }: Handlers & { node: TreeNode; depth: number; onMenu: (e: React.MouseEvent, path: string) => void }) {
  const [open, setOpen] = useState(depth < 1);
  return (
    <div>
      <button type="button" className="kide-tree-item ft-dir" aria-expanded={open} title={node.path}
              style={{ paddingLeft: `${0.55 + depth * 0.8}rem` }}
              onClick={() => setOpen((v) => !v)} onContextMenu={(e) => onMenu(e, node.path)}>
        <ChevronRight size={13} className={`ft-chev ${open ? "open" : ""}`} />
        {open ? <FolderOpen size={14} className="ft-ico ft-folder" /> : <Folder size={14} className="ft-ico ft-folder" />}
        <span className="ft-name">{node.name}</span>
      </button>
      {open && node.children && <Tree nodes={node.children} depth={depth + 1} onMenu={onMenu} {...h} />}
    </div>
  );
}
