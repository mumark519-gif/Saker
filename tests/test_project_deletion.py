from uuid import uuid4

from app.models import (
    AgentDefinition,
    AgentTask,
    AuditLogRecord,
    Automation,
    Chat,
    CodeFile,
    CodeProposal,
    CodeWorkspace,
    DocumentFile,
    EditableArtifact,
    FinanceWatchlist,
    Project,
    ProjectMember,
    ResearchRunRecord,
    ScheduledTask,
    WorkSession,
)


def _headers(client, username: str) -> dict[str, str]:
    password = "a-secure-test-password"
    response = client.post("/register", json={
        "username": username, "email": f"{username}@example.test", "password": password,
    })
    assert response.status_code == 200
    token = client.post("/login", data={
        "username": username, "password": password,
    }).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_project_deletion_detaches_outputs_removes_workspace_and_audits(client, db_session):
    headers = _headers(client, "project-owner")
    project_id = client.post(
        "/projects", headers=headers, json={"name": "Delete me"}
    ).json()["id"]
    db_session.add_all([
        Chat(username="project-owner", title="Chat", project_id=project_id),
        DocumentFile(
            id="doc-delete", username="project-owner", project_id=project_id,
            original_filename="report.txt", stored_filename="report.txt",
            storage_key="project-delete/report.txt", extension=".txt", status="ready",
        ),
        AgentTask(id="task-delete", username="project-owner", project_id=project_id, goal="Analyze"),
        FinanceWatchlist(id="watch-delete", username="project-owner", project_id=project_id, name="Watch"),
        Automation(id="auto-delete", username="project-owner", project_id=project_id, name="Auto", instruction="Run"),
        ScheduledTask(id="schedule-delete", username="project-owner", project_id=project_id, goal="Run", cron="0 9 * * *"),
        WorkSession(id="work-delete", username="project-owner", project_id=project_id, current_url="https://example.test"),
        AgentDefinition(id="agent-delete", username="project-owner", project_id=project_id, name="Agent", instructions="Help"),
        ResearchRunRecord(id="research-delete", username="project-owner", project_id=project_id, query="Question"),
        EditableArtifact(id="artifact-delete", username="project-owner", project_id=project_id, title="Memo"),
        CodeWorkspace(project_id=project_id),
    ])
    db_session.flush()
    db_session.add_all([
        CodeFile(
            id=uuid4().hex, project_id=project_id, path="main.py",
            path_key="main.py", content="pass\n", sha256="0" * 64, size_bytes=5,
        ),
        CodeProposal(
            id=uuid4().hex, project_id=project_id, username="project-owner",
            title="Change", base_revision=0, status="pending", changes_json=[],
        ),
    ])
    db_session.commit()

    response = client.delete(f"/projects/{project_id}", headers=headers)

    assert response.status_code == 200
    db_session.expire_all()
    assert db_session.get(Project, project_id) is None
    assert db_session.query(ProjectMember).filter_by(project_id=project_id).count() == 0
    assert db_session.query(CodeWorkspace).filter_by(project_id=project_id).count() == 0
    assert db_session.query(CodeFile).filter_by(project_id=project_id).count() == 0
    assert db_session.query(CodeProposal).filter_by(project_id=project_id).count() == 0
    for model in (
        Chat, DocumentFile, AgentTask, FinanceWatchlist, Automation,
        ScheduledTask, WorkSession, AgentDefinition, ResearchRunRecord,
        EditableArtifact,
    ):
        assert db_session.query(model).one().project_id is None

    audit = db_session.query(AuditLogRecord).filter_by(event="project.deleted").one()
    assert audit.username == "project-owner"
    assert audit.details["project_id"] == project_id
    assert audit.details["deleted"]["code_files"] == 1


def test_project_deletion_does_not_disclose_or_delete_another_users_project(client, db_session):
    owner = _headers(client, "project-owner")
    stranger = _headers(client, "project-stranger")
    project_id = client.post(
        "/projects", headers=owner, json={"name": "Private"}
    ).json()["id"]

    response = client.delete(f"/projects/{project_id}", headers=stranger)

    assert response.status_code == 404
    assert db_session.get(Project, project_id) is not None
    assert db_session.query(ProjectMember).filter_by(project_id=project_id).count() == 1
