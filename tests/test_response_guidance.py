"""Presentation policy tests run without providers, credentials or database access."""
import ast
import re
import unittest
from pathlib import Path
from types import SimpleNamespace


class ResponseGuidanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).parents[1] / "app/intelligence/own_module.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        owner = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "FalconOwnModule")
        method = next(n for n in owner.body if isinstance(n, ast.FunctionDef) and n.name == "_response_guidance")
        method.decorator_list = []
        namespace = {"TaskAnalysis": object, "re": re}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])), str(source), "exec"), namespace)
        cls.guide = staticmethod(namespace["_response_guidance"])

    def analysis(self, domain="general", complexity="simple", **options):
        return SimpleNamespace(domain=SimpleNamespace(value=domain), complexity=SimpleNamespace(value=complexity), requires_external_action=options.get("action", False), requires_artifact=options.get("artifact", False))

    def test_simple_response_is_not_forced_into_report(self):
        self.assertIn("directly and concisely", self.guide("What is a variable?", self.analysis()))

    def test_supported_response_strategies(self):
        cases = [
            ("Compare A versus B", self.analysis(), "conditional verdict"),
            ("Diagnose login error", self.analysis("coding"), "untested hypothesis"),
            ("Analyze cash flow", self.analysis("finance"), "currencies and units"),
            ("Explain this function", self.analysis("coding"), "suggested code from applied edits"),
            ("Investigate this topic", self.analysis("research"), "Never fabricate source links"),
            ("Create report", self.analysis(artifact=True), "actually produced"),
            ("How to configure this", self.analysis(), "ordered, actionable sequence"),
            ("Send report", self.analysis(action=True), "never invent progress"),
        ]
        for goal, analysis, expected in cases:
            with self.subTest(goal=goal):
                guidance = self.guide(goal, analysis)
                self.assertIn(expected, guidance)
                self.assertIn("selected conversation context", guidance)
                self.assertIn("verified evidence", guidance)

    def test_concepts_and_substrings_do_not_force_diagnostic_or_guide_reports(self):
        for goal in ("What is error handling?", "What is debugging?", "Explain what a plan is", "Tell me about planets", "What does a guide do?"):
            with self.subTest(goal=goal):
                guidance = self.guide(goal, self.analysis())
                self.assertIn("directly and concisely", guidance)
                self.assertNotIn("Give the diagnosis", guidance)
                self.assertNotIn("ordered, actionable sequence", guidance)

    def test_presentation_strategy_preserves_domain_and_artifact_obligations(self):
        guidance = self.guide("Compare these investments", self.analysis("finance", artifact=True))
        self.assertIn("conditional verdict", guidance)
        self.assertIn("currencies and units", guidance)
        self.assertIn("actually produced", guidance)
        guidance = self.guide("Fix this function", self.analysis("coding"))
        self.assertIn("Give the diagnosis", guidance)
        self.assertIn("suggested code from applied edits", guidance)
        guidance = self.guide("Send this research report", self.analysis("research", action=True, artifact=True))
        self.assertIn("never invent progress", guidance)
        self.assertIn("Never fabricate source links", guidance)
        self.assertIn("actually produced", guidance)

    def test_explicit_failure_and_fix_requests_still_receive_diagnostics(self):
        for goal in ("Fix the login failure", "Why does this request fail?", "The login is not working"):
            with self.subTest(goal=goal):
                self.assertIn("Give the diagnosis", self.guide(goal, self.analysis()))


class ResponsePreparationIntegrationTests(unittest.TestCase):
    def test_chat_planning_uses_raw_intent_and_generation_keeps_context(self):
        from unittest.mock import patch

        from app.services.chat_service import _run_orchestration

        request = SimpleNamespace(message="Explain a variable briefly.", mode="chat", web_enabled=False, actions=[])
        enriched = "selected-context-marker: never invent live prices; source documents; code verification"
        with patch("app.services.chat_service.orchestrate", return_value={"synthesis_prompt": "observed-tool-evidence", "plan": {"steps": []}}) as execute:
            result = _run_orchestration(enriched, "alice", object(), request)
        self.assertEqual(execute.call_args.kwargs["question"], request.message)
        self.assertNotIn("live prices", execute.call_args.kwargs["question"])
        self.assertIn(enriched, result["synthesis_prompt"])
        self.assertIn("observed-tool-evidence", result["synthesis_prompt"])
        self.assertEqual(result["plan"], {"steps": []})

    def test_real_prepare_connects_response_policy_and_conversation(self):
        from app.intelligence.own_module import FalconOwnModule

        prepared = FalconOwnModule().prepare(
            "Explain what a variable is",
            conversation=[{"role": "user", "content": "I am learning Python: context-marker-482"}],
        )
        self.assertIn("FALCON RESPONSE PRESENTATION:", prepared.prompt)
        self.assertIn("directly and concisely", prepared.prompt)
        self.assertIn("context-marker-482", prepared.prompt)
        self.assertIn("Never invent a source", prepared.prompt)

    def test_preparation_does_not_reuse_another_users_context(self):
        from app.intelligence.own_module import FalconOwnModule

        module = FalconOwnModule()
        first = module.prepare("Explain this", username="alice", conversation="alice-private-marker-729")
        second = module.prepare("Explain this", username="bob", conversation="bob-context-marker-305")
        self.assertIn("alice-private-marker-729", first.prompt)
        self.assertNotIn("alice-private-marker-729", second.prompt)
        self.assertIn("bob-context-marker-305", second.prompt)
        self.assertNotEqual(first.request_id, second.request_id)


if __name__ == "__main__":
    unittest.main()
