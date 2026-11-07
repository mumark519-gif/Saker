from app.intelligence.classification import classify_task
from app.services.capability_selection import select_capabilities


def test_finance_routing_selects_only_enabled_skills_and_connected_connectors():
    analysis = classify_task("Analyze the latest financial results for this company")
    result = select_capabilities(
        "Analyze the latest financial results for this company",
        analysis,
        enabled_skills=[{"id": "data-analysis"}, {"id": "browser-operator"}],
        connected_connectors=[{"id": "github", "name": "GitHub", "description": "Repositories", "category": "developer"}],
    )
    assert result["selected_skills"] == ["data-analysis"]
    assert result["selected_connectors"] == []
    assert result["selected_agents"] == ["finance"]
    assert result["needs_current_research"] is True


def test_repository_routing_selects_verified_github_and_never_catalog_connectors():
    analysis = classify_task("Review my GitHub repository and fix the failing tests")
    result = select_capabilities(
        "Review my GitHub repository and fix the failing tests",
        analysis,
        enabled_skills=[{"id": "coding-agent"}],
        connected_connectors=[{"id": "github", "name": "GitHub", "description": "Repositories", "category": "developer"}],
    )
    assert result["selected_skills"] == ["coding-agent"]
    assert result["selected_connectors"] == ["github"]
    assert result["required_tools"] == ["files", "terminal", "git", "github"]


def test_external_action_requires_approval_without_inventing_a_skill():
    analysis = classify_task("Book a hotel for me in Lahore tomorrow")
    result = select_capabilities(
        "Book a hotel for me in Lahore tomorrow",
        analysis,
        enabled_skills=[],
        connected_connectors=[],
    )
    assert result["requires_approval"] is True
    assert result["selected_skills"] == []
    assert result["selected_connectors"] == []
    assert result["booking_provider_required"] is True
    assert "booking.search" in result["required_tools"]
    assert "browser" not in result["required_tools"]
