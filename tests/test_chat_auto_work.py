from app.services.chat_work import automatic_work_decision, contextual_work_decision


def test_clear_external_action_routes_to_work():
    decision = automatic_work_decision("Book a hotel in Lahore tomorrow for 2 nights for 1 guest under $200")
    assert decision["route"] == "work"
    assert decision["requires_approval"] is True


def test_incomplete_booking_stays_in_chat_for_essential_details():
    decision = automatic_work_decision("Book a hotel for me")
    assert decision == {
        "route": "chat",
        "reason": "missing_information",
        "missing": ["destination", "check-in date", "stay length or check-out date", "occupancy", "budget"],
    }


def test_questions_and_analysis_do_not_create_durable_work():
    assert automatic_work_decision("What is a hotel booking API?")["route"] == "chat"
    assert automatic_work_decision("What is in this quarterly report?")["route"] == "chat"


def test_bounded_analysis_deliverable_routes_to_work():
    assert automatic_work_decision("Analyze this quarterly report")["route"] == "work"


def test_repository_change_routes_to_work():
    decision = automatic_work_decision("Fix the failing tests in my repository")
    assert decision["route"] == "work"
    assert decision["requires_approval"] is False
    assert contextual_work_decision("Fix the failing tests in my repository", None) == {
        "route": "chat",
        "reason": "missing_information",
        "missing": ["Code Project or repository context"],
    }


def test_consequential_code_change_keeps_approval_boundary():
    assert automatic_work_decision("Deploy my repository to production")["requires_approval"] is True


def test_repository_review_is_work_but_not_a_write_authorization():
    decision = automatic_work_decision("Review my repository architecture")
    assert decision["route"] == "work"
    assert decision["requires_approval"] is False


def test_finance_analysis_routes_to_verified_work_without_transaction_approval():
    decision = automatic_work_decision("Analyze NVDA and assess whether it is a good investment")
    assert decision["route"] == "work"
    assert decision["requires_approval"] is False


def test_named_scholarship_application_routes_to_work():
    decision = automatic_work_decision("Apply for the Fulbright scholarship for fall 2027")
    assert decision["route"] == "work"
    assert decision["requires_approval"] is True


def test_vague_scholarship_stays_in_chat_until_it_can_be_scoped():
    decision = automatic_work_decision("Apply for a scholarship")
    assert decision["route"] == "chat"
    assert decision["reason"] == "missing_information"
    assert "scholarship or program" in decision["missing"]
    assert "term or deadline" in decision["missing"]


def test_finance_trade_still_requires_approval():
    decision = automatic_work_decision("Buy NVDA for my portfolio")
    assert decision["route"] == "work"
    assert decision["requires_approval"] is True


def test_missing_booking_inputs_reach_the_answering_context(registered_user, db_session, monkeypatch):
    from types import SimpleNamespace

    from app.services import chat_service

    monkeypatch.setattr(chat_service, "save_message", lambda **kwargs: None)
    monkeypatch.setattr(chat_service, "load_chat_history", lambda **kwargs: [])
    monkeypatch.setattr(chat_service, "search_memories", lambda *args: [])
    monkeypatch.setattr(chat_service, "search_documents", lambda *args: [])
    monkeypatch.setattr(chat_service, "create_plan", lambda *args: {})
    captured = {}

    from dataclasses import dataclass

    @dataclass
    class Prepared:
        prompt: str

    def prepare(message, **kwargs):
        captured.update(kwargs)
        return Prepared(prompt="prepared")

    monkeypatch.setattr(chat_service.falcon_own_module, "prepare", prepare)
    request = SimpleNamespace(
        chat_id=999999,
        message="Book a hotel for me",
        incognito=False,
        mode="chat",
        provider=None,
        model=None,
        web_enabled=False,
        actions=[],
        finance_symbol=None,
        news_story_id=None,
    )
    messages, memories, knowledge, prompt, prepared = chat_service._prepare_chat_context(
        request, registered_user["username"], db_session,
    )
    decision = captured["extra"]["work_routing_decision"]
    assert decision["reason"] == "missing_information"
    assert decision["missing"] == [
        "destination", "check-in date", "stay length or check-out date", "occupancy", "budget",
    ]
    assert "FALCON WORK ADMISSION GATE" in prompt
    assert "destination" in prompt
    assert "Do not invent a reservation" in prompt
    assert prepared.prompt == prompt
