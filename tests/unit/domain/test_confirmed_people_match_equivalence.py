"""People matching stays byte-for-byte what it was after the speed-up: `named_people` feeds `profile_fingerprint`, so one
different answer makes a stored profile stale and costs a paid re-profile. The module keeps a verbatim copy of the
algorithm as it was before the per-list caches and the compiled-pattern cache (`_reference_*`), and asserts the live
code returns the very same entries, in the same order, for a table of texts. Invented cast only."""
import re
from typing import List, Optional, Sequence, Tuple

import pytest

from src.domain.confirmed_people import (
    _MIN_RELATION_LETTERS, _MIN_WORD_LETTERS, _RELATION_STOP, ConfirmedPeople, ConfirmedPerson, parse_confirmed_people,
    people_named_in_texts,
)
from src.domain.drive_enrichment import Grade
from src.domain.drive_grade import TextEvidence, norm
from src.domain.drive_key_forms import skeleton_key, token_forms, token_spans
from src.domain.drive_name_keys import _is_cyrillic
from src.domain.fact_profile_fingerprint import named_people


# -- the reference: the algorithm before the change, copied verbatim ---------------------------------------------------

class _ReferenceEvidence(TextEvidence):
    def occurs(self, printed: str, *, in_name: bool = False) -> bool:
        needle = norm(printed)
        if not needle:
            return False
        pattern = re.compile(rf"(?<!\w){re.escape(needle)}(?!\w)")
        return (pattern.search(self.haystack) is not None
                or (in_name and pattern.search(self.name_norm) is not None))

    def skeleton_seen(self, spelling: str) -> str:
        found: List[str] = []
        by_key = self._skeleton_words()
        for token, _, _ in token_spans(spelling):
            key = skeleton_key(token)
            word = by_key.get((key, not _is_cyrillic(token))) if key else None
            if word is None:
                return ""
            found.append(word)
        return " ".join(found)

    def words_grade(self, phrase: str) -> Grade:
        if self.occurs(phrase):
            return Grade.IN_TEXT
        tokens = [t for t, _, _ in token_spans(phrase)]
        words = self._words()
        if tokens and all(any(f"w:{form}" in words for form in token_forms(t)) for t in tokens):
            return Grade.IN_TEXT_AS
        return Grade.NOT_IN_TEXT


def _reference_words(*spellings: str) -> List[str]:
    return [token for spelling in spellings for token, _, _ in token_spans(spelling)
            if len(token) >= _MIN_WORD_LETTERS]


def _reference_relation_words(relation: str) -> List[str]:
    return [t for t in _reference_words(relation)
            if len(t) >= _MIN_RELATION_LETTERS and t.casefold() not in _RELATION_STOP]


def _reference_named(people: Optional[ConfirmedPeople], texts: Sequence[str]) -> Tuple[ConfirmedPerson, ...]:
    if people is None:
        return ()
    evidence = _ReferenceEvidence(list(texts))

    def names_seen(entry: ConfirmedPerson) -> bool:
        return any(evidence.occurs(word) or bool(evidence.skeleton_seen(word))
                   for word in _reference_words(entry.name, *entry.forms))

    def relation_seen(entry: ConfirmedPerson) -> bool:
        if entry.is_user:
            return False
        return any(evidence.words_grade(word) is not Grade.NOT_IN_TEXT
                   for word in _reference_relation_words(entry.relation))

    return tuple(entry for entry in people.entries() if names_seen(entry) or relation_seen(entry))


# -- the lists and the texts ------------------------------------------------------------------------------------------

HOUSEHOLD = parse_confirmed_people({
    "user": {"name": "Alex Doe", "forms": ["Alex", "Bo"]},
    "people": [
        {"name": "Clara Moreira", "forms": ["Clara", "Клара"], "relation": "partner"},
        {"name": "Jamie Doe", "forms": ["Jamie", "Джеймі"], "relation": "older daughter"},
        {"name": "Maria Doe", "forms": ["Maria A. Doe", "Mariia", "Марія", "Mia"], "relation": "mother"},
        {"name": "Hanna Doe", "forms": ["Hanna", "Ганна"], "relation": "sister"},
        {"name": "Taras Melnyk", "forms": ["Тарас", "Тараса", "Мельник", "Мельника", "Мельником"],
         "relation": "colleague"},
        {"name": "João Exemplo", "forms": ["Joao"], "relation": "customer"},
        {"name": "Lúcia Exemplo", "forms": ["Lucia"], "relation": "landlady"},
        {"name": "Dr. Marta Quillen", "forms": ["Marta"], "relation": "dentist"},
        {"name": "Peter Doe", "forms": [], "relation": "father"},
        {"name": "Ana Doe", "forms": ["Ана"], "relation": "younger daughter"},
        {"name": "Robin", "forms": [], "relation": "friend"},
    ],
})
OTHER = parse_confirmed_people({
    "user": {"name": "Alex Doe", "forms": []},
    "people": [{"name": "Taras Melnyk", "forms": [], "relation": "colleague"},
               {"name": "Lukas Weber", "forms": [], "relation": "manager"},
               {"name": "Tom Baker", "forms": [], "relation": "colleague"}],
})

TEXTS = [
    ("Clara flew to Porto", {}),                                       # a name form, a place
    ("Weekend in Coimbra with CLARA", {}),                             # case
    ("Clara", {}),                                                     # the whole text
    ("Hello, Clara.", {}),                                             # name at the end, punctuation
    ("Clara, Jamie; Maria! (Hanna) «Taras»", {}),                      # adjacent punctuation
    ("Maria's tea", {}), ("Mariia’s tea", {}),                         # apostrophes
    ("A trip to Hannover in Springfield", {}),                         # a city starting with a name
    ("Hannover", {}), ("Hanna lives in Porto", {}),
    ("Joao and João talk", {}), ("Lúcia owns a flat in Lisbon", {}), ("LUCIA", {}),
    ("Марія on Elm Road", {}),
    ("Тарас живе у Львові", {}), ("Подзвонити Тарасу", {}), ("Лист від Мельника", {}),
    ("Зустріч із Мельником у Львові", {}), ("Melnyka and Tarasa signed", {}),   # declined forms, both scripts
    ("Мельницький", {}),                                               # a longer Cyrillic word
    ("Марія любить чай", {}), ("Mariia and Maria A. Doe", {}), ("Мар", {}),
    ("Ганновері", {}), ("Ганна у Порту", {}), ("Клара поїхала", {}),
    ("Джеймі в школі", {}),
    ("The user's mother likes tea", {}), ("My mothers visit", {}), ("sisters' trip", {}),
    ("Visit to the older daughters", {}), ("A friend of the manager", {}), ("Robin and Tom Baker", {}),
    ("the dentist's chair", {}), ("Dr. Marta Quillen at Clínica Ribeira", {}), ("Dr Quillen", {}),
    ("Doe", {}), ("Mi and Bo", {}), ("Bo", {}), ("Bo and Robin", {}),         # under the minimum word length
    ("An unrelated gym note", {}), ("", {}), ("   ", {}),
    ("Lunch", {"person": "Peter Doe"}), ("Lunch", {"who": "Taras"}),   # names only in metadata lines
    ("Lunch", {"note": "met Мельник", "n": 3}), ("Lunch", {"tags": ["father", "x"]}),
    ("Lunch", {"place": "Hannover"}), ("Lunch", {"sister": None}),
    ("The user's mother Maria lives in Springfield", {"city": "Springfield"}),
]


def _texts_of(text: str, metadata: dict) -> List[str]:
    lines = [f"{k}: {v}" for k, v in sorted(metadata.items())]
    return [text, *lines]


@pytest.mark.parametrize("people", [HOUSEHOLD, OTHER, None], ids=["household", "other", "none"])
@pytest.mark.parametrize("text,metadata", TEXTS)
def test_the_live_matching_returns_exactly_what_the_reference_returns(people, text, metadata):
    texts = _texts_of(text, metadata)
    assert people_named_in_texts(people, texts) == _reference_named(people, texts)


@pytest.mark.parametrize("text,metadata", TEXTS)
def test_named_people_agrees_with_the_reference_through_the_fingerprint_entry(text, metadata):
    expected = _reference_named(HOUSEHOLD, _texts_of(text, metadata))
    assert tuple(named_people(HOUSEHOLD, text, metadata)) == expected


def test_repeated_calls_reuse_the_caches_without_changing_a_result():
    """The same list over many facts, then another list, then the first again: no call remembers a former one."""
    for _ in range(3):
        for people in (HOUSEHOLD, OTHER, HOUSEHOLD):
            for text, metadata in TEXTS:
                texts = _texts_of(text, metadata)
                assert people_named_in_texts(people, texts) == _reference_named(people, texts)


def test_the_table_exercises_both_outcomes_and_the_negative_pins():
    named = {tuple(e.name for e in people_named_in_texts(HOUSEHOLD, _texts_of(t, m))) for t, m in TEXTS}
    assert () not in named or len(named) > 5
    assert any(names for names in named) and len(named) > 10
    # the city is not the sister
    assert "Hanna Doe" not in [e.name for e in people_named_in_texts(HOUSEHOLD, ["A trip to Hannover"])]
    assert "Hanna Doe" in [e.name for e in people_named_in_texts(HOUSEHOLD, ["Hanna lives in Porto"])]
    assert [e.name for e in people_named_in_texts(HOUSEHOLD, ["Подзвонити Тараса"])].count("Taras Melnyk") == 1
