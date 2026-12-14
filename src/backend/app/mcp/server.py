"""Ticket tools over stdio, for a parent process that already authenticated the user.

The parent sets two environment variables before it starts this process. The tools
do not accept them as arguments, so a model cannot choose whose tickets to touch
or which conversation a confirmation belongs to.

    MCP_USER_ID          database id of the authenticated user
    MCP_CONVERSATION_ID  id of the current conversation

Reads run immediately. create_ticket, update_ticket_status and add_ticket_comment
only store a proposal. confirm_action applies it; cancel_action drops it.

    python -m app.mcp.server
"""

import os
from collections.abc import Callable

from mcp.server.fastmcp import FastMCP

from app.database import SessionLocal
from app.exceptions import AppError
from app.models import TicketStatus, User
from app.services import pending_actions, ticket_service
from app.services.priority_labels import LABEL_TO_PRIORITY

mcp = FastMCP("support-tickets")


def _fail(exc: AppError) -> dict:
    return {"ok": False, "error": exc.error, "message": exc.message}


def _call(fn: Callable) -> dict:
    db = SessionLocal()
    try:
        return fn(db)
    except AppError as exc:
        db.rollback()
        return _fail(exc)
    except Exception:
        db.rollback()
        return {"ok": False, "error": "tool_failed", "message": "The tool could not complete the request"}
    finally:
        db.close()


def _actor(db) -> User:
    raw = os.environ.get("MCP_USER_ID", "").strip()
    if not raw.isdigit():
        raise AppError(error="unauthorized", message="No authenticated user for this tool", status_code=401)
    user = db.get(User, int(raw))
    if user is None:
        raise AppError(error="unauthorized", message="No authenticated user for this tool", status_code=401)
    return user


def _conversation() -> str:
    value = os.environ.get("MCP_CONVERSATION_ID", "").strip()
    if not value:
        raise AppError(error="unauthorized", message="No conversation for this tool", status_code=401)
    return value


def _ticket_brief(ticket) -> dict:
    return {
        "id": ticket.id,
        "title": ticket.title,
        "description": ticket.description,
        "priority": ticket.priority.value,
        "priority_label": ticket.priority_label,
        "status": ticket.status.value,
    }


@mcp.tool()
def search_tickets(query: str = "", status: str = "") -> dict:
    """Search tickets the current user is allowed to see. query matches the title."""

    def run(db):
        actor = _actor(db)
        parsed = TicketStatus(status) if status else None
        tickets = ticket_service.list_tickets(db, actor, status=parsed, search=query or None)
        return {"ok": True, "tickets": [_ticket_brief(t) for t in tickets]}

    try:
        if status and status not in {item.value for item in TicketStatus}:
            raise AppError(error="validation_error", message=f"Unknown status {status}", status_code=422)
        return _call(run)
    except AppError as exc:
        return _fail(exc)


@mcp.tool()
def get_ticket(ticket_id: int) -> dict:
    """Read one ticket the current user may access. An inaccessible ticket is not found."""

    def run(db):
        ticket = ticket_service.get_ticket(db, _actor(db), ticket_id)
        brief = _ticket_brief(ticket)
        brief["comments"] = [{"id": c.id, "message": c.message} for c in ticket.comments]
        return {"ok": True, "ticket": brief}

    return _call(run)


@mcp.tool()
def create_ticket(title: str, description: str, priority_label: str) -> dict:
    """Propose a ticket. Nothing is created until confirm_action is called with the returned id.

    priority_label is P1, P2, P3 or P4. P1 and P2 are both stored as high, and the label is kept.
    """

    def run(db):
        if priority_label not in LABEL_TO_PRIORITY:
            raise AppError(
                error="validation_error",
                message="priority_label must be P1, P2, P3 or P4",
                status_code=422,
            )
        return pending_actions.propose(
            db,
            _actor(db),
            _conversation(),
            "create_ticket",
            {
                "title": title,
                "description": description,
                "priority": LABEL_TO_PRIORITY[priority_label].value,
                "priority_label": priority_label,
            },
        )

    return _call(run)


@mcp.tool()
def update_ticket_status(ticket_id: int, status: str) -> dict:
    """Propose a status change. It is applied only after confirm_action."""

    def run(db):
        if status not in {item.value for item in TicketStatus}:
            raise AppError(error="validation_error", message=f"Unknown status {status}", status_code=422)
        ticket_service.get_ticket(db, _actor(db), ticket_id)
        return pending_actions.propose(
            db,
            _actor(db),
            _conversation(),
            "change_status",
            {"ticket_id": ticket_id, "status": status},
        )

    return _call(run)


@mcp.tool()
def add_ticket_comment(ticket_id: int, message: str) -> dict:
    """Propose a comment. It is saved only after confirm_action."""

    def run(db):
        if not message.strip():
            raise AppError(error="validation_error", message="Comment must not be blank", status_code=422)
        ticket_service.get_ticket(db, _actor(db), ticket_id)
        return pending_actions.propose(
            db,
            _actor(db),
            _conversation(),
            "add_comment",
            {"ticket_id": ticket_id, "message": message},
        )

    return _call(run)


@mcp.tool()
def confirm_action(pending_id: str) -> dict:
    """Apply a proposal made in this conversation by the current user."""

    def run(db):
        return pending_actions.confirm(db, _actor(db), _conversation(), pending_id)

    return _call(run)


@mcp.tool()
def cancel_action(pending_id: str) -> dict:
    """Drop a proposal. The ticket is left unchanged."""

    def run(db):
        return pending_actions.cancel(db, _actor(db), _conversation(), pending_id)

    return _call(run)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()


def tool_names() -> list[str]:
    """Names registered on this server. Used by tests and by whoever launches the process."""
    import asyncio

    tools = asyncio.run(mcp.list_tools())
    return [tool.name for tool in tools]
