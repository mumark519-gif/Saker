from __future__ import annotations

import base64
import os
import re
import shlex
import shutil
import subprocess
import uuid
from typing import Any

from fastapi import HTTPException

from app.services.files import project_root


def _git_bin() -> str:
    path = shutil.which("git")
    if not path:
        raise HTTPException(status_code=503, detail="git executable not found on server")
    return path


def _local(project_id: uuid.UUID) -> bool:
    from app.services import bridge

    return bridge.is_local(project_id)


def _powershell(args: list[str], stdin: str | None) -> str:
    """One git call for Windows. Encoded, so it reads the same from PowerShell and from cmd, with nothing to escape."""
    quoted = " ".join("'" + a.replace("'", "''") + "'" for a in args)
    script = "[Console]::OutputEncoding=$OutputEncoding=[Text.UTF8Encoding]::new($false);$ProgressPreference='SilentlyContinue';"
    if stdin is not None:
        blob = base64.b64encode(stdin.encode()).decode()
        script += f"[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{blob}')) | "
    script += f"& git {quoted};exit $LASTEXITCODE"
    return "powershell.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand " + base64.b64encode(script.encode("utf-16-le")).decode()


def _run_on_computer(project_id: uuid.UUID, args: list[str], stdin: str | None, timeout: int) -> subprocess.CompletedProcess[str]:
    """Git in a folder on the person's own computer, with their own git, name and sign-in."""
    from app.services import bridge

    info = bridge.online_info(project_id) or {}
    if str(info.get("os") or "").lower().startswith("win"):
        command = _powershell(args, stdin)
    else:
        # -c core.quotePath=false etc. are in args already; every argument is quoted for the shell.
        command = "GIT_TERMINAL_PROMPT=0 git " + shlex.join(args)
        if stdin is not None:
            command = f"printf %s {shlex.quote(stdin)} | {command}"
    out = bridge.call(project_id, "exec", {"command": command, "timeout": timeout}, timeout=timeout + 5) or {}
    code = int(out.get("exit_code", -1))
    err = str(out.get("stderr") or "")
    if code == 127 or "not recognized" in err or "CommandNotFoundException" in err:
        raise HTTPException(status_code=503, detail="Git isn't installed on your computer. Get it from git-scm.com, then try again.")
    return subprocess.CompletedProcess(args, code, str(out.get("stdout") or ""), err)


def _run(project_id: uuid.UUID, args: list[str], *, check: bool = False, stdin: str | None = None,
         timeout: int = 60) -> subprocess.CompletedProcess[str]:
    args = ["-c", "core.quotePath=false", *args]
    if _local(project_id):
        proc = _run_on_computer(project_id, args, stdin, timeout)
    else:
        proc = subprocess.run(
            [_git_bin(), *args],
            cwd=project_root(project_id),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            input=stdin,
            env=_env(),
        )
    if check and proc.returncode != 0:
        raise HTTPException(status_code=400, detail=_plain(proc.stderr or proc.stdout))
    return proc


def _plain(err: str) -> str:
    """Git's own message without its prefixes, or a plain sentence for the common ones."""
    low = (err or "").lower()
    if "please tell me who you are" in low or "unable to auto-detect email" in low:
        return "Git doesn't know your name yet. In a terminal, run: git config --global user.name \"Your name\" and git config --global user.email you@example.com"
    if "nothing to commit" in low or "no changes added" in low:
        return "There's nothing to commit."
    if "non-fast-forward" in low or "fetch first" in low or "behind" in low and "push" in low:
        return "The remote has newer commits. Pull first, then push."
    if "could not read username" in low or "authentication failed" in low or "permission denied" in low or "terminal prompts disabled" in low:
        return "Git couldn't sign in to the remote. Sign in with Git in a terminal once, then try again."
    if "no upstream" in low or "no tracking information" in low:
        return "This branch isn't on the remote yet. Publish it first."
    if "conflict" in low:
        return "Some files have conflicts. Open them to choose what to keep, then commit."
    if "would be overwritten" in low:
        return "You have changes that would be lost. Commit or stash them first."
    text = re.sub(r"^(fatal|error|hint): ", "", (err or "").strip(), flags=re.M)
    return text[:600] or "Git couldn't do that."


def is_repo(project_id: uuid.UUID) -> bool:
    if _local(project_id):
        return _run(project_id, ["rev-parse", "--is-inside-work-tree"]).returncode == 0
    return (project_root(project_id) / ".git").exists()


def _need_repo(project_id: uuid.UUID) -> None:
    # On the person's computer each check is a round trip, and git says so itself when it isn't a repository.
    if not _local(project_id) and not is_repo(project_id):
        raise HTTPException(status_code=400, detail="This project isn't a Git repository yet.")


def _safe_paths(paths: list[str]) -> list[str]:
    from app.services.files import _clean

    return [_clean(p.rstrip("/")) for p in paths[:2000]]


def init_repo(project_id: uuid.UUID) -> dict[str, Any]:
    if is_repo(project_id):
        return {"ok": True, "initialized": False, "note": "already a git repository"}
    _run(project_id, ["init"], check=True)
    if not _local(project_id):  # on their own computer, commits carry their own name
        _run(project_id, ["config", "user.email", "saker@local"], check=False)
        _run(project_id, ["config", "user.name", "Saker Code"], check=False)
    return {"ok": True, "initialized": True}


NOT_A_REPO = {"is_repo": False, "branch": None, "staged": [], "unstaged": [], "untracked": [], "conflicts": [],
              "changes": [], "upstream": None, "ahead": 0, "behind": 0, "remote": False, "clean": True}
_CONFLICT = {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}


def status(project_id: uuid.UUID) -> dict[str, Any]:
    if not _local(project_id) and not is_repo(project_id):
        return dict(NOT_A_REPO)
    # One call: branch, what's ahead and behind, and every changed file. -z keeps odd file names whole.
    proc = _run(project_id, ["status", "--porcelain=v1", "-z", "--branch"])
    if proc.returncode != 0:
        if "not a git repository" in (proc.stderr or "").lower():
            return dict(NOT_A_REPO)
        raise HTTPException(status_code=400, detail=_plain(proc.stderr))
    parts = proc.stdout.split("\0")
    branch, upstream, ahead, behind = "HEAD", None, 0, 0
    staged: list[str] = []
    unstaged: list[str] = []
    untracked: list[str] = []
    conflicts: list[str] = []
    changes: list[dict[str, Any]] = []
    i = 0
    while i < len(parts):
        line = parts[i].lstrip("\r\n")
        i += 1
        if line.startswith("## "):
            head = line[3:]
            for prefix in ("No commits yet on ", "Initial commit on "):
                head = head.removeprefix(prefix)
            m = re.match(r"(.+?)(?:\.\.\.(\S+))?(?: \[(.+)\])?$", head)
            if m:
                branch, upstream = m.group(1), m.group(2)
                for bit in (m.group(3) or "").split(", "):
                    if bit.startswith("ahead "):
                        ahead = int(bit[6:])
                    elif bit.startswith("behind "):
                        behind = int(bit[7:])
            if branch.startswith("HEAD (no branch"):
                branch = "HEAD"
            continue
        if len(line) < 4:
            continue
        x, y, path = line[0], line[1], line[3:]
        old = None
        if x in "RC" or y in "RC":
            old = parts[i] if i < len(parts) else None
            i += 1
        if x == "?":
            untracked.append(path)
            changes.append({"path": path, "status": "U", "staged": False})
        elif x + y in _CONFLICT:
            conflicts.append(path)
            changes.append({"path": path, "status": "!", "staged": False})
        else:
            if x != " ":
                staged.append(path)
                changes.append({"path": path, "status": x, "staged": True, **({"from": old} if old else {})})
            if y != " ":
                unstaged.append(path)
                changes.append({"path": path, "status": y, "staged": False})
    remote = bool(upstream) or bool(_run(project_id, ["remote"]).stdout.strip())
    return {
        "is_repo": True, "branch": branch, "staged": staged, "unstaged": unstaged, "untracked": untracked,
        "conflicts": conflicts, "changes": changes, "upstream": upstream, "ahead": ahead, "behind": behind,
        "remote": remote, "clean": not changes,
    }


def diff(project_id: uuid.UUID, *, staged: bool = False, path: str | None = None) -> dict[str, Any]:
    _need_repo(project_id)
    args = ["diff", "--staged"] if staged else ["diff"]
    if path:
        args.extend(["--", path])
    proc = _run(project_id, args)
    return {"diff": proc.stdout[:100_000], "staged": staged, "path": path}


def add(project_id: uuid.UUID, paths: list[str] | None = None) -> dict[str, Any]:
    _need_repo(project_id)
    _run(project_id, ["add", "-A", "--", *(_safe_paths(paths) if paths else ["."])], check=True)
    return {"ok": True, "paths": paths or ["."]}


def unstage(project_id: uuid.UUID, paths: list[str] | None = None) -> dict[str, Any]:
    _need_repo(project_id)
    names = _safe_paths(paths) if paths else ["."]
    if _run(project_id, ["rev-parse", "--verify", "-q", "HEAD"]).returncode != 0:  # nothing committed yet
        _run(project_id, ["rm", "-r", "-q", "--cached", "--", *names], check=True)
    else:
        _run(project_id, ["reset", "-q", "HEAD", "--", *names], check=True)
    return {"ok": True}


def discard(project_id: uuid.UUID, paths: list[str]) -> dict[str, Any]:
    """Put files back to how they were staged (or committed); new files are deleted. The person confirms first."""
    _need_repo(project_id)
    names = _safe_paths(paths)
    if not names:
        raise HTTPException(status_code=400, detail="Choose which files to discard.")
    # Git lists a new folder as one entry ("docs/"), so the files inside it are matched by that entry too.
    new = {p.rstrip("/") for p in status(project_id)["untracked"]}
    fresh = [n for n in names if n in new or any(n.startswith(f"{u}/") for u in new)]
    tracked = [n for n in names if n not in fresh]
    if tracked:
        _run(project_id, ["checkout", "-q", "--", *tracked], check=True)
    if fresh:
        _run(project_id, ["clean", "-f", "-d", "-q", "--", *fresh], check=True)
    return {"ok": True, "restored": len(tracked), "deleted": len(fresh)}


def commit(project_id: uuid.UUID, message: str, *, all_changes: bool = False, amend: bool = False) -> dict[str, Any]:
    if not message.strip():
        raise HTTPException(status_code=400, detail="Write a commit message first.")
    _need_repo(project_id)
    if all_changes:
        _run(project_id, ["add", "-A"], check=True)
    _run(project_id, ["commit", *(["--amend"] if amend else []), "-F", "-"], stdin=message.strip() + "\n", check=True, timeout=120)
    sha = _run(project_id, ["rev-parse", "HEAD"]).stdout.strip()
    return {"ok": True, "sha": sha, "message": message.strip()}


def file_at(project_id: uuid.UUID, path: str, ref: str = "HEAD") -> dict[str, Any]:
    """A file as it was committed (``HEAD`` or a commit) or as it's staged (``INDEX``). Missing means it's new."""
    _need_repo(project_id)
    name = _safe_paths([path])[0]
    if ref != "INDEX" and not re.fullmatch(r"HEAD|[0-9a-f]{4,40}\^?", ref):
        raise HTTPException(status_code=400, detail="Unknown version.")
    # "./" makes the path relative to this folder, also when the repository starts further up.
    proc = _run(project_id, ["show", f"{'' if ref == 'INDEX' else ref}:./{name}"])
    return {"path": name, "ref": ref, "exists": proc.returncode == 0,
            "content": proc.stdout[:2_000_000] if proc.returncode == 0 else ""}


def log(project_id: uuid.UUID, limit: int = 20, path: str | None = None) -> dict[str, Any]:
    if not _local(project_id) and not is_repo(project_id):
        return {"commits": []}
    args = ["log", f"-{max(1, min(limit, 100))}", "--pretty=format:%H%x1f%an%x1f%ar%x1f%s"]
    if path:
        args += ["--follow", "--", _safe_paths([path])[0]]
    commits = []
    for line in _run(project_id, args).stdout.splitlines():
        parts = line.split("\x1f", 3)
        if len(parts) == 4:
            commits.append({"sha": parts[0], "author": parts[1], "when": parts[2], "subject": parts[3]})
    return {"commits": commits}


def commit_files(project_id: uuid.UUID, sha: str) -> dict[str, Any]:
    """The files one commit changed."""
    _need_repo(project_id)
    if not re.fullmatch(r"[0-9a-f]{4,40}", sha):
        raise HTTPException(status_code=400, detail="Unknown commit.")
    out = _run(project_id, ["show", "--name-status", "--no-renames", "--relative", "--pretty=format:", sha], check=True).stdout
    files = [{"status": bits[0][:1], "path": bits[1]} for bits in (row.split("\t", 1) for row in out.splitlines()) if len(bits) == 2]
    return {"sha": sha, "files": files[:500]}


def blame(project_id: uuid.UUID, path: str) -> dict[str, Any]:
    """Who last changed each line: one entry per line, pointing into ``commits``."""
    _need_repo(project_id)
    proc = _run(project_id, ["blame", "--line-porcelain", "--", _safe_paths([path])[0]])
    if proc.returncode != 0:  # not committed yet
        return {"lines": [], "commits": {}}
    lines: list[str] = []
    commits: dict[str, dict[str, Any]] = {}
    sha = ""
    for row in proc.stdout.splitlines():
        if row.startswith("\t"):
            lines.append(sha[:10])
        elif re.match(r"^[0-9a-f]{40} \d+ \d+", row):
            sha = row[:40]
            commits.setdefault(sha[:10], {"sha": sha})
        elif row.startswith("author "):
            commits[sha[:10]]["author"] = row[7:]
        elif row.startswith("author-time "):
            commits[sha[:10]]["time"] = int(row[12:])
        elif row.startswith("summary "):
            commits[sha[:10]]["subject"] = row[8:]
    return {"lines": lines, "commits": commits}


def branch_list(project_id: uuid.UUID) -> dict[str, Any]:
    if not _local(project_id) and not is_repo(project_id):
        return {"branches": [], "remote": [], "current": None}
    out = _run(project_id, ["for-each-ref", "--sort=-committerdate", "--format=%(HEAD)%1f%(refname)", "refs/heads", "refs/remotes"]).stdout
    names: list[str] = []
    remote: list[str] = []
    current = None
    for row in out.splitlines():
        mark, _, ref = row.partition("\x1f")
        if ref.startswith("refs/heads/"):
            names.append(ref[11:])
            if mark == "*":
                current = ref[11:]
        elif ref.startswith("refs/remotes/") and not ref.endswith("/HEAD"):
            remote.append(ref[13:])
    known = set(names)
    return {"branches": names, "remote": [r for r in remote if r.split("/", 1)[-1] not in known][:200], "current": current}


def checkout(project_id: uuid.UUID, branch: str, *, create: bool = False) -> dict[str, Any]:
    _need_repo(project_id)
    name = valid_branch(branch)
    if not name:
        raise HTTPException(status_code=400, detail="Enter a branch name.")
    _run(project_id, ["checkout", "-q", *(["-b"] if create else []), name], check=True)
    return {"ok": True, "branch": name}


def stash(project_id: uuid.UUID, action: str) -> dict[str, Any]:
    _need_repo(project_id)
    args = {"push": ["stash", "push", "-u", "-m", "Saved from Saker Editor"], "pop": ["stash", "pop"]}.get(action)
    if not args:
        raise HTTPException(status_code=400, detail="Unknown action.")
    proc = _run(project_id, args)
    if proc.returncode != 0:
        if "no stash" in (proc.stderr or "").lower():
            raise HTTPException(status_code=400, detail="There's nothing stashed.")
        raise HTTPException(status_code=400, detail=_plain(proc.stderr or proc.stdout))
    return {"ok": True}


def sync(project_id: uuid.UUID, action: str, token: str | None = None) -> dict[str, Any]:
    """Fetch, pull or push. On the person's computer Git signs in as them; here the GitHub connection does."""
    _need_repo(project_id)
    auth = [] if _local(project_id) else _auth_args(token)
    st = status(project_id)
    if action == "fetch":
        _run(project_id, [*auth, "fetch", "--prune"], check=True, timeout=180)
    elif action == "pull":
        _run(project_id, [*auth, "pull", "--ff" if st["clean"] else "--ff-only"], check=True, timeout=180)
    elif action == "push":
        if st["branch"] == "HEAD":
            raise HTTPException(status_code=400, detail="Switch to a branch before you push.")
        if not st["remote"]:
            raise HTTPException(status_code=400, detail="This repository has no remote yet. Add one, or create a repository on GitHub first.")
        _run(project_id, [*auth, "push", *([] if st["upstream"] else ["-u", "origin", st["branch"]])], check=True, timeout=180)
    else:
        raise HTTPException(status_code=400, detail="Unknown action.")
    return {"ok": True, **{k: status(project_id)[k] for k in ("ahead", "behind", "branch", "upstream")}}


# ---------- Clone from GitHub and publish changes back as a pull request ----------

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
_BRANCH_RE = re.compile(r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}$")


def parse_github_repo(value: str) -> str:
    """Accept owner/repo, https://github.com/owner/repo(.git), or git@github.com:owner/repo.git → 'owner/repo'."""
    v = (value or "").strip().rstrip("/")
    for prefix in ("https://github.com/", "http://github.com/", "github.com/", "git@github.com:", "https://www.github.com/"):
        if v.lower().startswith(prefix):
            v = v[len(prefix):]
            break
    if v.endswith(".git"):
        v = v[:-4]
    v = "/".join(v.split("/")[:2])
    if not _REPO_RE.match(v) or any(part in {".", ".."} or part.startswith(".") for part in v.split("/")):
        raise HTTPException(status_code=400, detail="Enter a GitHub repository like owner/name or its github.com link.")
    return v


def valid_branch(name: str | None) -> str | None:
    if name is None or name == "":
        return None
    if not _BRANCH_RE.match(name) or name.endswith((".", "/", ".lock")):
        raise HTTPException(status_code=400, detail="That branch name isn't valid.")
    return name


def _auth_args(token: str | None) -> list[str]:
    """Pass the token for this one command only, so it is never written into .git/config."""
    if not token:
        return []
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}"]


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def clone(project_id: uuid.UUID, repo: str, branch: str | None, token: str | None, *, depth: int = 50) -> dict[str, Any]:
    """Clone a GitHub repo into the project's (empty) workspace."""
    root = project_root(project_id)
    if any(root.iterdir()):
        shutil.rmtree(root)
        root.mkdir(parents=True, exist_ok=True)
    args = [_git_bin(), *_auth_args(token), "clone", "--depth", str(depth), "--no-tags"]
    if branch:
        args += ["--branch", branch, "--single-branch"]
    args += [f"https://github.com/{repo}.git", "."]
    try:
        proc = subprocess.run(args, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=300, env=_env())
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=504, detail="Cloning took too long. Try a smaller repository.") from exc
    if proc.returncode != 0:
        err = (proc.stderr or "").lower()
        if "not found" in err or "could not read" in err or "authentication" in err or "403" in err:
            raise HTTPException(
                status_code=404,
                detail="Couldn't open that repository. Check the name, or connect GitHub to clone private repos.",
            )
        if "remote branch" in err:
            raise HTTPException(status_code=400, detail="That branch doesn't exist in the repository.")
        raise HTTPException(status_code=400, detail="Couldn't clone the repository. Please try again.")
    _run(project_id, ["config", "user.email", "agent@saker.llc"])
    _run(project_id, ["config", "user.name", "Saker"])
    current = _run(project_id, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() or (branch or "main")
    files = int(_run(project_id, ["ls-files", "-z"]).stdout.count("\0"))
    return {"branch": current, "files": files}


def publish(
    project_id: uuid.UUID, *, branch: str, message: str, token: str
) -> dict[str, Any]:
    """Put all current changes on a new branch, commit them and push to GitHub."""
    if not is_repo(project_id):
        raise HTTPException(status_code=400, detail="This project isn't a git repository.")
    branch = valid_branch(branch) or branch
    if not _run(project_id, ["status", "--porcelain"]).stdout.strip():
        raise HTTPException(status_code=400, detail="There are no changes to publish yet.")
    _run(project_id, ["checkout", "-B", branch], check=True)
    _run(project_id, ["add", "-A"], check=True)
    proc = _run(project_id, ["commit", "-m", message.strip() or "Changes from Saker"])
    if proc.returncode != 0:
        raise HTTPException(status_code=400, detail="Couldn't commit the changes.")
    sha = _run(project_id, ["rev-parse", "HEAD"]).stdout.strip()
    push = subprocess.run(
        [_git_bin(), *_auth_args(token), "push", "origin", f"HEAD:refs/heads/{branch}"],
        cwd=project_root(project_id), capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=180, env=_env(),
    )
    if push.returncode != 0:
        err = (push.stderr or "").lower()
        if "403" in err or "permission" in err or "denied" in err:
            raise HTTPException(status_code=403, detail="GitHub didn't allow the push. Check that you can write to this repository.")
        raise HTTPException(status_code=400, detail="Couldn't push the branch to GitHub.")
    # Stay on the branch: follow-up changes go to the same pull request.
    return {"branch": branch, "sha": sha}


def switch_branch(project_id: uuid.UUID, branch: str, token: str | None) -> None:
    """Fetch a branch from GitHub and check it out. Uncommitted changes would be lost, so refuse then."""
    if _run(project_id, ["status", "--porcelain"]).stdout.strip():
        raise HTTPException(status_code=409, detail="There are changes that aren't in a pull request yet. Open one first, or undo them.")
    proc = subprocess.run(
        [_git_bin(), *_auth_args(token), "fetch", "--depth", "50", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}"],
        cwd=project_root(project_id), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, env=_env(),
    )
    if proc.returncode != 0:
        raise HTTPException(status_code=404, detail="That branch doesn't exist on GitHub.")
    _run(project_id, ["checkout", "-B", branch, f"origin/{branch}"], check=True)
