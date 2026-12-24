"""The part of Learning's `FOLD.md` on `type_writes` names exactly what is taken (COACHING_PLATFORM_RFC §5.7): the keys the
fold's parser reads, the kinds and the keys and values of each that the course's rules read. The text is read as it ships, so
a word renamed on either side is seen here."""
import re

import pytest

from src.domain.coaching_types.learning.fold_writes import ANSWER_KINDS, HEARD_A_DAY, KINDS, Refusal, judged
from src.domain.project_fold import _TYPE_WRITE_KEYS, TYPE_WRITES, TYPE_WRITES_MAX, parse_type_writes
from tests.support.fold_talk_kit import THINGS, item, row, talk
from tests.support.learning_kit import PACKAGES, word

NUMBERS = {"three": 3, "twenty": 20}
TEXT = PACKAGES.type_package("learning").fold_text
PART = TEXT.split(f"\n## What the record lacks: `{TYPE_WRITES}`\n", 1)[1].split("\n## ", 1)[0]
TICKED = re.compile(r"`([^`]+)`")
ROWS = (row(word("W1", text="toy uno")),)
TALK = talk(("I have toy uno here", "Toy pregunta?"))
# A value for each key whose values the table does not list.
GIVEN = {"word": "W1", "meaning": "toy sense", "item": "T1", "mistake": "TX1"}
QUOTES = {"heard": "Toy pregunta?"}


def _table():
    """kind -> {key: its values as the text lists them, () for none}: in the last column, parts divided by `;`, the keys
    before a colon and the values after it."""
    found = {}
    for line in PART.splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) != 3 or not cells[0].startswith("`") or cells[0] == "`kind`":
            continue
        keys = {}
        for part in cells[2].split(";"):
            names, _, values = part.partition(":")
            keys.update({name: tuple(TICKED.findall(values)) for name in TICKED.findall(names)})
        found[TICKED.findall(cells[0])[0]] = keys
    return found


TABLE = _table()


class _Read(dict):
    """The item's own keys, noting which are asked for."""

    def __init__(self, given):
        super().__init__(given)
        self.asked = set()

    def get(self, key, default=None):
        self.asked.add(key)
        return super().get(key, default)


def _judged(kind, fields):
    given = item(TALK, 1, kind, QUOTES.get(kind, "toy uno"))
    given.write.__dict__["fields"] = fields
    return judged(given, ROWS, THINGS)


def _sent(kind):
    return {key: values[0] if values else GIVEN[key] for key, values in TABLE[kind].items()}


def test_every_kind_the_rules_take_is_in_the_table_and_no_other():
    assert tuple(TABLE) == KINDS


def test_the_keys_every_object_has_are_the_parsers():
    bullets = [TICKED.findall(line)[0] for line in PART.splitlines() if re.match(r"- `\w+`[:,]", line)]
    assert sorted(bullets) == sorted(_TYPE_WRITE_KEYS)
    for kind in TABLE:
        sent = {"turn": 1, "kind": kind, "quote": "toy", "why": "toy", **_sent(kind)}
        [read], dropped = parse_type_writes([sent])
        assert dropped == 0 and dict(read.fields) == _sent(kind)


@pytest.mark.parametrize("kind", TABLE)
def test_a_kind_reads_the_keys_the_table_names_for_it_and_takes_each_value_it_lists(kind):
    """`skill` is read for every kind and refused when it is not writing; the text does not offer it."""
    read = _Read(_sent(kind))
    assert _judged(kind, read) not in (Refusal.FIELDS, Refusal.KIND)
    assert read.asked - {"skill"} == set(TABLE[kind])
    for key, values in TABLE[kind].items():
        for value in values:
            assert _judged(kind, {**_sent(kind), key: value}) is not Refusal.FIELDS
        if values:
            assert _judged(kind, {**_sent(kind), key: "toy"}) is Refusal.FIELDS
    assert _judged(kind, {}) is Refusal.FIELDS


def test_the_counts_and_the_kind_of_the_answer_are_the_codes():
    assert f"at most {next(w for w, n in NUMBERS.items() if n == TYPE_WRITES_MAX)} objects" in PART
    assert re.search(rf"at most {next(w for w, n in NUMBERS.items() if n == HEARD_A_DAY)} of\s+a day", PART)
    [quoted] = re.findall(r"typed; for `(\w+)`, yours from the answer", PART)
    assert {quoted} == ANSWER_KINDS
