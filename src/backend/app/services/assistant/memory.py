"""Short per-conversation memory for the assistant.

The recent turns of each chat panel are kept, together with the ticket lookups made in them, so a
follow-up such as "who is it assigned to?" can refer to the ticket just discussed.

- Keyed by (signed-in user id, conversation id). One user can never read another user's turns.
- Bounded: a fixed number of turns per conversation, a fixed number of conversations, and a time
  limit since each conversation's last turn.
- In-process only. It is lost when the backend restarts and is not shared between server workers.
"""

import threading
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

MAX_TURNS = 8
MAX_CONVERSATIONS = 500
TTL = timedelta(hours=2)
QUESTION_CHARS = 1000
ANSWER_CHARS = 600
NOTE_CHARS = 400


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str
    notes: tuple[str, ...]  # short records of the tool results behind the answer
    at: datetime


class ConversationMemory:
    def __init__(self, clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._turns: dict[tuple[int, str], deque[Turn]] = {}

    def add(
        self,
        user_id: int,
        conversation_id: str,
        question: str,
        answer: str,
        notes: Iterable[str] = (),
    ) -> None:
        now = self._clock()
        key = (user_id, conversation_id)
        turn = Turn(
            question=question[:QUESTION_CHARS],
            answer=answer[:ANSWER_CHARS],
            notes=tuple(note[:NOTE_CHARS] for note in notes),
            at=now,
        )
        with self._lock:
            self._purge(now)
            if key not in self._turns:
                if len(self._turns) >= MAX_CONVERSATIONS:
                    least_recent = min(self._turns, key=lambda k: self._turns[k][-1].at)
                    del self._turns[least_recent]
                self._turns[key] = deque(maxlen=MAX_TURNS)
            self._turns[key].append(turn)

    def recent(self, user_id: int, conversation_id: str) -> list[Turn]:
        key = (user_id, conversation_id)
        with self._lock:
            self._purge(self._clock())
            return list(self._turns.get(key, ()))

    def _purge(self, now: datetime) -> None:
        expired = [key for key, turns in self._turns.items() if now - turns[-1].at > TTL]
        for key in expired:
            del self._turns[key]


def render(turns: list[Turn]) -> str | None:
    """The conversation as plain text for the model, oldest first. None when there is nothing yet."""
    if not turns:
        return None
    blocks = []
    for turn in turns:
        lines = [f"User: {turn.question}", f"Assistant: {turn.answer}"]
        if turn.notes:
            lines.append("Lookups in that turn:")
            lines.extend(f"- {note}" for note in turn.notes)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


memory = ConversationMemory()
