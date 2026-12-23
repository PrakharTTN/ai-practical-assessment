import pytest

from app.models import TicketStatus
from app.services.ticket_state_machine import ALLOWED_TRANSITIONS, explain_transition, explained_error

S = TicketStatus


@pytest.mark.parametrize(
    ("current", "target", "expected"),
    [
        (
            S.OPEN,
            S.CLOSED,
            "A ticket that is open can't go straight to closed. "
            "It moves one step at a time: open → in progress → resolved → closed. "
            "The next step from open is cancelled or in progress.",
        ),
        (
            S.OPEN,
            S.RESOLVED,
            "A ticket that is open can't go straight to resolved. "
            "It moves one step at a time: open → in progress → resolved. "
            "The next step from open is cancelled or in progress.",
        ),
        (
            S.IN_PROGRESS,
            S.OPEN,
            "A ticket that is in progress can't be changed to open. "
            "From in progress it can only move to cancelled or resolved.",
        ),
        (S.CLOSED, S.OPEN, "The ticket is closed, which is final, so it can't be changed to open."),
        (S.CANCELLED, S.IN_PROGRESS, "The ticket is cancelled, which is final, so it can't be changed to in progress."),
        (S.OPEN, S.OPEN, "The ticket is already open."),
    ],
)
def test_the_refusal_says_what_the_ticket_can_do(current, target, expected):
    assert explain_transition(current, target) == expected


def test_the_explanation_never_shows_status_codes():
    for current in S:
        for target in S:
            assert "_" not in explain_transition(current, target)


def test_the_explained_error_keeps_the_api_error_code():
    error = explained_error(S.OPEN, S.CLOSED)
    assert error.error == "invalid_status_transition"
    assert error.status_code == 400
    assert error.extra == {"current_status": "open", "requested_status": "closed"}


def test_explaining_does_not_change_the_allowed_transitions():
    assert ALLOWED_TRANSITIONS == {
        S.OPEN: {S.IN_PROGRESS, S.CANCELLED},
        S.IN_PROGRESS: {S.RESOLVED, S.CANCELLED},
        S.RESOLVED: {S.CLOSED},
        S.CLOSED: set(),
        S.CANCELLED: set(),
    }
