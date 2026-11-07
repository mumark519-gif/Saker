"""Built Code product UI contract; controlled HTTP, not sandbox/GitHub acceptance."""
import base64
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
VIEWPORTS = [{"width": 1280, "height": 900}, {"width": 1024, "height": 768},
             {"width": 768, "height": 1024}, {"width": 390, "height": 844}]


@pytest.mark.parametrize("viewport", VIEWPORTS, ids=["desktop", "laptop", "tablet", "mobile"])
def test_code_review_and_command_evidence(viewport, tmp_path):
    if not (DIST / "index.html").is_file():
        pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: build the frontend first")
    unexpected, commands, changes, decisions = [], [], [], []
    failed_requests = []
    coding_jobs = []
    coding_job = {"id": "c" * 32, "project_id": "project-fixture", "goal": "Fix login", "title": "Fix login",
                  "kind": "coding_v1", "status": "created", "plan": {}, "tools_used": [], "artifacts": [],
                  "version": 1, "proof_available": False, "steps": [], "events": [], "checkpoints": 0}
    revision = [1]
    proposal = {"id": "proposal-fixture", "project_id": "project-fixture", "title": "Edit app.py",
                "status": "pending", "base_revision": 1, "revision": 1, "stale": False,
                "change_count": 1, "created_at": "2026-10-13T00:00:00Z",
                "changes": [{"operation": "edit", "path": "app.py", "diff": "-old source\n+new source"}]}
    prefix = "/api/v1/code/projects/project-fixture"

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, payload):
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == f"{prefix}/search":
                query = parse_qs(urlparse(self.path).query).get("q", [""])[0]
                self.reply({"matches": [] if query == "missing" else [{"path": "app.py", "line": 1, "text": "old source"}],
                            "revision": revision[0], "truncated": query != "missing"})
                return
            if path == f"{prefix}/file":
                source_path = parse_qs(urlparse(self.path).query).get("path", ["app.py"])[0]
                self.reply({"path": source_path, "content": "remote source" if revision[0] == 3 else "old source", "revision": revision[0]})
                return
            responses = {
                "/api/v1/chats": [],
                "/api/v1/projects": [{"id": "project-fixture", "name": "Code fixture"}],
                "/api/v1/commercial/subscription": {"plan": "pro", "status": "active"},
                "/api/v1/work/sessions": {"sessions": []},
                "/api/v1/work/missions": {"missions": []},
                "/api/v1/work/jobs": {"jobs": [coding_job] if coding_jobs else []},
                f"/api/v1/work/jobs/{coding_job['id']}": coding_job,
                f"{prefix}/workspace": {"revision": revision[0], "file_count": 1,
                                        "capabilities": {"terminal": True,
                                                         "execution_status": "configured_not_verified"}},
                f"{prefix}/tree": {"entries": [{"type": "file", "path": "app.py"},
                                               {"type": "file", "path": "obsolete.py"}]},
                f"{prefix}/proposals": [proposal] if changes else [],
                f"{prefix}/proposals/proposal-fixture": proposal,
            }
            if path in responses:
                self.reply(responses[path])
            elif path.startswith("/api/"):
                unexpected.append(path)
                self.send_error(404)
            else:
                super().do_GET()

        def do_POST(self):
            path = urlparse(self.path).path
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            if path == f"{prefix}/proposals":
                changes.append(body)
                proposal.update(title=body["title"], status="pending", base_revision=body["base_revision"])
                proposal["changes"] = [{**change, "diff": "-old source\n+new source"}
                                       for change in body["changes"]]
                self.reply(proposal)
            elif path == f"{prefix}/proposals/proposal-fixture/reject":
                proposal["status"] = "rejected"
                self.reply(proposal)
            elif path == f"{prefix}/proposals/proposal-fixture/accept":
                decisions.append(body)
                proposal["status"] = "accepted"
                revision[0] = 2
                self.reply(proposal)
            elif path == f"{prefix}/execute":
                commands.append(body)
                self.reply({"status": "completed", "exit_code": 1, "executable": "pytest",
                            "stdout": "Collected controlled tests", "stderr": "Controlled assertion failed",
                            "stdout_truncated": True, "stderr_truncated": True})
            elif path == "/api/v1/work/jobs":
                coding_jobs.append(body)
                self.reply(coding_job)
            else:
                unexpected.append(path)
                self.send_error(404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(DIST)))
    serving = Thread(target=server.serve_forever, daemon=True)
    serving.start()
    try:
        with sync_playwright() as runtime:
            if not Path(runtime.chromium.executable_path).is_file():
                pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
            browser = runtime.chromium.launch()
            context = browser.new_context(viewport=viewport)
            payload = base64.urlsafe_b64encode(b'{"sub":"ui-fixture"}').decode().rstrip("=")
            context.add_init_script(f"localStorage.setItem('falcon_token', 'fixture.{payload}.ui-only')")
            context.route("**/*", lambda route: route.continue_()
                          if urlparse(route.request.url).hostname == "127.0.0.1" else route.abort())
            page = context.new_page()
            page.on("requestfailed", lambda request: failed_requests.append({
                "method": request.method, "path": urlparse(request.url).path, "failure": request.failure,
            }))
            page.set_default_timeout(15000)
            page.goto(f"http://127.0.0.1:{server.server_port}/#/code")
            expect(page.get_by_role("heading", name="Falcon Code", exact=True)).to_be_visible(timeout=15000)
            expect(page.locator(".sidebar")).to_have_count(0)
            search = page.get_by_role("textbox", name="Search source", exact=True)
            search.fill("missing")
            page.get_by_role("button", name="Find", exact=True).click()
            results = page.get_by_label("Source search results", exact=True)
            expect(results).to_contain_text("No matches for “missing”")
            expect(page.get_by_role("button", name="app.py", exact=True)).to_have_count(0)
            search.fill("source")
            page.get_by_role("button", name="Find", exact=True).click()
            expect(results).to_contain_text("Search results are truncated")
            expect(results).to_contain_text("Snapshot revision 1")
            search.fill("")
            expect(results).to_have_count(0)
            page.get_by_role("button", name="app.py", exact=True).click()
            editor = page.get_by_role("textbox", name="Source editor", exact=True)
            expect(editor).to_have_value("old source")
            destination = page.get_by_role("textbox", name="Rename source destination", exact=True)
            destination.fill("renamed.py")
            page.get_by_role("button", name="Propose rename", exact=True).click()
            expect(page.locator(".code-proposal-detail")).to_contain_text("Rename app.py to renamed.py")
            expect(editor).to_have_value("old source")
            assert changes[-1] == {"title": "Rename app.py to renamed.py", "base_revision": 1,
                                   "changes": [{"operation": "rename", "path": "app.py", "new_path": "renamed.py"}]}
            # Controlled second-session decision: refresh must reconcile the open review.
            proposal["status"] = "rejected"
            page.get_by_role("button", name="Refresh", exact=True).click()
            expect(page.locator(".code-proposal-detail")).to_contain_text("Proposal rejected")
            expect(page.get_by_role("region", name="Review rename app.py", exact=True)).to_contain_text("rename app.py → renamed.py")
            expect(page.get_by_role("button", name="Accept reviewed changes", exact=True)).to_have_count(0)
            expect(page.get_by_role("button", name="Reject", exact=True)).to_have_count(0)
            page.get_by_role("button", name="app.py", exact=True).click()
            expect(editor).to_have_value("old source")
            page.get_by_role("button", name="Propose deletion", exact=True).click()
            expect(page.locator(".code-proposal-detail")).to_contain_text("Delete app.py")
            expect(editor).to_have_value("old source")
            assert changes[-1] == {"title": "Delete app.py", "base_revision": 1,
                                   "changes": [{"operation": "delete", "path": "app.py"}]}
            page.get_by_role("button", name="Reject", exact=True).click()
            expect(page.get_by_role("button", name="Reject", exact=True)).to_have_count(0)
            page.get_by_role("button", name="app.py", exact=True).click()
            expect(editor).to_have_value("old source")
            assert decisions == []
            changes.clear()
            editor.fill("new source")
            page.get_by_role("button", name="Return to Falcon", exact=True).click()
            page.get_by_role("button", name="Keep editing", exact=True).click()
            expect(page.get_by_role("heading", name="Falcon Code", exact=True)).to_be_visible()
            expect(editor).to_have_value("new source")
            page.get_by_role("button", name="Propose change", exact=True).click()
            expect(page.locator(".code-proposal-detail")).to_contain_text("+new source")
            assert changes == [{"title": "Edit app.py", "base_revision": 1,
                                "changes": [{"operation": "edit", "path": "app.py", "content": "new source"}]}]
            page.get_by_role("button", name="Accept reviewed changes", exact=True).click()
            page.get_by_role("button", name="Keep editing", exact=True).click()
            expect(editor).to_have_value("new source")
            assert decisions == []
            page.get_by_role("button", name="Accept reviewed changes", exact=True).click()
            page.get_by_role("button", name="Discard draft", exact=True).click()
            expect(page.locator(".code-toolbar").first).to_contain_text("Revision 2")
            assert decisions == [{"expected_revision": 1}]
            command = page.get_by_role("textbox", name="Command", exact=True)
            command.fill('pytest "tests/test with spaces.py"')
            page.get_by_role("button", name="Confirm & run", exact=True).click()
            result = page.get_by_label("Code command result", exact=True)
            expect(result).to_contain_text("Collected controlled tests")
            expect(result).to_contain_text("Controlled assertion failed")
            expect(result).to_contain_text("Standard output was truncated")
            expect(result).to_contain_text("Standard error was truncated")
            expect(result).to_contain_text("Process exited · exit 1")
            assert commands == [{"argv": ["pytest", "tests/test with spaces.py"],
                                 "timeout_seconds": 30, "confirmed": True}]
            command.fill('pytest "unclosed')
            page.get_by_role("button", name="Confirm & run", exact=True).click()
            expect(page.get_by_role("alert")).to_contain_text("Close the quoted")
            assert len(commands) == 1
            page.get_by_role("button", name="app.py", exact=True).click()
            expect(editor).to_have_value("old source")
            editor.fill("batched edit")
            expect(editor).to_have_value("batched edit")
            page.get_by_role("button", name="Stage source", exact=True).click()
            page.get_by_role("textbox", name="New source file path", exact=True).fill("new.py")
            editor.fill("batched create")
            page.get_by_role("button", name="Stage source", exact=True).click()
            staged = page.get_by_role("region", name="Staged source changes", exact=True)
            expect(staged).to_contain_text("2 staged source changes")
            page.get_by_role("button", name="Return to Falcon", exact=True).click()
            page.get_by_role("button", name="Keep editing", exact=True).click()
            expect(staged).to_contain_text("create new.py")
            page.get_by_role("button", name="app.py", exact=True).click()
            expect(editor).to_have_value("old source")
            expect(staged).to_contain_text("edit app.py")
            page.get_by_role("button", name="Propose staged changes", exact=True).click()
            expect(staged).to_have_count(0)
            expect(page.get_by_role("region", name="Review edit app.py", exact=True)).to_be_visible()
            expect(page.get_by_role("region", name="Review create new.py", exact=True)).to_be_visible()
            assert changes[-1] == {"title": "Edit 2 source files", "base_revision": 2,
                                   "changes": [{"operation": "edit", "path": "app.py", "content": "batched edit"},
                                               {"operation": "create", "path": "new.py", "content": "batched create"}]}
            page.get_by_role("button", name="Reject", exact=True).click()
            expect(page.locator(".code-proposal-detail")).to_have_count(0)
            page.get_by_role("button", name="app.py", exact=True).click()
            expect(editor).to_have_value("old source")
            page.get_by_role("textbox", name="Rename source destination", exact=True).fill("renamed.py")
            page.get_by_role("button", name="Stage rename", exact=True).click()
            expect(staged).to_contain_text("rename app.py → renamed.py")
            page.get_by_role("button", name="obsolete.py", exact=True).click()
            expect(editor).to_have_value("old source")
            page.get_by_role("button", name="Stage deletion", exact=True).click()
            expect(staged).to_contain_text("delete obsolete.py")
            page.get_by_role("button", name="Propose staged changes", exact=True).click()
            expect(staged).to_have_count(0)
            expect(page.get_by_role("region", name="Review rename app.py", exact=True)).to_be_visible()
            expect(page.get_by_role("region", name="Review delete obsolete.py", exact=True)).to_be_visible()
            assert changes[-1]["changes"] == [{"operation": "rename", "path": "app.py", "new_path": "renamed.py"},
                                              {"operation": "delete", "path": "obsolete.py"}]
            page.get_by_role("button", name="Reject", exact=True).click()
            expect(page.locator(".code-proposal-detail")).to_have_count(0)
            page.get_by_role("button", name="app.py", exact=True).click()
            expect(editor).to_have_value("old source")
            editor.fill("draft against revision two")
            revision[0] = 3
            page.get_by_role("button", name="Refresh", exact=True).click()
            expect(page.locator(".code-toolbar").first).to_contain_text("Revision 3")
            expect(page.locator(".code-file-actions")).to_contain_text("Opened revision 2")
            expect(page.locator(".code-file-actions")).to_contain_text("Source changed since this file was opened")
            proposal_count = len(changes)
            page.get_by_role("button", name="Propose change", exact=True).click()
            expect(page.get_by_role("alert")).to_contain_text("your draft is preserved")
            assert len(changes) == proposal_count
            expect(editor).to_have_value("draft against revision two")
            page.get_by_role("button", name="Reload source", exact=True).click()
            page.get_by_role("button", name="Keep editing", exact=True).click()
            expect(editor).to_have_value("draft against revision two")
            page.get_by_role("button", name="Reload source", exact=True).click()
            page.get_by_role("button", name="Discard draft", exact=True).click()
            expect(editor).to_have_value("remote source")
            expect(page.locator(".code-file-actions")).to_contain_text("Opened revision 3")
            objective = page.get_by_role("textbox", name="Coding job objective", exact=True)
            for capability in ("read_repo", "write_repo", "run_tests", "run_command"):
                expect(page.get_by_role("checkbox", name=f"Grant {capability}", exact=True)).not_to_be_checked()
            objective.fill("Fix login")
            page.get_by_text("Coding job budget — optional per-Run limits", exact=True).click()
            runtime_limit = page.get_by_role("spinbutton", name="Coding job budget: Runtime (seconds)", exact=True)
            runtime_limit.fill("0")
            expect(page.get_by_role("button", name="Create coding job", exact=True)).to_be_disabled()
            runtime_limit.fill("120")
            page.get_by_role("checkbox", name="Grant read_repo", exact=True).check()
            page.get_by_role("button", name="Create coding job", exact=True).click()
            expect(page.get_by_role("region", name="Saved coding job", exact=True)).to_contain_text("Saved job · created")
            expect(objective).to_have_value("")
            assert coding_jobs == [{"project_id": "project-fixture", "goal": "Fix login", "kind": "coding_v1",
                                    "permissions": ["read_repo"], "budget": {"max_runtime_seconds": 120}}]
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
            page.screenshot(path=str(tmp_path / "code-review-command.png"))
            page.get_by_role("button", name="Open saved coding job", exact=True).click()
            expect(page).to_have_url(f"http://127.0.0.1:{server.server_port}/?work_run={coding_job['id']}#/runs")
            expect(page.locator(".work-job-detail")).to_contain_text("Fix login")
            expect(page.locator(".work-job-detail")).to_contain_text("Completion is not verified")
            page.goto(f"http://127.0.0.1:{server.server_port}/#/chat")
            expect(page.locator(".sidebar")).to_have_count(1)
            expect(page.get_by_role("textbox", name="Message Falcon", exact=True)).to_be_visible()
            assert unexpected == []
            anonymous = browser.new_context(viewport=viewport)
            anonymous.route("**/*", lambda route: route.continue_()
                            if urlparse(route.request.url).hostname == "127.0.0.1" else route.abort())
            signed_out = anonymous.new_page()
            signed_out.goto(f"http://127.0.0.1:{server.server_port}/#/code")
            expect(signed_out.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()
            expect(signed_out.get_by_role("heading", name="Falcon Code", exact=True)).to_have_count(0)
            expect(signed_out.get_by_role("textbox", name="Source editor", exact=True)).to_have_count(0)
            assert len(commands) == 1
            anonymous.close()
            browser.close()
    finally:
        if failed_requests:
            print("Controlled browser request failures:", failed_requests)
        server.shutdown()
        server.server_close()
        serving.join(timeout=5)
