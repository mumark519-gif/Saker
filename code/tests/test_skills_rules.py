from app.services.skills import load_skill_body, mode_hint_from_slash, parse_slash_invokes, resolve_skills_for_prompt


def test_parse_slash_and_mode():
    assert "plan" in parse_slash_invokes("please /plan the auth refresh")
    assert mode_hint_from_slash("/debug the flaky test") == "debug"
    assert mode_hint_from_slash("/code-review src/") == "review"


def test_bundled_skill_body():
    body = load_skill_body(None, "code-review")
    assert body and "Review diffs" in body


def test_resolve_skill_prompt_injects_body():
    text = resolve_skills_for_prompt(None, "/plan ship credits")
    assert "implementation plan" in text.lower() or "Plan" in text
