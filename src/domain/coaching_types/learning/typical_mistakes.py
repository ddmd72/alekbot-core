"""The page of a Learning course's typical mistakes (COACHING_PLATFORM_RFC §5.6.1): what people of the learner's first
language usually get wrong up to their level. Pure.

The tutor corrects what it recognises. That a slip is a habit of the first language, how loudly such a slip is met at
this level, and the id it is followed by, stands in the pack, over several pages and every level. This page is the part a
lesson needs, in the form the pack writes it (wrong form, right form), grouped by how to correct; the type's page and
the step texts say when it is read. The fold, which can open no page, is given its text
(`services/coaching_types/learning/fold_writes.py`). It is drawn up when it is opened, so a new level or a first language
told a minute ago is in it.

**Which.** The records of the learner's first-language layer in the programme's own copy of the pack (all its
half-levels: a mistake that *appears* at A1 may hang on an item taught at A2) that appear at the learner's level or
below, less, by the records' own fields:

- the retired ones, and those of the layer's other languages;
- **what shows only in speech**: the course item is a sound (`S`, `H`), or the record says `shows in: speech` (accent,
  reading and spelling aloud, the tune of a request). Writing does not show it, and a call is reviewed on its text;
- **those that sum up others**: `correct from` hands over to the items they name, and more than half of the course items
  they name have a mistake of their own in the list's layer. One whose items mostly have none says something no other
  record says, and stays.

**The level** is the higher of writing and speaking, the two skills a mistake shows in; with neither judged yet, the
level the course aims at; with none of these, A1, for the first evenings are when the coach starts to weigh their
mistakes, and the lists grow with the level: what is usual at A1 stands in every one. A mistake appears at a whole level, so `A1`
and `A1+` show one list, and so does `A0`, the first part of A1 (`pack.level_of`).

**How to correct**, relative to that level (`_how`): the words of `correct from` say whether the learner is made to
mend it, only shown it, or never corrected; a mistake corrected from a later level is only said back until then.

Public interface:
    Cover = (pack code, first language, layer)
    TYPICAL_MISTAKES                     the value set `mistake` of an error draws from
    TYPICAL_MISTAKES_PAGE
    index_level(facts, answered) -> str  the level up to which the fold is shown the course's items (`fold_gaps.py`) and this
                                         list; `answered`: the highest level an answer on record is of
                                         (`CourseThings.level_answered`)
    for_the_fold(page, answered) -> Page the page as the fold is given it: up to that level, and without the way to a record's
                                         page, which it cannot open
    mistakes_page(covers, halves) -> Page    `covers`: for each pack of the record layout, each first language it covers and
                                         the layer that does; `halves`: the half-levels the packs have
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from typing import Any, Dict, Final, Iterable, List, Mapping, Optional, Set, Tuple

from ...coaching.api import Facts, Page, PageExtra, PageRead, PageSource
from .pack import HALVES, LEVELS, SHOWS_IN, SPEECH, half_slug, level_of
from .pages import ITEMS_FOLDER
from .vocabulary import FIRST_LANGUAGE, LANGUAGE, LEVEL

Cover = Tuple[str, str, str]
TYPICAL_MISTAKES: Final[str] = "typical_mistakes"
TYPICAL_MISTAKES_PAGE: Final[str] = "typical-mistakes.md"
_TITLE: Final[str] = "# Typical mistakes"
_ABOUT: Final[str] = """\
What people of the learner's first language usually get wrong up to the learner's level (A1 until one is placed), so that
a slip is known for a habit and is met as loudly as it deserves. It says what to expect, never what this learner did: that
is in the records. What shows only in speech (sounds, accent, reading aloud) is left out. Each line: the mistake's id, the
course item it belongs to if it has one, the wrong form (*) and the right one. The heading of each group says how loudly."""
_ABOUT_AT_FOLD: Final[str] = """\
What people of the learner's first language usually get wrong up to {level}, the level the items below go to. It says what to
expect, never what this learner did. What shows only in speech is left out. Each line: the mistake's id, the course item it
belongs to if it has one, the wrong form (*) and the right one. The heading of each group says how loudly it is met now."""
WHOLE: Final[str] = "A mistake's whole record: grep its id in one page at a time, the first holds the most: {pages}."
NO_LIST: Final[str] = (_TITLE + ": there is no list. Either the learner's first language is not on record yet, or the course "
                       "has no copy of a pack that covers it. Until there is one, mend by what you know, and record an error "
                       "with no `mistake`.")

MEND: Final[str] = "Shown at once, and the learner mends it; until it is taught, only the right form said back"
LIGHT: Final[str] = "Lightly: the right form in your answer, no more"
WORD: Final[str] = "A word or a phrase: corrected once it is taught, until then only the right form said back"
ROUTINE: Final[str] = "Never corrected as a mistake: the usual way is taught as a whole phrase"
SAID_BACK: Final[str] = "Not asked to mend at this level: only the right form said back"
_GROUPS: Final[Tuple[str, ...]] = (MEND, LIGHT, WORD, ROUTINE, SAID_BACK)

_SOUNDS: Final[Tuple[str, ...]] = ("S", "H")
_NAMED: Final = re.compile(r"\b[GSHF]\d{2,4}[a-z]?\b")                    # a course item's id
_SUMS_UP: Final[str] = "as the items it names"                          # the pack's words, in `correct from`
_NEVER: Final[str] = "never corrected"
_PRODUCTIVE: Final[Tuple[str, ...]] = ("writing", "speaking")
_BEFORE, _BEYOND = "pre_A1", "beyond"


def _said(facts: Facts, attribute: str, key: Optional[str] = None) -> str:
    value = facts.value(attribute, key)
    return str(value.fields.get("value") or "") if value is not None else ""


def index_level(facts: Facts, answered: str = LEVELS[0]) -> str:
    """The whole level up to which the learner has met items: the highest of the one they produce at, the one the course
    aims at, since its lessons teach that one's items, and the one of what they have answered already, which may be above
    both while no level is placed."""
    aimed = level_of(_said(facts, "frame"))
    return max((_level(facts), answered, *([aimed] if aimed in LEVELS else [])), key=LEVELS.index)


def _level(facts: Facts) -> str:
    """The whole level the learner produces at (module docstring); the first while nothing says it."""
    order = (_BEFORE, *HALVES, _BEYOND)
    judged = [level for level in (_said(facts, LEVEL, skill) for skill in _PRODUCTIVE) if level in order]
    half = max(judged, key=order.index) if judged else _said(facts, "frame")
    half = {_BEFORE: HALVES[0], _BEYOND: HALVES[-1]}.get(half, half)
    return level_of(half) if half in HALVES else LEVELS[0]


def _reached(at: str, level: str) -> bool:
    """Whether what a record says of a level (`A2`, `B1+`, `B1-B2`: its first counts) is reached at `level`."""
    named = level_of(at[:2])
    return named in LEVELS and LEVELS.index(named) <= LEVELS.index(level)


def _page(layer: str, half: str) -> str:
    """The part of the copy, and the page of the same name, that holds a layer's records of one half-level."""
    return f"errors-{layer}-{half_slug(half)}"


def _from(record: Mapping[str, Any]) -> str:
    return str((record.get("fields") or {}).get("correct from") or "")


def _appears_by(record: Mapping[str, Any], level: str) -> bool:
    return _reached(str((record.get("fields") or {}).get("appears") or ""), level)


def _only_in_speech(record: Mapping[str, Any]) -> bool:
    return (str(record.get("item") or "").startswith(_SOUNDS)
            or (record.get("fields") or {}).get(SHOWS_IN) == SPEECH)


def _sums_up(record: Mapping[str, Any], with_own: Set[str]) -> bool:
    named = _NAMED.findall(str((record.get("fields") or {}).get("items") or ""))
    return _SUMS_UP in _from(record) and 2 * sum(1 for item in named if item in with_own) > len(named)


def _how(record: Mapping[str, Any], level: str) -> str:
    said, since = _from(record), str(record.get("correct_from") or "")
    if said.startswith(_NEVER):
        return ROUTINE
    if said.startswith("never prompted"):
        return SAID_BACK
    if not since:
        return WORD
    if not _reached(since, level):
        return SAID_BACK
    return LIGHT if "light" in said and "prompt" not in said and "focused" not in said else MEND


def _shown(records: Iterable[Mapping[str, Any]], language: str, level: str) -> List[Mapping[str, Any]]:
    """The records the list shows (module docstring, "Which")."""
    live = [r for r in records if not r.get("retired") and language in (r.get("languages") or ())]
    with_own = {str(r["item"]) for r in live if r.get("item")}
    return [r for r in live if _appears_by(r, level) and not _only_in_speech(r) and not _sums_up(r, with_own)]


@dataclass(frozen=True)
class _Mistakes:
    """The page's renderer. Compared by what the packs cover, so that two descriptors built from one package are equal."""

    covers: Tuple[Cover, ...]
    at_fold: bool = False
    answered: str = LEVELS[0]

    def __call__(self, facts: Facts, extra: PageExtra) -> str:
        pair, level = (_said(facts, LANGUAGE), _said(facts, FIRST_LANGUAGE)), _level(facts)
        layer = next((layer for code, language, layer in self.covers if (code, language) == pair), None)
        names = [_page(layer, half) for half in HALVES] if layer is not None else []
        pages = {str(r["id"]): name for name in names for r in extra.parts.get(name, ())}
        up_to = index_level(facts, self.answered) if self.at_fold else level
        shown = _shown((r for name in names for r in extra.parts.get(name, ())), pair[1], up_to)
        if not shown:
            return NO_LIST + "\n"
        groups: Dict[str, List[str]] = {}
        for record in shown:
            head = " ".join(str(record[k]) for k in ("id", "item") if record.get(k))
            groups.setdefault(_how(record, level), []).append(f"- {head} · {record['text']}")
        lines = [line for how in _GROUPS if how in groups for line in (f"{how}:", *groups[how])]
        if self.at_fold:
            return "\n".join((_TITLE, "", _ABOUT_AT_FOLD.format(level=up_to), "", *lines)) + "\n"
        most_first = (name for name, _ in Counter(pages[str(r["id"])] for r in shown).most_common())
        whole = WHOLE.format(pages=", ".join(f"client/{ITEMS_FOLDER}{name}.md" for name in most_first))
        return "\n".join((_TITLE, "", _ABOUT, "", *lines, whole)) + "\n"


def for_the_fold(page: Page, answered: str = LEVELS[0]) -> Page:
    return replace(page, render=replace(page.render, at_fold=True, answered=answered)) if isinstance(page.render, _Mistakes) else page


def mistakes_page(covers: Iterable[Cover], halves: Iterable[str] = HALVES) -> Page:
    """See the module docstring. It reads every layer's parts, since a page's reads are declared, not chosen."""
    kept, had = tuple(covers), tuple(halves)
    parts = dict.fromkeys(_page(layer, half) for _, _, layer in kept for half in had)
    return Page(TYPICAL_MISTAKES_PAGE, _Mistakes(kept), tuple(PageRead(PageSource.PACK_PART, part) for part in parts))
