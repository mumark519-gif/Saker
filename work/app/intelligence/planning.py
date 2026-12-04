from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from app.intelligence.classification import classify_task
from app.intelligence.contracts import Complexity, TaskAnalysis, TaskIntent
from app.services.booking_work import is_hotel_booking_goal


def _google_action(goal: str) -> str | None:
    """Pick the Google write a goal asks for, or None."""
    text = goal.lower()
    if re.search(r"\b(?:send|write|draft and send|reply)\b.{0,40}\b(?:e-?mail|message|reply)\b|\be-?mail (?:him|her|them|the)\b", text):
        return "gmail.send"
    if re.search(r"\b(?:schedule|book|set up|add|create|put)\b.{0,40}\b(?:meeting|call|event|calendar|invite)\b", text):
        return "calendar.create"
    return None


@dataclass
class PlanStep:
    id: str
    action: str
    kind: str = "reasoning"
    tool: str | None = None
    agent: str | None = None
    requires_approval: bool = False
    depends_on: list[str] = field(default_factory=list)
    success_criteria: list[str] = field(default_factory=list)
    status: str = "pending"
    artifact_kind: str | None = None
    mcp_server: str | None = None


@dataclass
class ExecutionPlan:
    id: str
    goal: str
    steps: list[PlanStep]
    success_criteria: list[str]
    domain: str = "general"
    complexity: str = "simple"
    requires_verification: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def require_tool_permissions(self, allowed_tools: set[str]) -> None:
        """Validate the whole plan, including specialized post-planning steps.

        This is an admission check, not a substitute for runtime authorization.
        Never trim disallowed steps and silently claim the original goal was met.
        """
        if any(step.tool is not None and step.tool not in allowed_tools for step in self.steps):
            raise PermissionError("Execution plan requested a tool outside its configured permissions.")


class Planner:
    """Builds a task-specific, dependency-aware Saker execution plan."""

    @staticmethod
    def _id() -> str:
        return uuid.uuid4().hex

    def create(
        self,
        goal: str,
        analysis: TaskAnalysis | None = None,
        *,
        available_tools: set[str] | None = None,
        required_artifacts: list[str] | None = None,
        require_verification: bool = False,
        mcp_servers: list[str] | None = None,
    ) -> ExecutionPlan:
        normalized_goal = str(goal or "").strip()
        if not normalized_goal:
            raise ValueError("Saker cannot plan an empty goal.")
        analysis = analysis or classify_task(normalized_goal)
        allowed = available_tools
        steps: list[PlanStep] = []

        def add(
            action: str,
            *,
            kind: str = "reasoning",
            tool: str | None = None,
            agent: str | None = None,
            approval: bool = False,
            criteria: list[str] | None = None,
            depends_on: list[str] | None = None,
        ) -> PlanStep:
            dependency = list(depends_on) if depends_on is not None else ([steps[-1].id] if steps else [])
            step = PlanStep(
                id=self._id(),
                action=action,
                kind=kind,
                tool=tool,
                agent=agent,
                requires_approval=approval,
                depends_on=dependency,
                success_criteria=list(criteria or []),
            )
            steps.append(step)
            return step

        add(
            "Understand the objective, constraints, deliverable, and missing information.",
            criteria=["objective and constraints are explicit"],
        )
        add(
            "Select only the relevant conversation, memory, project, file, and tool context.",
            kind="context",
            criteria=["context stays within budget", "context sources remain attributable"],
        )

        tool_actions = {
            "web_search": (
                "Retrieve current, authoritative evidence and record source dates.",
                ["current claims have sources", "publication and event dates are checked"],
            ),
            "document_search": (
                "Retrieve the most relevant passages from the user's documents.",
                ["document claims point to retrieved passages"],
            ),
            "python": (
                "Calculate or analyze the quantitative parts in an executable environment.",
                ["calculations are reproducible", "units and assumptions are explicit"],
            ),
            "files": (
                "Inspect the smallest relevant set of repository or workspace files.",
                ["relevant files are identified", "unrelated files are excluded"],
            ),
            "terminal": (
                "Run scoped diagnostic or verification commands for the task.",
                ["command output is captured", "the command stays within scope"],
            ),
            "git": (
                "Inspect repository history or changes relevant to the task.",
                ["repository evidence is tied to the requested change"],
            ),
            "browser": (
                "Inspect or operate the requested web surface.",
                ["post-action state is inspected"],
            ),
            "github": (
                "Inspect the connected GitHub repository and capture provider evidence.",
                ["repository state is observed through the verified connector"],
            ),
            "gmail.search": (
                "Read matching email summaries from the connected Gmail account.",
                ["only message summaries are read", "the connected account is recorded"],
            ),
            "calendar.list": (
                "Read upcoming events from the connected Google Calendar.",
                ["the time window is explicit", "events come from the connected account"],
            ),
            "drive.search": (
                "Search the connected Google Drive for relevant files.",
                ["file links come from Drive", "no file contents are invented"],
            ),
        }
        github_action = analysis.requires_external_action and "github" in analysis.suggested_tools
        # Without a connected booking provider, hotel requests are researched on the web instead of
        # planning a booking step that can only fail.
        from app.services.booking_provider import configured_booking_provider

        hotel_booking = is_hotel_booking_goal(normalized_goal) and bool(
            configured_booking_provider().readiness().get("can_search"))
        coding_change = (
            analysis.domain.value == "coding"
            and analysis.requires_repository
            and analysis.intent in {TaskIntent.ACT, TaskIntent.CREATE}
            and not github_action
            and not hotel_booking
        )
        deferred_code_tools: list[str] = []
        parallel_parent = steps[-1].id
        evidence_steps: list[str] = []
        if hotel_booking and (allowed is None or "booking.search" in allowed):
            search_step = add(
                "Search connected booking providers for genuine hotel inventory matching the request.",
                kind="tool",
                tool="booking.search",
                criteria=[
                    "provider readiness is explicit",
                    "offers include prices and cancellation terms",
                    "unavailable providers never invent inventory",
                ],
                depends_on=[parallel_parent],
            )
            evidence_steps.append(search_step.id)
            compare = add(
                "Compare hotels on location, rating, total price, and cancellation policy.",
                kind="agent",
                agent="travel",
                criteria=["comparison uses only retrieved offers", "material tradeoffs are explicit"],
                depends_on=evidence_steps,
            )
            evidence_steps.append(compare.id)
        google_goal = bool(_google_action(normalized_goal)) or any(
            tool in {"gmail.search", "calendar.list", "drive.search"} for tool in analysis.suggested_tools
        )
        wants_web = bool(re.search(r"\b(?:web|online|internet|website|search the)\b", normalized_goal.lower()))
        for tool in analysis.suggested_tools:
            if allowed is not None and tool not in allowed:
                continue
            if google_goal and not wants_web and tool in {"browser", "web_search"}:
                # Mail, calendar and Drive tasks use the connected account, not the open web.
                continue
            if hotel_booking and tool in {"browser", "web_search", "booking.search"}:
                # Inventory search is planned once above; skip duplicate browse/search.
                continue
            if github_action and tool in {"files", "terminal", "git"}:
                continue
            if coding_change and tool in {"terminal", "git"}:
                deferred_code_tools.append(tool)
                continue
            action, criteria = tool_actions.get(
                tool,
                (f"Use {tool} for the required evidence or operation.", ["tool result is captured"]),
            )
            # These planner tool steps are observational: files inspects the
            # managed tree, terminal runs bounded verification, and Git is
            # read-only. Approval belongs on the exact mutating action, not on
            # the surrounding evidence collection.
            # Opening and observing a browser is read-only. The later exact
            # action step owns approval after its target has been bound.
            approval = False
            planned_tool = add(
                action, kind="tool", tool=tool, approval=approval, criteria=criteria,
                depends_on=[parallel_parent],
            )
            evidence_steps.append(planned_tool.id)

        # Tool servers the person connected (Notion, Linear, Jira...) and named in the request.
        from app.services.mcp_bridge import mentioned

        named_servers = mentioned(normalized_goal, list(mcp_servers or []))
        mcp_reads = allowed is None or "mcp.read" in allowed
        for server_name in named_servers if mcp_reads else []:
            read_step = add(
                f"Look up what the request needs in {server_name}.",
                kind="tool", tool="mcp.read",
                criteria=["a read-only tool ran on the connected server", "the server's own result is recorded"],
                depends_on=[parallel_parent],
            )
            read_step.mcp_server = server_name
            evidence_steps.append(read_step.id)

        specialist = analysis.suggested_agents[0] if analysis.suggested_agents else "general"
        if analysis.complexity is not Complexity.SIMPLE or specialist != "general":
            add(
                f"Have the Saker {specialist} specialist analyze the grounded evidence.",
                kind="agent",
                agent=specialist,
                criteria=["analysis distinguishes facts, assumptions, and uncertainty"],
                depends_on=evidence_steps or [parallel_parent],
            )

        if coding_change:
            add(
                "Prepare a bounded multi-file source change proposal against the current project revision.",
                kind="code_proposal",
                tool="code.propose",
                criteria=["proposal contains a reviewable diff", "proposal targets the current revision"],
            )
            add(
                "Apply the exact reviewed source proposal atomically.",
                kind="code_apply",
                tool="code.apply",
                approval=True,
                criteria=["approved proposal is applied", "workspace revision advances exactly once"],
            )
            for tool in deferred_code_tools:
                action, criteria = tool_actions[tool]
                add(action, kind="tool", tool=tool, criteria=criteria)

        if analysis.requires_artifact or required_artifacts:
            for artifact_kind in list(dict.fromkeys(required_artifacts or [])) or [None]:
                if artifact_kind is not None and artifact_kind not in {
                    "document", "report", "memo", "spreadsheet", "presentation", "pdf", "website", "code",
                }:
                    raise ValueError("Unsupported required Deliverable kind.")
                step = add(
                    f"Create the requested {artifact_kind or 'artifact'} from verified inputs.",
                    kind="artifact",
                    approval=False,
                    criteria=["artifact exists", "artifact format matches the request"],
                )
                step.artifact_kind = artifact_kind
        elif analysis.intent is TaskIntent.ACT and not coding_change:
            if hotel_booking:
                add(
                    "Confirm the selected hotel reservation only after explicit user authorization.",
                    kind="action",
                    tool="booking.confirm",
                    approval=True,
                    criteria=[
                        "authorization covers hotel, dates, guests, total price, and cancellation terms",
                        "confirmation id is provider-verified",
                        "test adapters are never reported as live bookings",
                    ],
                    depends_on=evidence_steps or [parallel_parent],
                )
            elif google_action := _google_action(normalized_goal):
                add(
                    "Send the email after you approve the exact draft."
                    if google_action == "gmail.send" else
                    "Create the calendar event after you approve the exact details.",
                    kind="action",
                    tool=google_action,
                    approval=True,
                    criteria=["the owner approved the exact draft", "Google confirms the result with its own id"],
                    depends_on=evidence_steps or [parallel_parent],
                )
            elif named_servers and (allowed is None or "mcp.act" in allowed):
                act_step = add(
                    f"Make the requested change in {named_servers[0]} after you approve the exact call.",
                    kind="action",
                    tool="mcp.act",
                    approval=True,
                    criteria=["the owner approved the exact tool and inputs", "the server confirms the result"],
                    depends_on=evidence_steps or [parallel_parent],
                )
                act_step.mcp_server = named_servers[0]
            else:
                add(
                    "Perform the requested external action after permission checks.",
                    kind="action",
                    approval=True,
                    criteria=["action result is observed", "side effects are reported accurately"],
                )

        if require_verification or analysis.requires_verification or analysis.requires_artifact or required_artifacts:
            add(
                "Verify facts, calculations, tool results, dates, and completion evidence.",
                kind="verification",
                agent="verifier",
                criteria=["no unsupported completion claim", "material uncertainty is disclosed"],
            )

        add(
            "Synthesize the final answer or completion report for the user.",
            kind="synthesis",
            criteria=["answer addresses the objective", "claims match available evidence"],
        )

        success_criteria = [
            "the requested outcome is addressed",
            "no tool use or external action is fabricated",
            "important claims are supported by selected context or execution evidence",
            "limitations and uncertainty are explicit",
        ]
        if analysis.requires_external_action:
            success_criteria.append("external completion is confirmed by observed post-action state")
        if analysis.requires_calculation:
            success_criteria.append("material calculations are independently checked")
        if analysis.requires_current_data:
            success_criteria.append("time-sensitive facts include current source evidence")

        return ExecutionPlan(
            id=self._id(),
            goal=normalized_goal,
            steps=steps,
            success_criteria=success_criteria,
            domain=analysis.domain.value,
            complexity=analysis.complexity.value,
            requires_verification=bool(require_verification or analysis.requires_verification or analysis.requires_artifact or required_artifacts),
        )


planner = Planner()
