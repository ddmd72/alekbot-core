"""The pieces of new text a run brings (`domain/run_inputs.py`): the kind lines are read by the ranker and the main
model, so each is pinned once."""
from datetime import datetime, timezone

import pytest

from src.domain.project_inbox import InboxAddressee, InboxItem, InboxSource, InboxSourceKind, InboxWhose, items_to_context
from src.domain.project_inbox_texts import inbox_source_phrase
from src.domain.run_inputs import (
    InputShape, RunInput, checkpoint_input, draft_press_input, email_batch_input, owner_text_input,
    outside_item_count, relayed_input, run_start_inputs, sender_note_input, tool_result_input,
)

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


def _item(item_id, whose, source, text, quoted="", minute=0):
    return InboxItem(item_id=item_id, user_id="u", account_id="a", addressee=InboxAddressee(ref="garden-shed"),
                     source=source, whose=whose, quoted_owner_words=quoted, text=text,
                     created_at=NOW.replace(minute=minute))


MAIN = InboxSource(kind=InboxSourceKind.MAIN_CHAT, turn_id="t1")
SHED_PROJECT = InboxSource(kind=InboxSourceKind.PROJECT, ref="garden-shed", turn_id="t2")
RELAYED = _item("r1", InboxWhose.OWNER_WORDS, MAIN, "Booked.", quoted="Book the car service for Nov 5.")
NOTE = _item("n1", InboxWhose.SENDER_JUDGEMENT, SHED_PROJECT, "The felt supplier offers a second roll at half price.",
             minute=1)


class TestConstructors:
    def test_owner_text(self):
        got = owner_text_input("The roofing felt is ordered, 10 m².")
        assert (got.shape, got.value, got.kind, got.text) == (
            InputShape.OWNER_TEXT, "owner-message", "owner message", "The roofing felt is ordered, 10 m².")

    def test_relayed_words(self):
        got = relayed_input(RELAYED)
        assert (got.shape, got.value, got.kind, got.text) == (
            InputShape.RELAYED_WORDS, "owner-message", "owner message, relayed from the main chat",
            "Book the car service for Nov 5.")

    def test_sender_note(self):
        got = sender_note_input(NOTE)
        assert (got.shape, got.value, got.kind, got.text) == (
            InputShape.SENDER_NOTE, None, "note handed over from project garden-shed", NOTE.text)

    def test_checkpoint(self):
        got = checkpoint_input("Shed roof before the rain", "Check whether the felt arrived and the roof is fixed.")
        assert (got.shape, got.value, got.kind) == (InputShape.CHECKPOINT, "checkpoint-due", "reminder fallen due")
        assert got.text == "Shed roof before the rain\n\nCheck whether the felt arrived and the roof is fixed."

    def test_draft_press(self):
        got = draft_press_input("Brief saved: the shed stands and locks by June.", ["goal: shed stands by June"])
        assert (got.shape, got.value, got.kind) == (
            InputShape.DRAFT_PRESS, "owner-message", "owner message, a button pressed on a proposal")
        assert got.text == "Brief saved: the shed stands and locks by June.\ngoal: shed stands by June"

    def test_email_batch(self):
        got = email_batch_input([{"from": "supplier@example.com", "subject": "Roofing felt shipped"},
                                 {"from": "supplier@example.com", "subject": "Invoice"}])
        assert (got.shape, got.value, got.kind) == (InputShape.EMAIL_BATCH, None, "emails brought for review")
        assert '"subject": "Roofing felt shipped"' in got.text and got.text.startswith("[\n  {")

    @pytest.mark.parametrize("value, kind", [
        ("file-read", "file read in the turn"), ("worker-result", "outside worker's result"),
        ("web-search", "web search result"), ("specialist-answer", "specialist's answer"),
    ])
    def test_tool_result(self, value, kind):
        got = tool_result_input(value, "The felt arrived.")
        assert (got.shape, got.value, got.kind) == (InputShape.TOOL_RESULT, value, kind)

    def test_tool_result_refuses_a_non_input(self):
        with pytest.raises(ValueError):
            tool_result_input("owner-text", "x")

    @pytest.mark.parametrize("item, phrase", [
        (_item("a", InboxWhose.SENDER_JUDGEMENT, MAIN, "x"), "the main chat"),
        (NOTE, "project garden-shed"),
        (_item("b", InboxWhose.SENDER_JUDGEMENT, InboxSource(kind=InboxSourceKind.VOICE, turn_id="t"), "x"),
         "a voice call"),
        (_item("c", InboxWhose.SENDER_JUDGEMENT,
               InboxSource(kind=InboxSourceKind.BACKGROUND, ref="background:execute_reminder", turn_id="t"), "x"),
         "a background run: background:execute_reminder"),
    ])
    def test_source_phrase(self, item, phrase):
        assert inbox_source_phrase(item) == phrase


class TestPostInit:
    @pytest.mark.parametrize("kwargs", [
        dict(shape=InputShape.OWNER_TEXT, value=None, kind="k", text="t"),
        dict(shape=InputShape.CHECKPOINT, value="owner-message", kind="k", text="t"),
        dict(shape=InputShape.TOOL_RESULT, value="owner-message", kind="k", text="t"),
        dict(shape=InputShape.CHECKPOINT, value=None, kind="", text="t"),
        dict(shape=InputShape.CHECKPOINT, value=None, kind="a\nb", text="t"),
        dict(shape=InputShape.CHECKPOINT, value=None, kind="a · b", text="t"),
        dict(shape=InputShape.CHECKPOINT, value=None, kind="k", text="  \n"),
    ])
    def test_refusals(self, kwargs):
        with pytest.raises(ValueError):
            RunInput(**kwargs)


class TestRunStartInputs:
    def test_order_on_an_owner_turn(self):
        emails = [{"from": "supplier@example.com", "subject": "Roofing felt shipped"}]
        context = {"project_inbox": items_to_context([RELAYED, NOTE]), "email_for_triage": emails}
        got = run_start_inputs(owner_text="The roofing felt is ordered, 10 m².", owner_turn=True, context=context)
        assert [i.shape for i in got] == [InputShape.OWNER_TEXT, InputShape.RELAYED_WORDS, InputShape.SENDER_NOTE,
                                          InputShape.EMAIL_BATCH]

    def test_blank_owner_text_gives_no_owner_piece(self):
        assert run_start_inputs(owner_text=" \n", owner_turn=True, context={}) == ()

    def test_nine_held_items_give_eight(self):
        items = [_item(f"i{n}", InboxWhose.SENDER_JUDGEMENT, MAIN, f"Note {n}", minute=n) for n in range(9)]
        got = run_start_inputs(owner_text="", owner_turn=True, context={"project_inbox": items_to_context(items)})
        assert len(got) == 8 and got[-1].text == "Note 7"

    def test_a_background_run_has_no_owner_text_and_no_inbox_piece(self):
        context = {"project_inbox": items_to_context([RELAYED]), "email_for_triage": "not a list"}
        assert run_start_inputs(owner_text="ignored", owner_turn=False, context=context) == ()


@pytest.mark.parametrize("command, refused, shape, kind", [
    (False, False, InputShape.DRAFT_PRESS, "owner message, a button pressed on a proposal"),
    (False, True, InputShape.DRAFT_PRESS_REFUSED, "owner message, a button pressed on a proposal"),
    (True, False, InputShape.DRAFT_COMMAND, "owner message, a `$project` command"),
    (True, True, InputShape.DRAFT_COMMAND_REFUSED, "owner message, a `$project` command"),
])
def test_the_draft_input_has_a_shape_and_kind_per_act_and_outcome(command, refused, shape, kind):
    got = draft_press_input("label", ["line"], command=command, refused=refused)
    assert (got.shape, got.value, got.kind, got.text) == (shape, "owner-message", kind, "label\nline")


class TestOutsideItemCount:
    """The items the many-items event counts: what the run takes in from outside at its start, by the cut
    `run_start_inputs` applies (at most eight inbox items on the owner's turn, each email of the batch)."""
    EMAIL = {"from": "supplier@example.com", "subject": "Roofing felt shipped"}

    @staticmethod
    def _held(n):
        return items_to_context([_item(f"i{k}", InboxWhose.SENDER_JUDGEMENT, MAIN, f"Note {k}", minute=k)
                                 for k in range(n)])

    @pytest.mark.parametrize("owner_turn, inbox, emails, expected", [
        (True, 0, 0, 0),
        (True, 3, 2, 5),          # inbox items and emails add up
        (True, 9, 0, 8),          # only the eight the turn shows
        (True, 9, 3, 11),
        (False, 4, 0, 0),         # no inbox is shown outside the owner's turn
        (False, 0, 6, 6),         # the email review's batch, one item per email
    ])
    def test_the_count(self, owner_turn, inbox, emails, expected):
        context = {"project_inbox": self._held(inbox), "email_for_triage": [self.EMAIL] * emails}
        assert outside_item_count(owner_turn=owner_turn, context=context) == expected

    def test_a_malformed_batch_and_an_empty_context_are_no_items(self):
        assert outside_item_count(owner_turn=True, context={"email_for_triage": "not a list"}) == 0
        assert outside_item_count(owner_turn=True, context={}) == 0


def test_a_checkpoint_carries_the_checkpoint_due_input_value():
    from src.domain.moment_vocabulary import INPUTS
    from src.domain.run_inputs import SHAPE_VALUES
    got = checkpoint_input("Shed roof before the rain", "Check whether the felt arrived.")
    assert got.value == "checkpoint-due" and got.value in INPUTS
    assert SHAPE_VALUES[InputShape.CHECKPOINT] == frozenset({"checkpoint-due"})
