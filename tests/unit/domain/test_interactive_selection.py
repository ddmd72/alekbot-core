"""The picker's rules: the one multi-number reply rule (shared with the owner inbox digest) and the selection's rows."""
import pytest
from pydantic import ValidationError

from src.domain.interactive_binding import InteractiveBinding
from src.domain.interactive_selection import MAX_ROWS, InteractiveSelection, SelectionRow, numbers_in_reply

BINDING = InteractiveBinding(kind="owner_inbox_pick", id="p1")


def selection(count: int = 3, all_word: str = "all") -> InteractiveSelection:
    rows = tuple(SelectionRow(id=f"type_{n}", label=f"Kind {n} ({n})") for n in range(1, count + 1))
    return InteractiveSelection(prompt="Pick", rows=rows, confirm_label="OK", binding=BINDING, all_word=all_word)


@pytest.mark.parametrize("text,count,expected", [
    ("1 3", 3, (1, 3)),
    ("1,3", 3, (1, 3)),
    ("1, 3.", 3, (1, 3)),
    ("`2`", 3, (2,)),
    ("3 3 1", 3, (3, 1)),
    ("  2  ", 3, (2,)),
    ("0", 3, None),
    ("4", 3, None),
    ("two", 3, None),
    ("", 3, None),
    ("1 two", 3, None),
    ("1 4", 3, None),
    ("١", 3, None),
])
def test_numbers_in_reply(text, count, expected):
    assert numbers_in_reply(text, count) == expected


def test_rows_for_reply_by_numbers():
    assert selection().rows_for_reply("3 1") == ("type_3", "type_1")
    assert selection().rows_for_reply("9") is None
    assert selection().rows_for_reply("later") is None


def test_rows_for_reply_by_the_all_word_in_any_case():
    assert selection().rows_for_reply("ALL") == ("type_1", "type_2", "type_3")
    assert selection().rows_for_reply("`All.`") == ("type_1", "type_2", "type_3")
    assert selection(all_word="").rows_for_reply("all") is None


def test_numbered_rows_start_at_one_in_order():
    assert [(n, row.id) for n, row in selection(2).numbered_rows()] == [(1, "type_1"), (2, "type_2")]


def test_one_to_ten_rows_and_unique_ids_are_enforced():
    assert len(selection(MAX_ROWS).rows) == MAX_ROWS
    with pytest.raises(ValidationError):
        selection(MAX_ROWS + 1)
    with pytest.raises(ValidationError):
        InteractiveSelection(prompt="Pick", rows=(), confirm_label="OK", binding=BINDING)
    twin = SelectionRow(id="same", label="A")
    with pytest.raises(ValidationError):
        InteractiveSelection(prompt="Pick", rows=(twin, SelectionRow(id="same", label="B")), confirm_label="OK",
                             binding=BINDING)
