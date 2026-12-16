"""Ticket operations shared by every caller (REST routers now, MCP tools later).

Each function takes the authenticated ``actor`` and enforces ticket-level authorization
before doing any work. Status changes still go through ``ticket_state_machine``.
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.exceptions import AppError
from app.models import Comment, Ticket, TicketPriority, TicketStatus, User
from app.schemas.ticket import TicketCreate, TicketUpdate
from app.services.priority_labels import priority_for_label
from app.services.ticket_policy import ensure_ticket_access, visible_tickets_clause
from app.services.ticket_state_machine import apply_status_transition


def _get_user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise AppError(
            error="not_found",
            message=f"User {user_id} not found",
            status_code=404,
        )
    return user


def _load_ticket_or_404(db: Session, ticket_id: int) -> Ticket:
    ticket = db.scalar(
        select(Ticket)
        .where(Ticket.id == ticket_id)
        .options(
            joinedload(Ticket.assignee),
            joinedload(Ticket.creator),
            joinedload(Ticket.comments).joinedload(Comment.author),
        )
    )
    if ticket is None:
        raise AppError(
            error="not_found",
            message=f"Ticket {ticket_id} not found",
            status_code=404,
        )
    return ticket


def get_ticket(db: Session, actor: User, ticket_id: int) -> Ticket:
    ticket = _load_ticket_or_404(db, ticket_id)
    ensure_ticket_access(actor, ticket)
    return ticket


def list_tickets(
    db: Session,
    actor: User,
    *,
    status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    search: str | None = None,
) -> list[Ticket]:
    stmt = (
        select(Ticket)
        .options(joinedload(Ticket.assignee), joinedload(Ticket.creator))
        .where(visible_tickets_clause(actor))
    )
    if status is not None:
        stmt = stmt.where(Ticket.status == status)
    if priority is not None:
        stmt = stmt.where(Ticket.priority == priority)
    if search:
        stmt = stmt.where(Ticket.title.ilike(f"%{search}%"))
    stmt = stmt.order_by(Ticket.created_at.desc())
    return list(db.scalars(stmt).unique().all())


def create_ticket(db: Session, actor: User, body: TicketCreate) -> Ticket:
    if body.assigned_to_id is not None:
        _get_user_or_404(db, body.assigned_to_id)

    priority = body.priority
    label = body.priority_label
    if label is not None:
        priority = priority_for_label(label)
    ticket = Ticket(
        title=body.title,
        description=body.description,
        priority=priority,
        priority_label=label,
        status=TicketStatus.OPEN,
        assigned_to_id=body.assigned_to_id,
        created_by_id=actor.id,
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return _load_ticket_or_404(db, ticket.id)


def update_ticket(db: Session, actor: User, ticket_id: int, body: TicketUpdate) -> Ticket:
    ticket = get_ticket(db, actor, ticket_id)
    updates = body.model_dump(exclude_unset=True)

    if not updates:
        raise AppError(
            error="validation_error",
            message="No fields provided to update",
            status_code=422,
        )

    if "assigned_to_id" in updates and updates["assigned_to_id"] is not None:
        _get_user_or_404(db, updates["assigned_to_id"])

    # Keep the stored label in step with the priority it describes.
    if "priority_label" in updates:
        label = updates.pop("priority_label")
        if label is not None:
            updates["priority"] = priority_for_label(label)
        updates["priority_label"] = label
    elif "priority" in updates:
        updates["priority_label"] = None

    for field, value in updates.items():
        setattr(ticket, field, value)
    ticket.updated_at = datetime.now(timezone.utc)

    db.commit()
    return _load_ticket_or_404(db, ticket_id)


def change_status(db: Session, actor: User, ticket_id: int, target: TicketStatus) -> Ticket:
    ticket = get_ticket(db, actor, ticket_id)
    apply_status_transition(ticket, target)
    ticket.updated_at = datetime.now(timezone.utc)
    db.commit()
    return _load_ticket_or_404(db, ticket_id)


def add_comment(db: Session, actor: User, ticket_id: int, message: str) -> Comment:
    get_ticket(db, actor, ticket_id)  # 404 / 403 check
    comment = Comment(
        ticket_id=ticket_id,
        message=message,
        created_by_id=actor.id,
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return db.scalar(
        select(Comment)
        .where(Comment.id == comment.id)
        .options(joinedload(Comment.author))
    )
