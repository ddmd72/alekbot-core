"""The items a fold's answer asks to have written to the records of the project's type (`project_fold.parse_type_writes`), the
folded turns that type's half is told of (`project_fold_inputs.fold_turns`), and what a stored turn says of how the owner's
words came (`ProjectTurnDraft.spoken`; PROJECT_CHANNELS_RFC §5.5). Every value is invented."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.coaching_hooks import FoldTurn
from src.domain.project import ProjectTurn, ProjectTurnDraft, TurnKind
from src.domain.project_fold import (
    RECORD_WRITES_MAX, TYPE_WRITE_QUOTE_MAX, TYPE_WRITES_MAX, FoldWrite, parse_fold_output, parse_type_writes, without_type_writes)
from src.domain.project_fold_inputs import fold_turns
from tests.unit.services.test_project_fold_task import _fold

AT = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)
ITEM = {"turn": 4, "kind": "toy", "quote": "a toy quote", "why": "a toy reason"}


def test_an_item_keeps_its_place_and_every_key_that_only_the_type_reads():
    items = [{**ITEM, "quote": "  a toy quote ", "side": "left", "deep": [[1], {"x": None}]}, {**ITEM, "turn": 5}]
    assert parse_type_writes(items) == ((
        FoldWrite(1, 4, "toy", "a toy quote", "a toy reason", {"side": "left", "deep": [[1], {"x": None}]}),
        FoldWrite(2, 5, "toy", "a toy quote", "a toy reason", {})), 0)


@pytest.mark.parametrize("raw", [
    "toy", {"turn": 4}, 7, True, [None], ["toy"], [[ITEM]], [{}], [{**ITEM, "turn": True}], [{**ITEM, "turn": "4"}],
    [{**ITEM, "turn": 4.0}], [{**ITEM, "quote": " "}], [{**ITEM, "quote": "x" * (TYPE_WRITE_QUOTE_MAX + 1)}],
    [{**ITEM, "kind": None}], [{**ITEM, "why": ""}], [{k: v for k, v in ITEM.items() if k != "why"}]])
def test_a_wrong_shape_is_one_dropped_item_and_the_fold_is_read_as_without_it(raw):
    assert parse_type_writes(raw) == ((), 1)
    read, plain = parse_fold_output(json.dumps(_fold(type_writes=raw))), parse_fold_output(json.dumps(_fold()))
    assert (read.type_writes, read.type_writes_dropped) == ((), 1)
    assert without_type_writes(read, {})[0] == plain == without_type_writes(plain, {})[0]


def test_the_good_items_stand_beside_a_bad_one_and_only_the_first_are_read():
    assert [w.place for w in parse_type_writes([ITEM, "toy", ITEM])[0]] == [1, 3]
    writes, dropped = parse_type_writes([ITEM] * (TYPE_WRITES_MAX + 3))
    assert (len(writes), dropped) == (TYPE_WRITES_MAX, 3)
    assert parse_type_writes(None) == parse_type_writes([]) == ((), 0)


# ----------------------------------------------------------------------------- the folded turns


def _turn(n, kind=TurnKind.OWNER, **over):
    given = {"kind": kind, "created_at": AT + timedelta(minutes=n), "text": f"words {n}", "answer": f"answer {n}",
             "started_at": AT if kind is TurnKind.OWNER else None, "seq": n, "turn_id": f"t-{n}", **over}
    return ProjectTurn(**given)


def test_only_words_known_to_have_been_typed_are_and_only_the_owner_has_words():
    turns = [_turn(1, spoken=False, message_at=AT), _turn(2, spoken=True), _turn(3), _turn(4, TurnKind.BACKGROUND),
             _turn(5, TurnKind.MEMBER, author_user_id="u2", author_display_name="Toy Member")]
    told = fold_turns(turns)
    assert told[0] == FoldTurn(1, "t-1", AT, True, "words 1", "answer 1")
    assert [(t.number, t.typed, t.words) for t in told[1:]] == [(2, False, "words 2"), (3, False, "words 3"), (4, False, "")]
    assert told[1].at == AT + timedelta(minutes=2)


def test_a_turn_that_does_not_know_how_its_words_came_is_written_without_the_field():
    """The stored turn is the one every earlier revision reads (`extra="forbid"`)."""
    draft = ProjectTurnDraft(kind=TurnKind.OWNER, created_at=AT, started_at=AT, text="words")
    assert "spoken" not in draft.model_dump() and "spoken" not in draft.model_dump(mode="json")
    for spoken in (True, False):
        dumped = draft.model_copy(update={"spoken": spoken}).model_dump()
        assert dumped["spoken"] is spoken and ProjectTurnDraft(**dumped).spoken is spoken
        assert {k: v for k, v in dumped.items() if k != "spoken"} == draft.model_dump()


def test_only_an_owner_turn_says_how_its_words_came():
    with pytest.raises(ValueError, match="only an owner turn says how its words came"):
        ProjectTurnDraft(kind=TurnKind.BACKGROUND, created_at=AT, text="words", spoken=False)


@pytest.mark.parametrize("text, typed", [
    ("> a toy line\nand mine", False), ("mine\n&gt; a toy line", False), ("&gt;&gt;&gt; a toy line", False),
    ("5 > 3 as I see it", True), ("5 &gt; 3 as I see it", True)])
def test_a_message_that_quotes_another_is_not_all_typed_and_the_tools_of_the_turn_are_told(text, typed):
    [told] = fold_turns([_turn(1, spoken=False, text=text, tool_activity="Tool call: toy({})")])
    assert (told.typed, told.words, told.tools) == (typed, text, "Tool call: toy({})")


# ----------------------------------------------------------------------------- the items that name a record


NAMED = {"record": " ev-1 ", "kind": "toy", "why": "toy reason", "value": "x"}


def test_an_item_that_names_a_record_needs_no_turn_and_has_a_cap_of_its_own():
    [read], dropped = parse_type_writes([NAMED])
    assert (read, dropped) == (FoldWrite(1, 0, "toy", "", "toy reason", {"value": "x"}, "ev-1"), 0)
    many = [ITEM] * (TYPE_WRITES_MAX + 1) + [NAMED] * (RECORD_WRITES_MAX + 2)
    writes, dropped = parse_type_writes(many)
    assert sum(1 for w in writes if w.record) == RECORD_WRITES_MAX and len(writes) == RECORD_WRITES_MAX + TYPE_WRITES_MAX
    assert dropped == 3


@pytest.mark.parametrize("over", [{"record": ""}, {"record": 7}, {"why": " "}, {"kind": None}])
def test_an_item_that_names_a_record_badly_is_dropped(over):
    assert parse_type_writes([{**NAMED, **over}]) == ((), 1)
