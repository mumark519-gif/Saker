import { parseJsonc } from "./dap";

/** Something the project can run: a package.json script, a Makefile target, a VS Code task… */
export type Task = { name: string; command: string; from: string; dir?: string };

const quote = (p: string) => (/^[\w./:@%+=-]+$/.test(p) ? p : `"${p.replace(/(["$`\\])/g, "\\$1")}"`);

export async function findTasks(files: Set<string>, read: (p: string) => Promise<string>): Promise<Task[]> {
  const out: Task[] = [];
  const tryRead = async (f: string, use: (text: string) => void) => { if (files.has(f)) try { use(await read(f)); } catch { /* skip a file that can't be read */ } };
  await tryRead(".vscode/tasks.json", (t) => {
    for (const x of parseJsonc(t).tasks || []) if (x.command || x.script) {
      const command = x.type === "npm" ? `npm run ${x.script}` : [x.command, ...(x.args || []).map((a: unknown) => quote(String((a as { value?: string })?.value ?? a)))].join(" ");
      out.push({ name: x.label || command, command: command.replace(/\$\{workspaceFolder\}[\\/]?/g, "./"), from: "tasks.json" });
    }
  });
  // package.json at the top, and in folders up to two deep (a monorepo's apps).
  const packages = [...files].filter((f) => /(^|\/)package\.json$/.test(f) && f.split("/").length <= 3).slice(0, 12);
  for (const f of packages) await tryRead(f, (t) => {
    const dir = f.slice(0, -"package.json".length).replace(/\/$/, "");
    const has = (n: string) => files.has(dir ? `${dir}/${n}` : n) || files.has(n);
    const pm = has("pnpm-lock.yaml") ? "pnpm" : has("yarn.lock") ? "yarn" : has("bun.lockb") || has("bun.lock") ? "bun" : "npm";
    for (const s of Object.keys(JSON.parse(t).scripts || {})) out.push({ name: s, command: `${pm} run ${s}`, from: f, dir });
  });
  await tryRead("Makefile", (t) => { for (const m of t.matchAll(/^([A-Za-z][\w.-]*)\s*:(?!=)/gm)) if (!out.some((x) => x.command === `make ${m[1]}`)) out.push({ name: m[1], command: `make ${m[1]}`, from: "Makefile" }); });
  if (files.has("Cargo.toml")) for (const c of ["run", "test", "build"]) out.push({ name: c, command: `cargo ${c}`, from: "Cargo.toml" });
  if (files.has("go.mod")) for (const [n, c] of [["run", "go run ."], ["test", "go test ./..."], ["build", "go build ./..."]]) out.push({ name: n, command: c, from: "go.mod" });
  if (files.has("pyproject.toml") || files.has("pytest.ini") || [...files].some((f) => /^tests?\/.*test_.*\.py$/.test(f))) out.push({ name: "test", command: "python -m pytest", from: "Python" });
  if (files.has("manage.py")) out.push({ name: "runserver", command: "python manage.py runserver", from: "Django" });
  if (files.has("docker-compose.yml") || files.has("compose.yaml") || files.has("compose.yml")) out.push({ name: "up", command: "docker compose up", from: "Docker" });
  return out.slice(0, 200);
}

/** The command that runs one file on its own, or null when there isn't an obvious one. */
export function runFileCommand(path: string, windows = false): string | null {
  const f = quote(path), py = windows ? "python" : "python3";
  const by: Record<string, string> = {
    py: `${py} ${f}`, js: `node ${f}`, mjs: `node ${f}`, cjs: `node ${f}`, ts: `npx tsx ${f}`, mts: `npx tsx ${f}`, tsx: `npx tsx ${f}`, go: `go run ${f}`, rb: `ruby ${f}`, php: `php ${f}`, sh: `bash ${f}`, bash: `bash ${f}`,
    ps1: `powershell -File ${f}`, lua: `lua ${f}`, pl: `perl ${f}`, r: `Rscript ${f}`, java: `java ${f}`, swift: `swift ${f}`, dart: `dart run ${f}`, kts: `kotlinc -script ${f}`, ex: `elixir ${f}`, exs: `elixir ${f}`, jl: `julia ${f}`,
    rs: windows ? "cargo run" : `rustc -o /tmp/saker-run ${f} && /tmp/saker-run`, c: `cc -o /tmp/saker-run ${f} && /tmp/saker-run`, cpp: `c++ -std=c++17 -o /tmp/saker-run ${f} && /tmp/saker-run`,
  };
  const ext = path.split(".").pop()?.toLowerCase() || "";
  return windows && ["c", "cpp"].includes(ext) ? null : by[ext] || null;
}
