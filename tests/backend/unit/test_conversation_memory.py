from datetime import datetime, timedelta, timezone

from app.services.assistant.memory import ANSWER_CHARS, MAX_TURNS, TTL, ConversationMemory, render

START = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)


class FakeClock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


def test_turns_are_kept_per_user_and_conversation():
    memory = ConversationMemory(clock=FakeClock())
    memory.add(1, "chat-a", "status of 723?", "Ticket 723 is open.")

    assert [t.question for t in memory.recent(1, "chat-a")] == ["status of 723?"]
    assert memory.recent(1, "chat-b") == []
    assert memory.recent(2, "chat-a") == []


def test_only_the_latest_turns_are_kept():
    memory = ConversationMemory(clock=FakeClock())
    for number in range(MAX_TURNS + 3):
        memory.add(1, "chat", f"question {number}", "answer")

    questions = [t.question for t in memory.recent(1, "chat")]
    assert len(questions) == MAX_TURNS
    assert questions[0] == "question 3"
    assert questions[-1] == f"question {MAX_TURNS + 2}"


def test_turns_expire_after_the_time_limit():
    clock = FakeClock()
    memory = ConversationMemory(clock=clock)
    memory.add(1, "chat", "old question", "old answer")

    clock.now = START + TTL + timedelta(seconds=1)

    assert memory.recent(1, "chat") == []


def test_long_answers_are_trimmed_before_they_are_kept():
    memory = ConversationMemory(clock=FakeClock())
    memory.add(1, "chat", "q", "x" * (ANSWER_CHARS + 500))

    assert len(memory.recent(1, "chat")[0].answer) == ANSWER_CHARS


def test_render_is_empty_without_turns():
    assert render([]) is None


def test_render_lists_turns_oldest_first_with_their_lookups():
    memory = ConversationMemory(clock=FakeClock())
    memory.add(1, "chat", "status of 723?", "Ticket 723 is open.", notes=['get_ticket {"ticket_id": 723} -> {}'])
    memory.add(1, "chat", "who is it assigned to?", "Nobody yet.")

    text = render(memory.recent(1, "chat"))

    assert text == (
        "User: status of 723?\n"
        "Assistant: Ticket 723 is open.\n"
        "Lookups in that turn:\n"
        '- get_ticket {"ticket_id": 723} -> {}\n'
        "\n"
        "User: who is it assigned to?\n"
        "Assistant: Nobody yet."
    )
