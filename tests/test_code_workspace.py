import io
import zipfile
from types import SimpleNamespace

import pytest
from billing_support import grant_paid_code
from fastapi import HTTPException
from test_finance_api import _auth

from app.models import AuditLogRecord, CodeFile
from app.services import code_execution
from app.services.code_execution import MAX_OUTPUT, _safe_output, _safe_output_with_flag


def _project(client, headers):
    grant_paid_code(client, headers)
    response = client.post("/projects", headers=headers, json={"name": "Code test", "description": ""})
    assert response.status_code in {200, 201}, response.text
    return response.json()["id"]


def _github_zip(path: str = "falcon-repo-abcd/src/main.py", content: str = "print('from github')\n") -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr(path, content)
    return output.getvalue()


@pytest.mark.parametrize("enabled", [False, True])
def test_workspace_execution_configuration_is_not_runtime_verification(client, monkeypatch, enabled):
    from app.services import code_workspace

    monkeypatch.setattr(code_workspace, "settings", SimpleNamespace(
        code_execution_enabled=enabled, code_execution_backend="docker",
    ))
    _, headers = _auth(client)
    project = _project(client, headers)
    response = client.get(f"/code/projects/{project}/workspace", headers=headers)
    assert response.status_code == 200, response.text
    capabilities = response.json()["capabilities"]
    assert capabilities["terminal"] is enabled
    assert capabilities["execution_status"] == ("configured_not_verified" if enabled else "disabled")
    assert capabilities["execution_backend"] == "docker"
    assert capabilities["production_commands"] == "python,python3,pytest"
    assert capabilities["production_network"] is False


def test_github_repository_import_is_owned_reviewable_and_bounded(client, monkeypatch):
    class FakeGitHubClient:
        def __init__(self, **kwargs):
            assert kwargs.get("token") == "github-test-token"

        def get_authenticated_user(self):
            return {"login": "tester", "id": 8}

        def download_repository_archive(self, repository, ref, max_bytes):
            assert (repository, ref) == ("falcon/repo", "main")
            assert max_bytes == 10_000_000
            return _github_zip()

    monkeypatch.setattr("app.services.connector_service.GitHubClient", FakeGitHubClient)
    _, owner = _auth(client)
    project = _project(client, owner)
    connected = client.post("/api/v1/connectors/github/connect", headers=owner, json={"access_token": "github-test-token"})
    assert connected.status_code == 200, connected.text
    response = client.post(f"/api/v1/code/projects/{project}/import/github", headers=owner,
                           json={"repository": "falcon/repo", "ref": "main"})
    assert response.status_code == 200, response.text
    proposal = response.json()
    assert proposal["status"] == "pending"
    assert proposal["changes"][0]["path"] == "src/main.py"
    assert client.get(f"/code/projects/{project}/file", headers=owner,
                      params={"path": "src/main.py"}).status_code == 404
    _, stranger = _auth(client)
    assert client.post(f"/code/projects/{project}/import/github", headers=stranger,
                       json={"repository": "falcon/repo"}).status_code == 404
    accepted = client.post(f"/code/projects/{project}/proposals/{proposal['id']}/accept", headers=owner,
                           json={"expected_revision": 0})
    assert accepted.status_code == 200, accepted.text
    assert client.get(f"/code/projects/{project}/file", headers=owner,
                      params={"path": "src/main.py"}).json()["content"] == "print('from github')\n"


def test_github_import_rejects_traversal_and_unverified_connection(client, monkeypatch):
    _, owner = _auth(client)
    project = _project(client, owner)
    assert client.post(f"/code/projects/{project}/import/github", headers=owner,
                       json={"repository": "falcon/repo"}).status_code == 404

    class FakeGitHubClient:
        def __init__(self, **kwargs):
            pass

        def get_authenticated_user(self):
            return {"login": "tester"}

        def download_repository_archive(self, repository, ref, max_bytes):
            return _github_zip("falcon-repo-abcd/../../escape.py")

    monkeypatch.setattr("app.services.connector_service.GitHubClient", FakeGitHubClient)
    assert client.post("/api/v1/connectors/github/connect", headers=owner,
                       json={"access_token": "github-test-token"}).status_code == 200
    rejected = client.post(f"/code/projects/{project}/import/github", headers=owner,
                           json={"repository": "falcon/repo"})
    assert rejected.status_code == 422
    assert client.get(f"/code/projects/{project}/proposals", headers=owner).json() == []


def test_code_execution_output_redacts_credentials():
    output = _safe_output("failure token=" + "sk-" + "a" * 30)
    assert "sk-" not in output
    assert "[REDACTED]" in output
    bounded, truncated = _safe_output_with_flag("x" * (MAX_OUTPUT + 1))
    assert truncated is True
    assert len(bounded) == MAX_OUTPUT


def test_unchanged_content_rename_has_explicit_review_evidence():
    from app.services.code_workspace import _prepare, file_digest

    content = "print('unchanged')\n"
    source = SimpleNamespace(path="src/main.py", content=content, sha256=file_digest(content))
    change = _prepare({"src/main.py": source}, [
        {"operation": "rename", "path": "src/main.py", "new_path": "src/renamed.py"},
    ])[0]
    assert change["diff"] == "rename from src/main.py\nrename to src/renamed.py\n"
    assert change["before_sha256"] == change["after_sha256"] == file_digest(content)
    assert change["added_lines"] == change["removed_lines"] == 0


@pytest.mark.parametrize("before,after", [("old", "new"), ("--old", "++new"), ("--old\n", "++new\n")])
def test_source_diff_preserves_line_boundaries_and_exact_counts(before, after):
    from app.services.code_workspace import _prepare, file_digest

    source = SimpleNamespace(path="main.py", content=before, sha256=file_digest(before))
    change = _prepare({"main.py": source}, [{"operation": "edit", "path": "main.py", "content": after}])[0]
    assert change["added_lines"] == change["removed_lines"] == 1
    assert f"-{before.rstrip(chr(10))}\n" in change["diff"]
    assert f"+{after.rstrip(chr(10))}\n" in change["diff"]
    assert change["diff"].count("\\ No newline at end of file") == (0 if before.endswith("\n") else 2)
    assert change["before_sha256"] == file_digest(before)
    assert change["after_sha256"] == file_digest(after)


def test_code_execution_is_fail_closed_without_isolated_worker(monkeypatch):
    monkeypatch.setattr(code_execution, "settings", SimpleNamespace(code_execution_enabled=False))
    with pytest.raises(HTTPException) as error:
        code_execution.execute_workspace_command(None, "project", "user", ["python", "check.py"])
    assert error.value.status_code == 503


def test_code_workspace_proposal_review_and_revision(client):
    _, headers = _auth(client)
    project = _project(client, headers)
    assert client.get(f"/code/projects/{project}/workspace", headers=headers).json()["revision"] == 0
    proposal = client.post(f"/code/projects/{project}/proposals", headers=headers, json={
        "title": "Add entry point", "base_revision": 0,
        "changes": [{"operation": "create", "path": "src/main.py", "content": "print('ok')\n"}],
    })
    assert proposal.status_code == 200, proposal.text
    body = proposal.json()
    assert body["status"] == "pending" and "diff" in body["changes"][0]
    accepted = client.post(f"/code/projects/{project}/proposals/{body['id']}/accept", headers=headers, json={"expected_revision": 0})
    assert accepted.status_code == 200, accepted.text
    assert client.get(f"/code/projects/{project}/file", headers=headers, params={"path": "src/main.py"}).json()["content"] == "print('ok')\n"
    assert client.get(f"/code/projects/{project}/search", headers=headers, params={"q": "print"}).json()["matches"]
    assert client.get(f"/code/projects/{project}/tree", headers=headers).json()["revision"] == 1


@pytest.mark.parametrize("operation", ["rename", "delete"])
def test_code_file_operations_require_owned_review_and_preserve_revision(client, operation):
    _, owner = _auth(client)
    project = _project(client, owner)
    root = f"/code/projects/{project}"
    source = "print('preserved source')\n"

    def proposal(revision, change):
        response = client.post(f"{root}/proposals", headers=owner, json={
            "title": "Review file operation", "base_revision": revision, "changes": [change],
        })
        assert response.status_code == 200, response.text
        return response.json()

    def read(path):
        return client.get(f"{root}/file", headers=owner, params={"path": path})

    created = proposal(0, {"operation": "create", "path": "src/main.py", "content": source})
    assert client.post(f"{root}/proposals/{created['id']}/accept", headers=owner,
                       json={"expected_revision": 0}).status_code == 200
    change = {"operation": operation, "path": "src/main.py"}
    if operation == "rename":
        change["new_path"] = "src/renamed.py"
    pending = proposal(1, change)
    assert pending["status"] == "pending"
    assert read("src/main.py").json()["content"] == source
    assert read("src/renamed.py").status_code == 404
    # A saved proposal is retrievable, but neither visible nor decidable by another owner.
    assert client.get(f"{root}/proposals/{pending['id']}", headers=owner).json()["changes"] == pending["changes"]
    _, stranger = _auth(client)
    for action in ("accept", "reject"):
        assert client.post(f"{root}/proposals/{pending['id']}/{action}", headers=stranger,
                           json={"expected_revision": 1}).status_code == 404
    assert client.post(f"{root}/proposals/{pending['id']}/reject", headers=owner).status_code == 200
    assert read("src/main.py").json()["content"] == source
    assert client.get(f"{root}/workspace", headers=owner).json()["revision"] == 1
    assert client.post(f"{root}/proposals/{pending['id']}/accept", headers=owner,
                       json={"expected_revision": 1}).status_code == 409

    stale = proposal(1, change)
    edited = proposal(1, {"operation": "edit", "path": "src/main.py", "content": source + "# newer\n"})
    assert client.post(f"{root}/proposals/{edited['id']}/accept", headers=owner,
                       json={"expected_revision": 1}).status_code == 200
    assert client.post(f"{root}/proposals/{stale['id']}/accept", headers=owner,
                       json={"expected_revision": 1}).status_code == 409
    assert read("src/main.py").json()["content"] == source + "# newer\n"
    current = proposal(2, change)
    assert client.post(f"{root}/proposals/{current['id']}/accept", headers=owner,
                       json={"expected_revision": 1}).status_code == 409
    assert client.post(f"{root}/proposals/{current['id']}/accept", headers=owner,
                       json={"expected_revision": 2}).status_code == 200
    assert read("src/main.py").status_code == 404
    destination = read("src/renamed.py")
    if operation == "rename":
        assert destination.json()["content"] == source + "# newer\n"
    else:
        assert destination.status_code == 404
    assert client.get(f"{root}/workspace", headers=owner).json()["revision"] == 3
    assert client.post(f"{root}/proposals/{current['id']}/accept", headers=owner,
                       json={"expected_revision": 2}).status_code == 409


@pytest.mark.parametrize("operation", ["edit", "rename", "delete"])
def test_code_acceptance_rehashes_current_source_before_mutation(client, db_session, operation):
    _, owner = _auth(client)
    project = _project(client, owner)
    root = f"/code/projects/{project}"
    created = client.post(f"{root}/proposals", headers=owner, json={
        "title": "Initial source", "base_revision": 0,
        "changes": [{"operation": "create", "path": "main.py", "content": "original\n"}],
    }).json()
    assert client.post(f"{root}/proposals/{created['id']}/accept", headers=owner,
                       json={"expected_revision": 0}).status_code == 200
    change = {"operation": operation, "path": "main.py"}
    if operation == "edit":
        change["content"] = "reviewed replacement\n"
    elif operation == "rename":
        change["new_path"] = "moved.py"
    response = client.post(f"{root}/proposals", headers=owner, json={
        "title": "Reviewed source", "base_revision": 1, "changes": [change],
    })
    assert response.status_code == 200, response.text
    proposal_id = response.json()["id"]
    # Simulate inconsistent persisted source: neither cached digest nor revision changes.
    source = db_session.query(CodeFile).filter_by(project_id=project, path="main.py").one()
    cached_digest = source.sha256
    source.content = "unexpected current source\n"
    db_session.commit()
    assert source.sha256 == cached_digest
    accepted = client.post(f"{root}/proposals/{proposal_id}/accept", headers=owner,
                           json={"expected_revision": 1})
    assert accepted.status_code == 409, accepted.text
    assert client.get(f"{root}/workspace", headers=owner).json()["revision"] == 1
    assert client.get(f"{root}/file", headers=owner, params={"path": "main.py"}).json()["content"] == "unexpected current source\n"
    assert client.get(f"{root}/file", headers=owner, params={"path": "moved.py"}).status_code == 404
    assert client.get(f"{root}/proposals/{proposal_id}", headers=owner).json()["status"] == "pending"


@pytest.mark.parametrize("conflicted", [False, True])
def test_code_mixed_batch_is_one_review_and_one_atomic_revision(client, db_session, conflicted):
    _, owner = _auth(client)
    project = _project(client, owner)
    root = f"/code/projects/{project}"

    def propose(revision, changes):
        response = client.post(f"{root}/proposals", headers=owner, json={
            "title": "Atomic batch", "base_revision": revision, "changes": changes,
        })
        assert response.status_code == 200, response.text
        return response.json()

    def accept(proposal, revision):
        return client.post(f"{root}/proposals/{proposal['id']}/accept", headers=owner,
                           json={"expected_revision": revision})

    def read(path):
        return client.get(f"{root}/file", headers=owner, params={"path": path})

    initial = propose(0, [
        {"operation": "create", "path": path, "content": path + "\n"}
        for path in ("edit.py", "rename.py", "delete.py")
    ])
    assert accept(initial, 0).status_code == 200
    batch = propose(1, [
        {"operation": "create", "path": "new.py", "content": "new source\n"},
        {"operation": "edit", "path": "edit.py", "content": "edited source\n"},
        {"operation": "rename", "path": "rename.py", "new_path": "renamed.py"},
        {"operation": "delete", "path": "delete.py"},
    ])
    assert len(batch["changes"]) == 4
    assert read("new.py").status_code == read("renamed.py").status_code == 404
    assert read("edit.py").json()["content"] == "edit.py\n"
    assert read("rename.py").status_code == read("delete.py").status_code == 200
    if conflicted:
        # Conflict in the LAST operation must not leave earlier operations applied.
        source = db_session.query(CodeFile).filter_by(project_id=project, path="delete.py").one()
        source.content = "unreviewed source\n"
        db_session.commit()
    result = accept(batch, 1)
    assert result.status_code == (409 if conflicted else 200), result.text
    expected_revision = 1 if conflicted else 2
    assert client.get(f"{root}/workspace", headers=owner).json()["revision"] == expected_revision
    detail = client.get(f"{root}/proposals/{batch['id']}", headers=owner).json()
    assert detail["status"] == ("pending" if conflicted else "accepted")
    if conflicted:
        assert read("new.py").status_code == read("renamed.py").status_code == 404
        assert read("edit.py").json()["content"] == "edit.py\n"
        assert read("rename.py").json()["content"] == "rename.py\n"
        assert read("delete.py").json()["content"] == "unreviewed source\n"
    else:
        assert read("new.py").json()["content"] == "new source\n"
        assert read("edit.py").json()["content"] == "edited source\n"
        assert read("renamed.py").json()["content"] == "rename.py\n"
        assert read("rename.py").status_code == read("delete.py").status_code == 404
        assert accept(batch, 2).status_code == 409
        assert client.get(f"{root}/workspace", headers=owner).json()["revision"] == 2


def test_code_workspace_rejects_traversal_and_cross_user_access(client):
    _, owner = _auth(client)
    project = _project(client, owner)
    assert client.get(f"/code/projects/{project}/file", headers=owner, params={"path": "../secret"}).status_code == 422
    _, other = _auth(client)
    assert client.get(f"/code/projects/{project}/workspace", headers=other).status_code == 404
    assert client.post(f"/code/projects/{project}/proposals", headers=owner, json={"title":"bad", "base_revision":0, "changes":[{"operation":"create", "path":".env", "content":"x"}]}).status_code == 422


def test_code_workspace_stale_proposal_cannot_overwrite(client):
    _, headers = _auth(client)
    project = _project(client, headers)
    payload = {"title": "first", "base_revision": 0, "changes": [{"operation": "create", "path": "a.py", "content": "a\n"}]}
    first = client.post(f"/code/projects/{project}/proposals", headers=headers, json=payload).json()
    second = client.post(f"/code/projects/{project}/proposals", headers=headers, json={**payload, "title": "second", "changes": [{"operation": "create", "path": "b.py", "content": "b\n"}]}).json()
    assert client.post(f"/code/projects/{project}/proposals/{first['id']}/accept", headers=headers, json={"expected_revision":0}).status_code == 200
    assert client.post(f"/code/projects/{project}/proposals/{second['id']}/accept", headers=headers, json={"expected_revision":0}).status_code == 409


def test_code_workspace_executes_only_inside_bounded_sandbox(client, db_session):
    _, headers = _auth(client)
    project = _project(client, headers)
    proposal = client.post(f"/code/projects/{project}/proposals", headers=headers, json={
        "title": "Runnable check", "base_revision": 0,
        "changes": [{"operation": "create", "path": "check.py", "content": "print('sandbox-ok')\n"}],
    }).json()
    assert client.post(f"/code/projects/{project}/proposals/{proposal['id']}/accept", headers=headers, json={"expected_revision": 0}).status_code == 200
    assert client.post(f"/code/projects/{project}/execute", headers=headers, json={"argv": ["python", "check.py"]}).status_code == 409
    result = client.post(f"/code/projects/{project}/execute", headers=headers, json={"argv": ["python", "check.py", "sensitive-argument"], "confirmed": True})
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "completed"
    assert result.json()["stdout"].strip() == "sandbox-ok"
    assert "sensitive-argument" not in result.text
    assert result.json()["executable"] == "python"
    audit = db_session.query(AuditLogRecord).filter_by(event="code.command.executed").order_by(AuditLogRecord.id.desc()).first()
    assert audit.details["status"] == "completed"
    assert "sandbox-ok" not in str(audit.details)
    git_status = client.post(f"/code/projects/{project}/execute", headers=headers, json={"argv": ["git", "status", "--short"], "confirmed": True})
    assert git_status.status_code == 200, git_status.text
    assert git_status.json()["exit_code"] == 0
    assert client.post(f"/code/projects/{project}/execute", headers=headers, json={"argv": ["cmd", "/c", "whoami"], "confirmed": True}).status_code == 422
    for argv in (["python", "-c", "print('escape')"], ["node", "-e", "console.log('escape')"], ["npm", "exec", "anything"]):
        assert client.post(f"/code/projects/{project}/execute", headers=headers, json={"argv": argv, "confirmed": True}).status_code == 422
    for bad_argument in ("bad\u0000argument", "x" * 1001):
        assert client.post(f"/code/projects/{project}/execute", headers=headers, json={"argv": ["python", bad_argument], "confirmed": True}).status_code == 422
    for executable_path in ("tools/python", "C:\\tools\\python"):
        assert client.post(f"/code/projects/{project}/execute", headers=headers, json={"argv": [executable_path, "check.py"], "confirmed": True}).status_code == 422
