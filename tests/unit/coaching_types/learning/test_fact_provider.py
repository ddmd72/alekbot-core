"""Learning's fact provider (`services/coaching_types/learning/fact_provider.py`): the facts of a day over one read of
the words file, the intake's trial lesson, and the rows a page reads. Over an in-memory workspace."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.api import ProgrammeRef
from src.domain.coaching.facts import RECENT_DAYS, type_facts_problems
from src.domain.coaching.names import Outcome
from src.services.coaching_types.learning.fact_provider import FACT_NAMES, WORDS_LEDGER, LearningFacts
from tests.support.coaching_store_kit import value
from tests.support.learning_kit import DAY, TEMPLATE, facts, lesson, word, words_file
from tests.support.shipped_coaching_types import shipped_descriptors
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

COURSE = ProgrammeRef("U-TOY", "toy-course")
FILE = "projects/toy-course/words.md"
VOCABULARY = next(d for d in shipped_descriptors() if d.package == "learning").vocabulary


async def _template(user_id, slug):
    return TEMPLATE if (user_id, slug) == (COURSE.user_id, COURSE.slug) else None


def _provider(text=None):
    store = InMemoryWorkspaceStore()
    if text is not None:
        store.seed(COURSE.user_id, FILE, text)
    return LearningFacts(store, _template), store


async def test_the_days_facts_come_from_one_read_of_the_words_file():
    provider, store = _provider(words_file(*(word(f"W{n}", due=DAY - timedelta(days=n)) for n in range(1, 23))))
    got = await provider.facts(COURSE, facts(), DAY)
    assert store.calls == [("read", FILE)]
    assert got.content_due and got.smaller == tuple(f"W{n}" for n in range(22, 7, -1))
    assert got.typed == {"content_due": True, "words_due": 22, "words_stuck": (),
                         "word_ids_due": tuple(f"W{n}" for n in range(22, 2, -1))}
    assert type_facts_problems(VOCABULARY, got) == ()


@pytest.mark.parametrize("programme, text, opened", [
    (COURSE, None, [FILE]),                                              # no word was ever added
    (ProgrammeRef("U-TOY", "another"), None, []),                        # no such project
    (COURSE, words_file(word("W1", due=DAY + timedelta(days=1))), [FILE]),
])
async def test_with_nothing_due_there_is_nothing_to_practise(programme, text, opened):
    provider, store = _provider(text)
    got = await provider.facts(programme, facts(), DAY)
    assert not got.content_due and got.smaller == () and [path for _, path in store.calls] == opened
    assert got.typed == {"content_due": False, "words_due": 0, "word_ids_due": (), "words_stuck": ()}


async def test_a_project_without_a_words_ledger_has_no_words():
    async def bare(user_id, slug):
        return replace(TEMPLATE, ledgers=())
    assert await LearningFacts(InMemoryWorkspaceStore(), bare).rows(COURSE, 5) == ()


async def test_a_read_that_fails_raises():
    provider, store = _provider()
    store.fail_next["read"] = [OSError("toy store down")]
    with pytest.raises(OSError):
        await provider.facts(COURSE, facts(), DAY)


def _bound(to, on=DAY, minute=0):
    return value("val-1", "bound_for", {"value": to}, on, minute, by="start")


INTAKE = _bound("intake", DAY - timedelta(days=3))


@pytest.mark.parametrize("bound, sittings, complete", [
    (INTAKE, (lesson(DAY, "trial"),), True),
    (INTAKE, (), False),
    (INTAKE, (lesson(DAY, "trial", Outcome.PARTIAL),), False),                  # cut short, so not held to its end
    (INTAKE, (lesson(DAY),), False),                                            # a unit's lesson is no trial
    (INTAKE, (lesson(DAY - timedelta(days=5), "trial"),), False),               # an earlier intake's trial
    (_bound("intake", DAY, 5), (lesson(DAY, "trial"),), True),                  # opened that evening, after the bound
    (_bound("intake", DAY, 30), (lesson(DAY, "trial"),), False),                # that evening, before it
    (_bound("intake", DAY - timedelta(days=RECENT_DAYS)), (), False),
    (_bound("intake", DAY - timedelta(days=RECENT_DAYS + 1)), (), None),        # older than the sittings read
    (_bound("intake", DAY - timedelta(days=RECENT_DAYS + 1)), (lesson(DAY, "trial"),), True),
    (_bound("goals"), (lesson(DAY, "trial"),), None),
    (None, (), None),
])
async def test_the_intake_is_complete_once_its_own_trial_lesson_was_held(bound, sittings, complete):
    provider, _ = _provider()
    got = await provider.facts(COURSE, facts(*((bound,) if bound else ()), sittings=sittings), DAY)
    assert got.typed.get("intake_complete") is complete
    assert set(got.typed) <= set(FACT_NAMES)


async def test_a_page_reads_the_words_lines_in_file_order_up_to_its_limit():
    provider, _ = _provider(words_file(word("W2", 3), word("W1"), word("W3")))
    rows = await provider.rows(COURSE, 2)
    assert [(r["id"], r["word"], r["step"]) for r in rows] == [("W2", "toy W2", "3"), ("W1", "toy W1", "1")]
    assert WORDS_LEDGER == "words"
