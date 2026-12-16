import pytest

from app.services.assistant.ask import is_ticket_action


@pytest.mark.parametrize(
    "question",
    [
        "can you create a new ticket",
        "create a ticket for the printer",
        "Please raise a ticket for the VPN outage",
        "I want to update ticket 4",
        "assign ticket 4 to John",
        "add a comment to ticket 4",
    ],
)
def test_requests_to_act_on_a_ticket_are_routed_to_the_model(question):
    assert is_ticket_action(question) is True


@pytest.mark.parametrize(
    "question",
    [
        "How do I create a ticket?",
        "What all my tickets are open",
        "Which statuses can a ticket have?",
        "Hi",
        "A user says they can't see their ticket. What should I check?",
    ],
)
def test_questions_about_tickets_stay_with_the_knowledge_base(question):
    assert is_ticket_action(question) is False
