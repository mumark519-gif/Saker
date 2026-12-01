export type TreeNode = {
  name: string;
  path: string;
  type: "file" | "dir";
  children?: TreeNode[];
};

export function buildFileTree(entries: { path: string; type: string }[]): TreeNode[] {
  const root: TreeNode[] = [];
  const dirMap = new Map<string, TreeNode>();

  const ensureDir = (dirPath: string): TreeNode | null => {
    if (!dirPath) return null;
    if (dirMap.has(dirPath)) return dirMap.get(dirPath)!;
    const parts = dirPath.split("/");
    const name = parts[parts.length - 1];
    const parentPath = parts.slice(0, -1).join("/");
    const node: TreeNode = { name, path: dirPath, type: "dir", children: [] };
    dirMap.set(dirPath, node);
    const parent = parentPath ? ensureDir(parentPath) : null;
    if (parent) parent.children!.push(node);
    else root.push(node);
    return node;
  };

  const sorted = [...entries].sort((a, b) => a.path.localeCompare(b.path));
  for (const entry of sorted) {
    const parts = entry.path.split("/");
    const name = parts[parts.length - 1];
    const parentPath = parts.slice(0, -1).join("/");
    if (entry.type === "dir") {
      ensureDir(entry.path);
      continue;
    }
    const node: TreeNode = { name, path: entry.path, type: "file" };
    const parent = parentPath ? ensureDir(parentPath) : null;
    if (parent) parent.children!.push(node);
    else root.push(node);
  }

  const sortNodes = (nodes: TreeNode[]) => {
    nodes.sort((a, b) => {
      if (a.type !== b.type) return a.type === "dir" ? -1 : 1;
      return a.name.localeCompare(b.name);
    });
    for (const n of nodes) if (n.children) sortNodes(n.children);
  };
  sortNodes(root);
  return root;
}

export function parseAtMentions(text: string): string[] {
  const matches = text.match(/(^|\s)@([A-Za-z0-9_./-]+)/g) || [];
  return [...new Set(matches.map((m) => m.trim().slice(1)))];
}
