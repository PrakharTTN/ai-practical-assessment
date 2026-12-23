from app.exceptions import AppError
from app.models import Ticket, TicketStatus


ALLOWED_TRANSITIONS: dict[TicketStatus, set[TicketStatus]] = {
    TicketStatus.OPEN: {TicketStatus.IN_PROGRESS, TicketStatus.CANCELLED},
    TicketStatus.IN_PROGRESS: {TicketStatus.RESOLVED, TicketStatus.CANCELLED},
    TicketStatus.RESOLVED: {TicketStatus.CLOSED},
    TicketStatus.CLOSED: set(),
    TicketStatus.CANCELLED: set(),
}


class InvalidStatusTransitionError(AppError):
    def __init__(self, current_status: str, requested_status: str) -> None:
        super().__init__(
            error="invalid_status_transition",
            message=f"Cannot transition from '{current_status}' to '{requested_status}'",
            status_code=400,
            current_status=current_status,
            requested_status=requested_status,
        )


def validate_transition(current: TicketStatus, target: TicketStatus) -> None:
    if current == target:
        raise InvalidStatusTransitionError(current.value, target.value)
    allowed = ALLOWED_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise InvalidStatusTransitionError(current.value, target.value)


def status_label(status: TicketStatus) -> str:
    """A status as a person would say it: 'in progress', not 'in_progress'."""
    return status.value.replace("_", " ")


def _shortest_path(current: TicketStatus, target: TicketStatus) -> list[TicketStatus] | None:
    """The fewest allowed steps from ``current`` to ``target``, or None when there is no way."""
    queue = [[current]]
    seen = {current}
    while queue:
        path = queue.pop(0)
        if path[-1] == target:
            return path
        for step in sorted(ALLOWED_TRANSITIONS.get(path[-1], set()), key=lambda s: s.value):
            if step not in seen:
                seen.add(step)
                queue.append([*path, step])
    return None


def explain_transition(current: TicketStatus, target: TicketStatus) -> str:
    """Why a status change is refused, and what the ticket can do instead. Plain words, no codes."""
    now, wanted = status_label(current), status_label(target)
    if current == target:
        return f"The ticket is already {now}."
    allowed = sorted(ALLOWED_TRANSITIONS.get(current, set()), key=lambda s: s.value)
    if not allowed:
        return f"The ticket is {now}, which is final, so it can't be changed to {wanted}."
    next_steps = " or ".join(status_label(s) for s in allowed)
    path = _shortest_path(current, target)
    if path is None:
        return f"A ticket that is {now} can't be changed to {wanted}. From {now} it can only move to {next_steps}."
    route = " → ".join(status_label(s) for s in path)
    return (
        f"A ticket that is {now} can't go straight to {wanted}. "
        f"It moves one step at a time: {route}. The next step from {now} is {next_steps}."
    )


def explained_error(current: TicketStatus, target: TicketStatus) -> AppError:
    """The refusal for the assistant: same error code and status as the API, with a helpful message."""
    return AppError(
        error="invalid_status_transition",
        message=explain_transition(current, target),
        status_code=400,
        current_status=current.value,
        requested_status=target.value,
    )


def apply_status_transition(ticket: Ticket, target: TicketStatus) -> Ticket:
    validate_transition(ticket.status, target)
    ticket.status = target
    return ticket
