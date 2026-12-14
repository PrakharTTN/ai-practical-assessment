"""Confirmation gate for ticket changes.

A write is stored first and applied only when the same user confirms it from the
same conversation. The model cannot skip this: there is no path that writes a
ticket from a proposal alone.
"""

import json
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.exceptions import AppError
from app.models import PendingAction, TicketStatus, User
from app.schemas.ticket import TicketCreate
from app.services import ticket_service

PENDING_TTL = timedelta(minutes=30)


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
        return {"ticket_id": ticket.id, "priority": ticket.priority.value, "priority_label": ticket.priority_label}
    if action == "change_status":
        ticket = ticket_service.change_status(
            db, actor, int(payload["ticket_id"]), TicketStatus(payload["status"])
        )
        return {"ticket_id": ticket.id, "status": ticket.status.value}
    if action == "add_comment":
        comment = ticket_service.add_comment(db, actor, int(payload["ticket_id"]), payload["message"])
        return {"ticket_id": comment.ticket_id, "comment_id": comment.id}
    raise AppError(error="invalid_action", message=f"Unknown action {action}", status_code=400)


def _summary(action: str, payload: dict) -> str:
    if action == "create_ticket":
        return f"Create ticket \"{payload['title']}\" at {payload['priority_label']}"
    if action == "change_status":
        return f"Change ticket {payload['ticket_id']} to {payload['status']}"
    if action == "add_comment":
        return f"Add a comment on ticket {payload['ticket_id']}"
    return action
