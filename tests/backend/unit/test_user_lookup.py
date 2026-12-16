from app.services.user_lookup import people_query


def test_a_name_or_email_is_a_person_lookup():
    assert people_query("john") == "john"
    assert people_query("  John   Smith ") == "John Smith"
    assert people_query("assign to john") == "john"
    assert people_query("john.smith@example.com") == "john.smith@example.com"


def test_a_question_is_not_a_person_lookup():
    assert people_query("What statuses can a ticket have?") is None
    assert people_query("ticket lifecycle") is None
    assert people_query("how do I reset a password") is None
