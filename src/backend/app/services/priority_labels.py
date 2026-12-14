"""Map the knowledge-base labels P1–P4 onto the three priorities the app stores.

P1 and P2 both become ``high``. The original label is stored separately so the
two are not collapsed.
"""

from app.models.enums import TicketPriority

LABEL_TO_PRIORITY = {
    "P1": TicketPriority.HIGH,
    "P2": TicketPriority.HIGH,
    "P3": TicketPriority.MEDIUM,
    "P4": TicketPriority.LOW,
}


def priority_for_label(label: str) -> TicketPriority:
    try:
        return LABEL_TO_PRIORITY[label]
    except KeyError as exc:
        raise ValueError(f"Unknown priority label {label}") from exc
