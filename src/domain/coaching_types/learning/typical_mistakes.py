"""What a Learning course shows in the project block beside its unit's plan (COACHING_PLATFORM_RFC §5.6.1, §5.7 hook 7):
the mistakes people of the learner's first language usually make up to their level, and where the ids a plan names are
explained. Pure.

The tutor corrects what it recognises. That a slip is a habit of the first language, and how loudly such a slip is met at
this level, stands in the pack; a tutor that does not see it there does not go and look. So the list is in the
instructions of every turn, in the form the pack writes it (wrong form, right form), grouped by how to correct.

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
and `A1+` show one list.

**How to correct**, relative to that level (`_how`): the words of `correct from` say whether the learner is made to
mend it, only shown it, or never corrected; a mistake corrected from a later level is only said back until then.

The state the section names is the pack, the first language and the level: when one of them changes within a
generation, `newer` says so under the message, with the pages of the pack that hold the new level's mistakes.

Public interface:
    Cover = (pack code, first language, layer)
    prompt_view(covers) -> PromptView
    addresses(covers) -> what `NamedThings.addresses` of the course's box says
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable, Dict, Final, Iterable, List, Mapping, Optional, Set, Tuple

from ...coaching.api import Facts, PackRecords, PromptSection, PromptView
from .pack import HALVES, SHOWS_IN, SPEECH, half_slug
from .pages import CAN_DOS_PAGE, ITEMS_FOLDER, WORDS_PAGE
from .vocabulary import FIRST_LANGUAGE, LANGUAGE, LEVEL

Cover = Tuple[str, str, str]
TYPICAL_MISTAKES: Final[str] = "typical_mistakes"
ABOUT: Final[str] = (
    "what people of the learner's first language usually get wrong up to the learner's level (A1 until one is placed), "
    "so that a slip is known for "
    "a habit and is met as loudly as it deserves. It says what to expect, never what this learner did: that is in the "
    "records. What shows only in speech (sounds, accent, reading aloud) is left out. Each line: the mistake's id, the "
    "course item it belongs to if it has one, the wrong form (*) and the right one. The last line names the pages with "
    "the whole records.")
WHOLE: Final[str] = "A mistake's whole record: grep its id in one page at a time, the first holds the most: {pages}."
NEWER: Final[str] = ("Your instructions do not hold the typical mistakes (`{section}`) for the learner's level as it is "
                     "now, {level}. Until they do, most of the mistakes that first appear at {level} are in {pages}, "
                     "each longer than one reading shows: grep a form you met, or read a part with offset and limit.")
NOT_PLACED: Final[str] = ("Your instructions do not hold the typical mistakes (`{section}`) of the learner's first language "
                          "yet. Until they do, most of those met at {level}, where the list starts while no level is placed, "
                          "are in {pages}, each longer than one reading shows: grep a form you met, or read a part with "
                          "offset and limit.")
ADDRESSES: Final[str] = ("grep it in {grammar} (G; an item of another half-level is in that half-level's file), "
                         "{items}phrases.md (F), {items}sounds.md (S, H), {items}checks.md (CHK), {can_dos} (CD), {words} (W)")

MEND: Final[str] = "Shown at once, and the learner mends it; until it is taught, only the right form said back"
LIGHT: Final[str] = "Lightly: the right form in your answer, no more"
WORD: Final[str] = "A word or a phrase: corrected once it is taught, until then only the right form said back"
ROUTINE: Final[str] = "Never corrected as a mistake: the usual way is taught as a whole phrase"
SAID_BACK: Final[str] = "Not asked to mend at this level: only the right form said back"
_GROUPS: Final[Tuple[str, ...]] = (MEND, LIGHT, WORD, ROUTINE, SAID_BACK)

_LEVELS: Final[Tuple[str, ...]] = ("A1", "A2", "B1", "B2")
_SOUNDS: Final[Tuple[str, ...]] = ("S", "H")
_NAMED: Final = re.compile(r"\b[GSHF]\d{2,3}[a-z]?\b")                    # a course item's id
_SUMS_UP: Final[str] = "as the items it names"                          # the pack's words, in `correct from`
_NEVER: Final[str] = "never corrected"
_PRODUCTIVE: Final[Tuple[str, ...]] = ("writing", "speaking")
_BEFORE, _BEYOND = "pre_A1", "beyond"


def _said(facts: Facts, attribute: str, key: Optional[str] = None) -> str:
    value = facts.value(attribute, key)
    return str(value.fields.get("value") or "") if value is not None else ""


def _half(facts: Facts) -> str:
    """The half-level the learner produces at (module docstring); empty while nothing says it."""
    order = (_BEFORE, *HALVES, _BEYOND)
    judged = [level for level in (_said(facts, LEVEL, skill) for skill in _PRODUCTIVE) if level in order]
    half = max(judged, key=order.index) if judged else _said(facts, "frame")
    return {_BEFORE: HALVES[0], _BEYOND: HALVES[-1]}.get(half, half if half in HALVES else "")


def _page(layer: str, half: str) -> str:
    """The part of the copy, and the page of the same name, that holds a layer's records of one half-level."""
    return f"errors-{layer}-{half_slug(half)}"


def _from(record: Mapping[str, Any]) -> str:
    return str((record.get("fields") or {}).get("correct from") or "")


def _appears_by(record: Mapping[str, Any], level: str) -> bool:
    at = str((record.get("fields") or {}).get("appears") or "")[:2]
    return at in _LEVELS and _LEVELS.index(at) <= _LEVELS.index(level)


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
    if since[:2] not in _LEVELS or _LEVELS.index(since[:2]) > _LEVELS.index(level):
        return SAID_BACK
    return LIGHT if "light" in said and "prompt" not in said and "focused" not in said else MEND


def _shown(records: Iterable[Mapping[str, Any]], language: str, level: str) -> List[Mapping[str, Any]]:
    """The records the list shows (module docstring, "Which")."""
    live = [r for r in records if not r.get("retired") and language in (r.get("languages") or ())]
    with_own = {str(r["item"]) for r in live if r.get("item")}
    return [r for r in live if _appears_by(r, level) and not _only_in_speech(r) and not _sums_up(r, with_own)]


@dataclass(frozen=True)
class _Covers:
    """What the packs cover. The section's callables extend it, a class each, so that two descriptors built from one
    package are equal (bound methods of equal objects are not)."""

    covers: Tuple[Cover, ...]

    def at(self, facts: Facts) -> Optional[Tuple[Cover, str]]:
        """The cover of the course's language and the learner's first one, and the level; None when there is none."""
        pair, half = (_said(facts, LANGUAGE), _said(facts, FIRST_LANGUAGE)), _half(facts)
        cover = next((c for c in self.covers if c[:2] == pair), None)
        return (cover, half[:2] or _LEVELS[0]) if cover is not None else None


class _Holds(_Covers):
    def __call__(self, facts: Facts) -> str:
        at = self.at(facts)
        return ".".join((*at[0][:2], at[1])) if at is not None else ""


class _Parts(_Covers):
    def __call__(self, facts: Facts, held: Tuple[str, ...]) -> Tuple[str, ...]:
        at = self.at(facts)
        return tuple(name for name in held if at is not None and name.startswith(f"errors-{at[0][2]}-"))


class _Render(_Covers):
    def __call__(self, facts: Facts, parts: PackRecords) -> str:
        at = self.at(facts)
        if at is None:
            return ""
        (_, language, _), level = at
        groups: Dict[str, List[str]] = {}
        pages = {str(r["id"]): name for name in (_page(at[0][2], half) for half in HALVES) for r in parts.get(name, ())}
        shown = _shown((r for name in dict.fromkeys(pages.values()) for r in parts[name]), language, level)
        for record in shown:
            head = " ".join(str(record[k]) for k in ("id", "item") if record.get(k))
            groups.setdefault(_how(record, level), []).append(f"- {head} · {record['text']}")
        if not shown:
            return ""
        lines = [line for how in _GROUPS if how in groups for line in (f"{how}:", *groups[how])]
        most_first = (name for name, _ in Counter(pages[str(r["id"])] for r in shown).most_common())
        return "\n".join((*lines, WHOLE.format(pages=", ".join(f"client/{ITEMS_FOLDER}{name}.md" for name in most_first))))


class _Newer(_Covers):
    def __call__(self, facts: Facts) -> str:
        at = self.at(facts)
        if at is None:
            return ""
        (_, _, layer), level = at
        pages = " and ".join(f"client/{ITEMS_FOLDER}{_page(layer, h)}.md" for h in HALVES if h[:2] == level)
        return (NEWER if _half(facts) else NOT_PLACED).format(section=TYPICAL_MISTAKES, level=level, pages=pages)


@dataclass(frozen=True)
class _Addresses:
    """Where the ids a plan names are explained; nothing for a language no pack covers."""

    codes: Tuple[str, ...]

    def __call__(self, facts: Facts) -> str:
        half = _half(facts)
        if _said(facts, LANGUAGE) not in self.codes or not half:
            return ""
        at = HALVES.index(half)
        items = f"client/{ITEMS_FOLDER}"
        grammar = " or ".join(f"{items}grammar-{half_slug(h)}.md" for h in HALVES[at:at + 2])
        return ADDRESSES.format(grammar=grammar, items=items, can_dos=f"client/{CAN_DOS_PAGE}", words=f"client/{WORDS_PAGE}")


def addresses(covers: Iterable[Cover]) -> Callable[[Facts], str]:
    """Which page holds which id (`NamedThings.addresses`), for the languages of `covers`."""
    return _Addresses(tuple(dict.fromkeys(code for code, _, _ in covers)))


def prompt_view(covers: Iterable[Cover]) -> PromptView:
    """`covers`: for each pack of the record layout, each first language it covers and the layer that does."""
    kept = tuple(covers)
    return PromptView(
        attributes=(LANGUAGE, FIRST_LANGUAGE, LEVEL, "frame"),
        sections=(PromptSection(TYPICAL_MISTAKES, ABOUT, _Holds(kept), _Parts(kept), _Render(kept), _Newer(kept)),))
