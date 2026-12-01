import { useState } from "react";
import { TreeNode } from "./fileTree";

export default function FileTreeView({
  nodes,
  activePath,
  onOpen,
  onRename,
  onDelete,
  depth = 0,
}: {
  nodes: TreeNode[];
  activePath: string | null;
  onOpen: (path: string) => void;
  onRename?: (path: string) => void;
  onDelete?: (path: string) => void;
  depth?: number;
}) {
  return (
    <>
      {nodes.map((node) =>
        node.type === "dir" ? (
          <DirNode
            key={node.path}
            node={node}
            activePath={activePath}
            onOpen={onOpen}
            onRename={onRename}
            onDelete={onDelete}
            depth={depth}
          />
        ) : (
          <button
            key={node.path}
            className={`kide-tree-item ${activePath === node.path ? "active" : ""}`}
            style={{ paddingLeft: `${0.7 + depth * 0.75}rem` }}
            onClick={() => onOpen(node.path)}
            onContextMenu={(e) => {
              e.preventDefault();
              const action = window.prompt(`Action for ${node.path}: rename | delete`, "rename");
              if (action === "rename") onRename?.(node.path);
              if (action === "delete") onDelete?.(node.path);
            }}
          >
            <span className="ico">📄</span>
            {node.name}
          </button>
        ),
      )}
    </>
  );
}

function DirNode({
  node,
  activePath,
  onOpen,
  onRename,
  onDelete,
  depth,
}: {
  node: TreeNode;
  activePath: string | null;
  onOpen: (path: string) => void;
  onRename?: (path: string) => void;
  onDelete?: (path: string) => void;
  depth: number;
}) {
  const [open, setOpen] = useState(depth < 2);
  return (
    <div>
      <button
        className="kide-tree-item"
        style={{ paddingLeft: `${0.7 + depth * 0.75}rem` }}
        onClick={() => setOpen((v) => !v)}
        onContextMenu={(e) => {
          e.preventDefault();
          const action = window.prompt(`Action for ${node.path}: rename | delete`, "rename");
          if (action === "rename") onRename?.(node.path);
          if (action === "delete") onDelete?.(node.path);
        }}
      >
        <span className="ico">{open ? "▼" : "▶"}</span>
        <span className="ico">📁</span>
        {node.name}
      </button>
      {open && node.children && (
        <FileTreeView
          nodes={node.children}
          activePath={activePath}
          onOpen={onOpen}
          onRename={onRename}
          onDelete={onDelete}
          depth={depth + 1}
        />
      )}
    </div>
  );
}
