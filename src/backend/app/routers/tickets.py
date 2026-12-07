import csv
import io
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.deps import get_current_user
from app.models import Ticket, TicketPriority, TicketStatus, User
from app.schemas.ticket import (
    CommentCreate,
    CommentOut,
    TicketCreate,
    TicketListOut,
    TicketOut,
    TicketStatusUpdate,
    TicketUpdate,
)
from app.services import ticket_service

router = APIRouter(prefix="/tickets", tags=["tickets"])


@router.get("", response_model=list[TicketListOut])
def list_tickets(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    search: str | None = Query(default=None, max_length=200),
) -> list[TicketListOut]:
    tickets = ticket_service.list_tickets(
        db, current_user, status=status, priority=priority, search=search
    )
    return [TicketListOut.model_validate(t) for t in tickets]


@router.post("", response_model=TicketOut, status_code=201)
def create_ticket(
    body: TicketCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> TicketOut:
    return TicketOut.model_validate(ticket_service.create_ticket(db, current_user, body))


@router.get("/export")
def export_tickets_csv(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> Response:
    tickets = db.scalars(
        select(Ticket)
        .where(Ticket.created_by_id == current_user.id)
        .options(joinedload(Ticket.assignee))
        .order_by(Ticket.created_at.desc())
    ).unique().all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "title",
            "description",
            "priority",
            "status",
            "assigned_to_email",
            "created_at",
            "updated_at",
        ]
    )
    for ticket in tickets:
        writer.writerow(
            [
                ticket.id,
                ticket.title,
                ticket.description,
                ticket.priority.value,
                ticket.status.value,
                ticket.assignee.email if ticket.assignee else "",
                ticket.created_at.isoformat(),
                ticket.updated_at.isoformat(),
            ]
        )

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=tickets_export.csv"},
    )


@router.get("/{ticket_id}", response_model=TicketOut)
def get_ticket(
    ticket_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> TicketOut:
    return TicketOut.model_validate(ticket_service.get_ticket(db, current_user, ticket_id))


@router.patch("/{ticket_id}", response_model=TicketOut)
def update_ticket(
    ticket_id: int,
    body: TicketUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> TicketOut:
    return TicketOut.model_validate(
        ticket_service.update_ticket(db, current_user, ticket_id, body)
    )


@router.patch("/{ticket_id}/status", response_model=TicketOut)
def update_ticket_status(
    ticket_id: int,
    body: TicketStatusUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> TicketOut:
    return TicketOut.model_validate(
        ticket_service.change_status(db, current_user, ticket_id, body.status)
    )


@router.post("/{ticket_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(
    ticket_id: int,
    body: CommentCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> CommentOut:
    return CommentOut.model_validate(
        ticket_service.add_comment(db, current_user, ticket_id, body.message)
    )
