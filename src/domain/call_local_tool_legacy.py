"""The call config's keys from before the call-local tools, read by the relay as call-local tools
(COACHING_PLATFORM_RFC §6.6, "compatibility across the two deploy units"). Pure: stdlib and domain.

The relay and the main service are separate deploy units, either of which can be a release ahead. A main service that
predates `call_local_tool.CALL_LOCAL_TOOLS_FIELD` writes a lesson call's learnt list under `LEGACY_LEARNT_FIELD`
(`tutor_learnt`, the list drawn at call start, as that release wrote it) and declares `learnt_phrases` in the session's
tools; and every release of the relay before it answered `lesson_note` by name, whatever the config. So the relay
reads a config without the new key through `legacy_tools`: the learnt list as the same `serve_list` today's main
service writes beside it, and `lesson_note` as a `collect`, exactly as that relay answered them. A config that carries
the new key is read from it alone.

This is a frozen copy of what those releases wrote and answered: the old list's shape, the tool and argument names and
the answer texts (the originals are Learning's, `voice_learnt_phrases` and `voice_lesson_note`, which the relay does not
import). A test pins it to the originals, so the copy cannot drift. It goes once no main service writes the old keys
(P8 stops writing them).

Public interface:
    LEGACY_LEARNT_FIELD
    legacy_tools(config) -> (tools, problems)
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, Final, List, Mapping, Tuple

from .call_local_tool import DAYS_BACK, FOLDED, CallLocalTool, Collect, ListFilter, ListItem, ServeList

LEGACY_LEARNT_FIELD: Final[str] = "tutor_learnt"

_LEARNT, _NOTE_TOOL, _NOTE, _NOTE_OK = "learnt_phrases", "lesson_note", "note", "ok"
_TOPIC_PARAM, _DAYS_PARAM, _CAP, _AREAS_SHOWN = "topic", "days", 12, 8
_DAY, _PHRASES = "day", "phrases"
_WORD, _MEANING, _TOPIC, _ADDED, _LAST_DAY, _STEP, _LAPSES, _LAST_FAIL = (
    "word", "meaning", "topic", "added", "last_result_day", "step", "lapses", "last_fail")

_TEXTS: Final[Mapping[str, str]] = {
    "none": ("Tool note: the learner has no learnt phrase answered yet, so there is nothing to go over. Tell them so in "
             "a few words and go on with the lesson."),
    "all_given": ("Tool note: every learnt phrase that matches was given earlier in this call. Go over those again, or "
                  "ask the learner for another area or time."),
    "more_left": "More phrases match: call again for the next ones.",
    "none_left": "These are all the phrases that match.",
}
_AREAS_NO_MATCH: Final[str] = (
    "Tool note: no learnt phrase is in that area. The areas the learner's learnt phrases are in: {values}{more}. "
    "Call again with one of them as written, or without an area.")
_NO_AREAS: Final[str] = (
    "Tool note: no learnt phrase is in that area; the learner's learnt phrases carry no area. Call again without one.")
_DAYS_NO_MATCH: Final[str] = (
    "Tool note: no phrase first learnt in that time has been answered yet; the newest phrases, when there are any, are "
    "in new_phrases or must_say_today. Call again with more days, or without them.")
_BAD_DAYS: Final[str] = "Tool error: days is a whole number of days, 0 or more; call again with one, or without it."


def _declaration(config: Mapping[str, Any], name: str) -> Dict[str, Any]:
    """The session tools' own declaration of `name` (the old config declares the tool there), else the bare name."""
    tools = config.get("tools")
    for tool in tools if isinstance(tools, list) else ():
        if isinstance(tool, dict) and tool.get("name") == name:
            return dict(tool)
    return {"name": name}


def _phrase(item: Any) -> Tuple[Tuple[bool, int, int], ListItem]:
    """One phrase of the old list: its serving order (weakest first: last result a fail, a lower step, more lapses)
    and the item. Any other shape raises."""
    texts = [item[_WORD], item[_MEANING], item[_TOPIC]]
    numbers = [item[_STEP], item[_LAPSES]]
    if not (all(isinstance(t, str) for t in texts) and all(type(n) is int for n in numbers)
            and isinstance(item[_LAST_FAIL], bool)):
        raise ValueError("an old learnt phrase of another shape")
    added = date.fromisoformat(item[_ADDED])
    date.fromisoformat(item[_LAST_DAY])
    weakness = (not item[_LAST_FAIL], numbers[0], -numbers[1])
    return weakness, ListItem(texts[0], ((_WORD, texts[0]), (_MEANING, texts[1]), (_TOPIC, texts[2]),
                                         (_ADDED, added.isoformat())))


def _learnt(config: Mapping[str, Any], value: Any) -> ServeList:
    if not isinstance(value, dict) or not isinstance(value.get(_PHRASES), list):
        raise ValueError("the old learnt list of another shape")
    day = date.fromisoformat(value[_DAY])
    ordered = sorted((_phrase(item) for item in value[_PHRASES]), key=lambda pair: pair[0])
    return ServeList(
        declaration=_declaration(config, _LEARNT), day=day, items=tuple(item for _, item in ordered),
        shown=(_WORD, _MEANING, _TOPIC),
        filters=(ListFilter(_TOPIC_PARAM, _TOPIC, FOLDED, _AREAS_NO_MATCH, no_values=_NO_AREAS,
                            values_shown=_AREAS_SHOWN, values_more=" and more"),
                 ListFilter(_DAYS_PARAM, _ADDED, DAYS_BACK, _DAYS_NO_MATCH, bad_argument=_BAD_DAYS)),
        cap=_CAP, texts=dict(_TEXTS))


def legacy_tools(config: Mapping[str, Any]) -> Tuple[Tuple[CallLocalTool, ...], Tuple[str, ...]]:
    """The call-local tools a config without the new key had: `lesson_note` always, `learnt_phrases` when the config
    carries the old list. An unreadable old list is a problem line and no `learnt_phrases` (never repaired)."""
    tools: List[CallLocalTool] = [Collect(declaration={"name": _NOTE_TOOL}, fields=(_NOTE,), ack=_NOTE_OK)]
    problems: List[str] = []
    if config.get(LEGACY_LEARNT_FIELD) is not None:
        try:
            tools.append(_learnt(config, config[LEGACY_LEARNT_FIELD]))
        except (KeyError, TypeError, ValueError):
            problems.append("the learnt list is unreadable; learnt_phrases is not answered in this call")
    return tuple(tools), tuple(problems)
