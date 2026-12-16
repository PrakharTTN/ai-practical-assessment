"""Confirmation gate for ticket changes.

A write is stored first and applied only when the same user confirms it from the
same conversation. The model cannot skip this: there is no path that writes a
ticket from a proposal alone.
"""

import json
import uuid
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.exceptions import AppError
from app.models import PendingAction, TicketStatus, User
from app.schemas.ticket import TicketCreate, TicketUpdate
from app.services import ticket_service
from app.services.ticket_state_machine import InvalidStatusTransitionError, explained_error, status_label

PENDING_TTL = timedelta(minutes=30)


def ticket_changes(
    *,
    title: str | None,
    description: str | None,
    priority_label: str | None,
    assigned_to_id: int | None,
    unassign: bool,
) -> dict:
    """Validate a requested ticket update before it is stored as a proposal."""
    if unassign and assigned_to_id is not None:
        raise AppError(
            error="validation_error",
            message="Pass either assigned_to_id or unassign, not both",
            status_code=422,
        )
    changes: dict = {}
    if title is not None:
        changes["title"] = title
    if description is not None:
        changes["description"] = description
    if priority_label is not None:
        changes["priority_label"] = priority_label
    if assigned_to_id is not None:
        changes["assigned_to_id"] = assigned_to_id
    elif unassign:
        changes["assigned_to_id"] = None
    if not changes:
        raise AppError(error="validation_error", message="No fields provided to update", status_code=422)
    try:
        TicketUpdate.model_validate(changes)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise AppError(
            error="validation_error",
            message=f"{first['loc'][0]}: {first['msg']}",
            status_code=422,
        ) from exc
    return changes


def propose(db: Session, actor: User, conversation_id: str, action: str, payload: dict) -> dict:
    row = PendingAction(
        id=str(uuid.uuid4()),
        user_id=actor.id,
        conversation_id=conversation_id,
        action=action,
        payload=json.dumps(payload),
        status="pending",
    )
    db.add(row)
    db.commit()
    return {
        "ok": True,
        "pending_id": row.id,
        "action": action,
        "summary": _summary(action, payload),
        "requires_confirmation": True,
    }


def confirm(db: Session, actor: User, conversation_id: str, pending_id: str) -> dict:
    row = _load_owned(db, actor, conversation_id, pending_id)
    if row.status != "pending":
        raise AppError(
            error="already_resolved",
            message=f"This action is already {row.status}",
            status_code=409,
        )
    created = row.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created > PENDING_TTL:
        row.status = "expired"
        db.commit()
        raise AppError(error="expired", message="This confirmation has expired", status_code=409)

    payload = json.loads(row.payload)
    result = _apply(db, actor, row.action, payload)
    row.status = "executed"
    db.commit()
    return {"ok": True, "action": row.action, "result": result}


def cancel(db: Session, actor: User, conversation_id: str, pending_id: str) -> dict:
    row = _load_owned(db, actor, conversation_id, pending_id)
    if row.status != "pending":
        raise AppError(
            error="already_resolved",
            message=f"This action is already {row.status}",
            status_code=409,
        )
    row.status = "cancelled"
    db.commit()
    return {"ok": True, "pending_id": row.id, "status": "cancelled"}


def _load_owned(db: Session, actor: User, conversation_id: str, pending_id: str) -> PendingAction:
    row = db.get(PendingAction, pending_id)
    # Same response for a missing row, another user, or another conversation.
    if row is None or row.user_id != actor.id or row.conversation_id != conversation_id:
        raise AppError(error="not_found", message="Pending action not found", status_code=404)
    return row


def _apply(db: Session, actor: User, action: str, payload: dict) -> dict:
    if action == "create_ticket":
        ticket = ticket_service.create_ticket(db, actor, TicketCreate.model_validate(payload))
        return {
            "ticket_id": ticket.id,
            "priority": ticket.priority.value,
            "priority_label": ticket.priority_label,
            "assigned_to_id": ticket.assigned_to_id,
        }
    if action == "change_status":
        try:
            ticket = ticket_service.change_status(
                db, actor, int(payload["ticket_id"]), TicketStatus(payload["status"])
            )
        except InvalidStatusTransitionError as exc:
            # The ticket moved on between the proposal and the confirmation: say what it can do now.
            raise explained_error(
                TicketStatus(exc.extra["current_status"]), TicketStatus(exc.extra["requested_status"])
            ) from exc
        return {"ticket_id": ticket.id, "status": ticket.status.value}
    if action == "add_comment":
        comment = ticket_service.add_comment(db, actor, int(payload["ticket_id"]), payload["message"])
        return {"ticket_id": comment.ticket_id, "comment_id": comment.id}
    if action == "update_ticket":
        ticket = ticket_service.update_ticket(
            db, actor, int(payload["ticket_id"]), TicketUpdate.model_validate(payload["changes"])
        )
        return {
            "ticket_id": ticket.id,
            "priority": ticket.priority.value,
            "priority_label": ticket.priority_label,
            "assigned_to_id": ticket.assigned_to_id,
        }
    raise AppError(error="invalid_action", message=f"Unknown action {action}", status_code=400)


def describe(action: str, result: dict) -> str:
    """One sentence for the chat once a proposal has been applied."""
    if action == "create_ticket":
        return f"Created ticket {result['ticket_id']} at {result.get('priority_label') or result['priority']}."
    if action == "change_status":
        return f"Ticket {result['ticket_id']} is now {status_label(TicketStatus(result['status']))}."
    if action == "add_comment":
        return f"Comment added to ticket {result['ticket_id']}."
    if action == "update_ticket":
        return f"Ticket {result['ticket_id']} updated."
    return "Done."


def _summary(action: str, payload: dict) -> str:
    if action == "create_ticket":
        summary = f"Create ticket \"{payload['title']}\" at {payload['priority_label']}"
        if payload.get("assignee_email"):
            summary += f", assigned to {payload['assignee_name']} ({payload['assignee_email']})"
        return summary
    if action == "change_status":
        return f"Change ticket {payload['ticket_id']} to {status_label(TicketStatus(payload['status']))}"
    if action == "add_comment":
        return f"Add a comment on ticket {payload['ticket_id']}"
    if action == "update_ticket":
        parts = []
        for key, value in payload["changes"].items():
            if key == "description":
                parts.append("description")
            elif key == "assigned_to_id":
                if value is None:
                    parts.append("unassigned")
                else:
                    # A person, never a bare user id.
                    who = payload.get("assignee_name") or "a new assignee"
                    if payload.get("assignee_email"):
                        who += f" ({payload['assignee_email']})"
                    parts.append(f"assignee {who}")
            else:
                parts.append(f"{'priority' if key == 'priority_label' else key}: {value}")
        return f"Update ticket {payload['ticket_id']}: " + ", ".join(parts)
    return action
