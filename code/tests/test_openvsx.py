"""VS Code extensions from Open VSX: themes, snippets and file types carry over into Saker's editor."""

import io
import json
import zipfile

import pytest

from app.services import openvsx


def _vsix(files: dict[str, object]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for path, content in files.items():
            z.writestr(f"extension/{path}", content if isinstance(content, str) else json.dumps(content))
    return buf.getvalue()


def test_a_theme_extension_becomes_a_saker_theme():
    theme_base = """{
      // a comment, like real themes have
      "colors": { "editor.background": "#282a36", "sideBar.background": "#21222c", },
      "tokenColors": [{ "scope": "comment", "settings": { "foreground": "#6272a4", "fontStyle": "italic" } }],
    }"""
    theme = {"include": "./base.json", "colors": {"editor.foreground": "#f8f8f2", "button.background": "#bd93f9"},
             "tokenColors": [{"scope": ["keyword", "storage.type"], "settings": {"foreground": "#ff79c6"}},
                             {"scope": "string.quoted.double, string", "settings": {"foreground": "#f1fa8c"}}]}
    pkg = {"name": "dracula", "displayName": "Dracula Official", "publisher": "dracula-theme", "version": "2.25.1",
           "contributes": {"themes": [{"label": "Dracula", "uiTheme": "vs-dark", "path": "./themes/dracula.json"}]}}
    m = openvsx.manifest_from_vsix("dracula-theme.theme-dracula", _vsix({
        "package.json": pkg, "themes/dracula.json": theme, "themes/base.json": theme_base}))
    t = m["contributes"]["themes"][0]
    assert t["label"] == "Dracula" and t["type"] == "dark"
    assert t["cssVariables"]["--ide-editor"] == "#282a36" and t["cssVariables"]["--accent"] == "#bd93f9"
    rules = {r["token"]: r for r in t["editor"]["rules"]}
    assert rules["comment"]["foreground"] == "6272a4" and rules["comment"]["fontStyle"] == "italic"
    assert rules["keyword"]["foreground"] == "ff79c6" and rules["string"]["foreground"] == "f1fa8c"
    assert m["category"] == "Themes" and m["source"] == "open-vsx"


def test_snippets_and_file_types_carry_over():
    pkg = {"name": "es7", "publisher": "dsznajder", "main": "./out/extension.js", "contributes": {
        "snippets": [{"language": "typescriptreact", "path": "./snippets/ts.json"}],
        "languages": [{"id": "mdx", "extensions": [".mdx"], "aliases": ["MDX"]}]}}
    snippets = {"reactFunctionalComponent": {"prefix": ["rfc", "rafce"], "body": ["export default function $1() {", "  return <div />", "}"],
                                              "description": "Function component"}}
    m = openvsx.manifest_from_vsix("dsznajder.es7", _vsix({"package.json": pkg, "snippets/ts.json": snippets}))
    group = m["contributes"]["snippets"][0]
    assert group["languages"] == ["typescriptreact", "typescript"]
    assert [i["prefix"] for i in group["items"]] == ["rfc", "rafce"]
    assert "return <div />" in group["items"][0]["body"]
    assert m["contributes"]["languages"][0]["extensions"] == [".mdx"]
    assert m["partial"] is True  # its own code doesn't run here, but the snippets do


def test_code_only_extensions_are_refused_plainly():
    with pytest.raises(openvsx.OpenVsxError, match="only works inside VS Code"):
        openvsx.manifest_from_vsix("ms-python.python", _vsix({"package.json": {"name": "python", "main": "./out/x.js", "contributes": {"commands": []}}}))


def test_paths_never_leave_the_package():
    v = openvsx.Vsix(_vsix({"package.json": {}}))
    assert v.read("../../etc/passwd") is None


def test_extension_names_are_checked():
    with pytest.raises(openvsx.OpenVsxError):
        openvsx.install("u", "../evil")
