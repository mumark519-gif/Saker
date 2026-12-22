// The language servers Saker Editor knows, best first. In a folder on this computer the person's own installed
// server is used; `install` is offered (in their terminal, where they see it) when there is none.
export type ServerSpec = { program: string; args?: string[] };
export type LanguageTools = { name: string; ids: string[]; servers: ServerSpec[]; install?: string; settings?: Record<string, unknown> };

export const LANGUAGE_TOOLS: LanguageTools[] = [
  { name: "TypeScript", ids: ["typescript", "javascript"], servers: [{ program: "typescript-language-server", args: ["--stdio"] }, { program: "vtsls", args: ["--stdio"] }], install: "npm install -g typescript typescript-language-server" },
  { name: "Python", ids: ["python"], servers: [{ program: "basedpyright-langserver", args: ["--stdio"] }, { program: "pyright-langserver", args: ["--stdio"] }, { program: "pylsp" }, { program: "jedi-language-server" }], install: "npm install -g pyright",
    settings: { python: { analysis: { autoSearchPaths: true, useLibraryCodeForTypes: true, diagnosticMode: "openFilesOnly" } } } },
  { name: "Go", ids: ["go"], servers: [{ program: "gopls" }], install: "go install golang.org/x/tools/gopls@latest" },
  { name: "Rust", ids: ["rust"], servers: [{ program: "rust-analyzer" }], install: "rustup component add rust-analyzer" },
  { name: "C and C++", ids: ["c", "cpp", "objective-c"], servers: [{ program: "clangd" }] },
  { name: "Java", ids: ["java"], servers: [{ program: "jdtls" }] },
  { name: "C#", ids: ["csharp"], servers: [{ program: "csharp-ls" }, { program: "OmniSharp", args: ["-lsp"] }], install: "dotnet tool install --global csharp-ls" },
  { name: "PHP", ids: ["php"], servers: [{ program: "intelephense", args: ["--stdio"] }, { program: "phpactor", args: ["language-server"] }], install: "npm install -g intelephense" },
  { name: "Ruby", ids: ["ruby"], servers: [{ program: "ruby-lsp" }, { program: "solargraph", args: ["stdio"] }], install: "gem install ruby-lsp" },
  { name: "Kotlin", ids: ["kotlin"], servers: [{ program: "kotlin-lsp", args: ["--stdio"] }, { program: "kotlin-language-server" }] },
  { name: "Swift", ids: ["swift"], servers: [{ program: "sourcekit-lsp" }] },
  { name: "Dart", ids: ["dart"], servers: [{ program: "dart", args: ["language-server"] }] },
  { name: "Lua", ids: ["lua"], servers: [{ program: "lua-language-server" }] },
  { name: "Elixir", ids: ["elixir"], servers: [{ program: "elixir-ls" }, { program: "expert" }] },
  { name: "Scala", ids: ["scala"], servers: [{ program: "metals" }] },
  { name: "Shell", ids: ["shell"], servers: [{ program: "bash-language-server", args: ["start"] }], install: "npm install -g bash-language-server" },
  { name: "Terraform", ids: ["hcl"], servers: [{ program: "terraform-ls", args: ["serve"] }] },
  { name: "YAML", ids: ["yaml"], servers: [{ program: "yaml-language-server", args: ["--stdio"] }], install: "npm install -g yaml-language-server" },
  { name: "Docker", ids: ["dockerfile"], servers: [{ program: "docker-langserver", args: ["--stdio"] }], install: "npm install -g dockerfile-language-server-nodejs" },
];

export const toolsFor = (languageId: string) => LANGUAGE_TOOLS.find((t) => t.ids.includes(languageId));
/** Languages the editor already understands without a server. */
export const BUILT_IN = new Set(["typescript", "javascript", "json", "css", "scss", "less", "html"]);
