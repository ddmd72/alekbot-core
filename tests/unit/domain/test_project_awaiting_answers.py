"""The awaiting-answers list's pure rules: the checked record call, the zone arithmetic of a check, the line renderer."""
from datetime import date, datetime, timezone

import pytest

from src.domain.project_awaiting_answers import (
    REFUSAL_NOTHING_GIVEN,
    AskDraft,
    Asked,
    AskEntry,
    draft_from_args,
    entry_id,
    entry_line,
    local_today,
    reminder_due,
)

TODAY = date(2026, 12, 7)
QUESTION = "Which roofing felt to order for the shed roof: bitumen or rubber"
WHY = "order it this week so the roof is fixed before the rain"


def _args(**over):
    base = {"asked": "owner", "question": QUESTION, "why": WHY}
    base.update(over)
    return base


def _entry(**over) -> AskEntry:
    base = dict(user_id="u1", slug="garden-shed", entry_id="A3", number=3, asked=Asked.OWNER, question=QUESTION,
                why=WHY, since=date(2026, 12, 1), created_at=datetime(2026, 12, 1, 9, tzinfo=timezone.utc))
    base.update(over)
    return AskEntry(**base)


def test_a_valid_call_becomes_a_draft_with_one_line_texts():
    draft = draft_from_args(_args(question="the hardware shop's\nprice  for 10 m² of roofing felt", asked="async-call",
                                  check_on="2026-12-08"), TODAY)
    assert draft == AskDraft(asked=Asked.ASYNC_CALL, question="the hardware shop's price for 10 m² of roofing felt",
                             why=WHY, check_on=date(2026, 12, 8))


@pytest.mark.parametrize("over, reason", [
    ({"asked": "other"}, "asked must be one of owner, async-call"),
    ({"asked": None}, "asked must be one of owner, async-call"),
    ({"question": None}, "question is missing or blank"),
    ({"question": " \n "}, "question is missing or blank"),
    ({"why": ""}, "why is missing or blank"),
    ({"question": "x" * 201}, "question is over 200 characters"),
    ({"why": "x " * 101}, "why is over 200 characters"),
    ({"check_on": "10.12.2026"}, "check_on must be a day as YYYY-MM-DD"),
    ({"check_on": "2026-13-40"}, "check_on must be a day as YYYY-MM-DD"),
    ({"check_on": 20261210}, "check_on must be a day as YYYY-MM-DD"),
    ({"check_on": "2026-12-07"}, "check_on must be later than today"),
    ({"check_on": "2026-12-06"}, "check_on must be later than today"),
])
def test_every_refusal_has_its_reason(over, reason):
    assert draft_from_args(_args(**over), TODAY) == reason


def test_a_call_with_nothing_given_is_told_the_log_is_listed_already():
    assert draft_from_args({}, TODAY) == REFUSAL_NOTHING_GIVEN
    assert draft_from_args({"asked": " ", "question": ""}, TODAY) == REFUSAL_NOTHING_GIVEN
    assert "already listed in this run" in REFUSAL_NOTHING_GIVEN


def test_tomorrow_and_a_blank_or_missing_check_are_accepted():
    assert draft_from_args(_args(check_on="2026-12-08"), TODAY).check_on == date(2026, 12, 8)
    assert draft_from_args(_args(check_on=""), TODAY).check_on is None
    assert draft_from_args(_args(check_on=None), TODAY).check_on is None


def test_a_text_of_exactly_the_limit_is_accepted():
    assert isinstance(draft_from_args(_args(question="q" * 200), TODAY), AskDraft)


def test_entry_id_and_line():
    assert entry_id(3) == "A3"
    assert entry_line(_entry()) == (
        f"A3 · asked owner · since 2026-12-01 — {QUESTION} — why: {WHY}")
    assert entry_line(_entry(check_on=date(2026, 12, 10))) == (
        f"A3 · asked owner · since 2026-12-01 · check on 2026-12-10 — {QUESTION} — why: {WHY}")


def test_reminder_due_is_nine_local_as_utc():
    day = date(2026, 12, 10)
    assert reminder_due(day, "Europe/Helsinki") == datetime(2026, 12, 10, 7, tzinfo=timezone.utc)
    assert reminder_due(day, "America/New_York") == datetime(2026, 12, 10, 14, tzinfo=timezone.utc)
    assert reminder_due(day, "Not/AZone") == datetime(2026, 12, 10, 9, tzinfo=timezone.utc)


def test_local_today_crosses_midnight_by_zone():
    now = datetime(2026, 12, 7, 22, 30, tzinfo=timezone.utc)
    assert local_today(now, "Europe/Helsinki") == date(2026, 12, 8)
    assert local_today(now, "America/New_York") == date(2026, 12, 7)
    assert local_today(now, "Not/AZone") == date(2026, 12, 7)
