"""Ticket-level authorization: the single source of truth for "who may touch a ticket".

Every entry point (REST routers today, MCP tools later) must go through these helpers
via ``ticket_service`` so the rule cannot drift between them.

Rule: a user may access a ticket if they are an admin, the creator, or the assignee.
"""

from sqlalchemy import ColumnElement, or_, true

from app.exceptions import AppError
from app.models import Ticket, User
from app.models.enums import UserRole


def can_access_ticket(user: User, ticket: Ticket) -> bool:
    if user.role == UserRole.ADMIN:
        return True
    return user.id in (ticket.created_by_id, ticket.assigned_to_id)


def ensure_ticket_access(user: User, ticket: Ticket) -> None:
    """Raise 404 if ``user`` may not access ``ticket``.

    Deliberately identical to the "ticket does not exist" error (same code and message
    format) so callers cannot probe sequential IDs to learn which tickets exist.
    """
    if not can_access_ticket(user, ticket):
        raise AppError(
            error="not_found",
            message=f"Ticket {ticket.id} not found",
            status_code=404,
        )


def visible_tickets_clause(user: User) -> ColumnElement[bool]:
    """SQL filter matching ``can_access_ticket`` — use it on every list/search query."""
    if user.role == UserRole.ADMIN:
        return true()
    return or_(Ticket.created_by_id == user.id, Ticket.assigned_to_id == user.id)
