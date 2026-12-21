"""What Saker Editor relies on: Git (in the cloud and in a folder on the person's computer), search and AI edits."""

import subprocess
import uuid

import pytest

from app.ai import adapters
from app.routers import ai
from app.services import bridge, gitops
from app.services import files as fs


@pytest.fixture(params=["cloud", "computer"])
def repo(request, tmp_path, monkeypatch):
    pid = uuid.uuid4()
    if request.param == "cloud":
        root = fs.project_root(pid)
    else:
        root = tmp_path / "my folder"
        root.mkdir()
        monkeypatch.setattr(bridge, "is_local", lambda _p: True)
        monkeypatch.setattr(bridge, "online_info", lambda _p: {"os": "linux x86_64"})

        def call(_pid, op, args, timeout=60):
            assert op == "exec"
            out = subprocess.run(["/bin/sh", "-c", args["command"]], cwd=root, capture_output=True, text=True)
            return {"exit_code": out.returncode, "stdout": out.stdout, "stderr": out.stderr}

        monkeypatch.setattr(bridge, "call", call)
    assert gitops.status(pid)["is_repo"] is False
    gitops.init_repo(pid)
    for k, v in (("user.email", "me@example.com"), ("user.name", "Me")):
        subprocess.run(["git", "config", k, v], cwd=root, check=True)
    (root / "a b.txt").write_text("one\n")
    (root / "naïve.py").write_text("x = 1\n")
    return pid, root


def test_stage_commit_change_discard_and_history(repo):
    pid, root = repo
    st = gitops.status(pid)
    assert set(st["untracked"]) == {"a b.txt", "naïve.py"} and not st["staged"]
    gitops.add(pid, ["a b.txt"])
    assert gitops.status(pid)["staged"] == ["a b.txt"]  # the name alone, ready to open or unstage
    gitops.unstage(pid, ["a b.txt"])
    assert gitops.status(pid)["staged"] == []
    gitops.commit(pid, "First \"quoted\" commit\n\n$HOME stays 'as is'", all_changes=True)
    assert gitops.status(pid)["clean"]
    assert gitops.log(pid)["commits"][0]["subject"] == 'First "quoted" commit'
    (root / "a b.txt").write_text("two\n")
    (root / "new.txt").write_text("n\n")
    assert gitops.file_at(pid, "a b.txt")["content"] == "one\n" and gitops.file_at(pid, "new.txt")["exists"] is False
    sha = gitops.log(pid)["commits"][0]["sha"]
    assert {f["path"] for f in gitops.commit_files(pid, sha)["files"]} == {"a b.txt", "naïve.py"}
    assert gitops.blame(pid, "naïve.py")["commits"][gitops.blame(pid, "naïve.py")["lines"][0]]["author"] == "Me"
    assert gitops.discard(pid, ["a b.txt", "new.txt"]) == {"ok": True, "restored": 1, "deleted": 1}
    assert (root / "a b.txt").read_text() == "one\n" and not (root / "new.txt").exists()


def test_discarding_one_file_in_a_new_folder_leaves_the_others(repo):
    pid, root = repo
    gitops.commit(pid, "start", all_changes=True)
    (root / "docs").mkdir()
    (root / "docs/a.md").write_text("a")
    (root / "docs/b.md").write_text("b")
    gitops.discard(pid, ["docs/a.md"])
    assert not (root / "docs/a.md").exists() and (root / "docs/b.md").exists()


def test_branches_stash_and_sync_with_a_remote(repo, tmp_path):
    pid, root = repo
    gitops.commit(pid, "start", all_changes=True)
    first = gitops.status(pid)["branch"]
    gitops.checkout(pid, "feature/x", create=True)
    assert gitops.branch_list(pid)["current"] == "feature/x" and first in gitops.branch_list(pid)["branches"]
    (root / "a b.txt").write_text("wip\n")
    gitops.stash(pid, "push")
    assert gitops.status(pid)["clean"]
    gitops.stash(pid, "pop")
    gitops.commit(pid, "wip", all_changes=True)
    with pytest.raises(Exception, match="no remote"):
        gitops.sync(pid, "push")
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "origin.git")], check=True)
    subprocess.run(["git", "remote", "add", "origin", str(tmp_path / "origin.git")], cwd=root, check=True)
    assert gitops.sync(pid, "push")["upstream"] == "origin/feature/x"
    (root / "a b.txt").write_text("more\n")
    gitops.commit(pid, "more", all_changes=True)
    assert gitops.status(pid)["ahead"] == 1
    with pytest.raises(Exception, match="branch name"):
        gitops.checkout(pid, "--orphan")


def test_paths_and_versions_cannot_escape(repo):
    pid, _ = repo
    for bad in ("../x", "a/../../x"):
        with pytest.raises(Exception):
            gitops.add(pid, [bad])
    with pytest.raises(Exception):
        gitops.file_at(pid, "a b.txt", "--output=/tmp/x")


def test_search_finds_every_match_and_replaces():
    pid = uuid.uuid4()
    fs.write_file(pid, "src/a.ts", "const user = 1; user;\nUser\nsuperuser\n")
    fs.write_file(pid, "docs/b.md", "user\n")
    find = lambda **k: fs.find_all(pid, k.pop("q", "user"), **k)["hits"]  # noqa: E731
    assert len(find()) == 5
    assert len(find(case=True, word=True)) == 3
    assert [h["path"] for h in find(include="*.md")] == ["docs/b.md"] and len(find(exclude="docs")) == 4
    hit = find(include="src", case=True)[1]
    assert (hit["line"], hit["col"], hit["snippet"][hit["at"]:hit["at"] + hit["length"]]) == (1, 17, "user")
    assert fs.replace_all(pid, ["src/a.ts"], r"(\w+)user", "$1-person", regex=True)["count"] == 1
    assert "super-person" in fs.read_file(pid, "src/a.ts")
    assert fs.replace_all(pid, ["docs/b.md"], "user", r"\1$1", word=True)["count"] == 1
    assert fs.read_file(pid, "docs/b.md") == "\\1$1\n"  # plain text stays plain
    for bad in ("(", "(a+)+$"):
        with pytest.raises(Exception):
            find(q=bad, regex=True)


def test_a_folder_with_files_is_deleted_only_when_asked(auth_client):
    pid = auth_client.post("/api/projects", json={"name": "Del"}).json()["id"]
    auth_client.put(f"/api/projects/{pid}/files/content", json={"path": "old/x.txt", "content": "x"})
    assert auth_client.delete(f"/api/projects/{pid}/files/content?path=old").status_code == 400
    assert auth_client.delete(f"/api/projects/{pid}/files/content?path=old&recursive=true").status_code == 200


@pytest.fixture()
def answers(monkeypatch):
    said = {}

    async def fake(model_id, messages, **_):
        said.update(model=model_id, messages=messages)
        return adapters.CompletionResult(text=said["text"], model_id=model_id, tokens_in=1000, tokens_out=100, provider="openai")

    monkeypatch.setattr(ai, "complete_with_fallback", fake)
    return said


def test_ai_edits_keep_indentation_hit_the_right_copy_and_count_toward_limits(auth_client, answers):
    pid = auth_client.post("/api/projects", json={"name": "Edit"}).json()["id"]
    code = "def a():\n    return 1\n\ndef b():\n    return 1\n"
    auth_client.put(f"/api/projects/{pid}/files/content", json={"path": "m.py", "content": code})
    before = auth_client.get("/api/billing/credits/transactions").json()
    answers["text"] = "```python\nreturn 2\n```"
    r = auth_client.post("/api/ai/inline-edit", json={"project_id": pid, "path": "m.py", "instruction": "two", "selection": "    return 1",
                                                      "start_line": 5, "end_line": 5, "model_id": "openai:gpt-6.2-sol", "apply": True}).json()
    assert r["after"] == "def a():\n    return 1\n\ndef b():\n    return 2\n"
    assert auth_client.get("/api/billing/credits/transactions").json() != before
    top = auth_client.post("/api/ai/inline-edit", json={"project_id": pid, "path": "m.py", "instruction": "x", "model_id": "anthropic:claude-fable-5-2"})
    assert top.status_code == 429  # the most expensive models stay on Max


def test_suggestions_use_a_light_model_and_keep_their_indentation(auth_client, answers):
    pid = auth_client.post("/api/projects", json={"name": "Tab"}).json()["id"]
    answers["text"] = "    return x\n"
    r = auth_client.post("/api/ai/inline-complete", json={"project_id": pid, "path": "m.py", "prefix": "def f(x):\n", "suffix": "",
                                                          "model_id": "anthropic:claude-opus-5-6"}).json()
    assert r["insert"] == "    return x"
    assert "opus" not in answers["model"] and "fable" not in answers["model"]


def test_agent_steps_have_room_for_a_whole_file():
    adapters.set_effort("low", agent=True)
    assert adapters._anthropic_limits()["max_tokens"] >= 32_000
    adapters.set_effort(None)
