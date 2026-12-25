"""The kernel's part of a programme's project block, and what the summary says of an older block
(COACHING_PLATFORM_RFC §5.3.4, §5.7 hook 7). Pure: the texts are code's, shipped by deploy.

The project block is part of the cached system prompt and frozen for a generation of the conversation. It holds the plan
of the unit under way, whole: the final task and the success a lesson works towards stand in the plan's prose and in the
lines still ahead, of which the summary under the message shows the next one, with how it goes, and names the one after
it. A line of the plan carries every field the coach
wrote. The type's own sections (`extension/views.PromptSection`) follow it.

**What a block holds** is said by one opaque name per part: the plan version's record id, and the state each section
names. The host keeps the names with the block's bytes. `block_notice` compares them with the records of the run and
says, as the summary's last lines, what is in force now for whatever moved on since, and which page holds it. The next
line of a newer plan is not among them: the summary gives it already. A block whose unit has ended with none under way
since is told that too, since the block goes on calling it the unit now under way. A block that holds the records as
they are gets no notice.

Public interface:
    UNIT_PLAN_PART, UNIT_PLAN_ABOUT
    unit_plan_text(plan, title, addresses) -> str
    plan_state(plan_id) -> str, section_state(section, facts) -> str (empty: nothing to hold)
    block_notice(inp, holds) -> tuple[str, ...]
"""
from __future__ import annotations

from datetime import date
from typing import Any, Final, List, Mapping, Tuple

from .extension.views import PromptSection
from .facts import Facts
from .names import UNIT, UNIT_PLAN_ATTR, PlanKind
from .pages import plan_page_name, versioned_page_name
from .records import PlanRecord
from .summary import SummaryInput
from .value_words import quoted_whole
from .write_rules import line_ids

UNIT_PLAN_PART: Final[str] = "unit_plan"
UNIT_PLAN_ABOUT: Final[str] = (
    "the unit now under way, whole, as you planned it: what its sittings add up to, and what each line still ahead "
    "will need. It shows the version in force as this stretch of the conversation began; a version or a unit in force "
    "since is named under the message, and that one then counts; so is the end of this unit.")
PLANS_FOLDER: Final[str] = "client/plans/"
ADDRESSES: Final[str] = "Where an id is explained: {addresses}."
ANSWERS: Final[str] = "What the client answered with an id: grep it in client/evidence/."

PLAN_MOVED: Final[str] = ("The unit plan in your instructions (`unit_plan`) is no longer the one in force. In force now: "
                          "{unit}, version {version}, whole in {page}. The block in your instructions changes only at the "
                          "next fold, so until then go by the page. Each version numbers its lines anew: an older "
                          "line is told by its words, never by its number.")
PLAN_CAME: Final[str] = ("Your instructions do not hold the unit plan in force: {unit}, version {version}, whole in "
                         "{page}. Until they do, go by the page.")
UNIT_ENDED: Final[str] = ("The unit whose plan stands in your instructions (`unit_plan`) has ended and no unit is under "
                          "way: that plan is no longer worked from.")


def _words(value: Any) -> str:
    """One field of a line on one line: a list by commas, a date in ISO."""
    if isinstance(value, (list, tuple)):
        return ", ".join(_words(v) for v in value)
    return value.isoformat() if isinstance(value, date) else " ".join(str(value).split())


def _line(line_id: str, fields: Mapping[str, Any]) -> str:
    parts = [f"{line_id} {quoted_whole(fields['what'])}" if fields.get("what") else line_id]
    parts += [f"{name}: {_words(v)}" for name, v in fields.items() if name != "what" and v not in (None, "", (), [])]
    return " · ".join(parts)


def unit_plan_text(plan: PlanRecord, title: str, addresses: str) -> str:
    """The plan version whole: its unit and version, its page, its prose as written, its lines under the ids the
    summary names them by, and where what it names is read. `title` is what the programme plan calls the unit."""
    head = f"{plan.for_} {quoted_whole(title)}" if title.strip() else plan.for_
    page = PLANS_FOLDER + plan_page_name(plan)
    lines = [f"{head} · version {plan.version}, {plan.envelope.on.isoformat()} · page: {page}"]
    lines += [line.rstrip() for line in plan.text.strip().splitlines() if line.strip()]
    lines += [_line(line_id, fields) for line_id, fields in zip(line_ids(plan.for_, plan.outline), plan.outline)]
    lines.append(" ".join(([ADDRESSES.format(addresses=addresses)] if addresses else []) + [ANSWERS]))
    return "\n".join(lines)


def plan_state(plan_id: str) -> str:
    return f"{UNIT_PLAN_PART}={plan_id}"


def section_state(section: PromptSection, facts: Facts) -> str:
    state = section.holds(facts)
    return f"{section.id}={state}" if state else ""


def _plan_notice(inp: SummaryInput, holds: Tuple[str, ...]) -> List[str]:
    held = any(state.startswith(plan_state("")) for state in holds)
    if not inp.unit_in_progress:
        return [UNIT_ENDED] if held else []
    plan, unit = inp.facts.value(UNIT_PLAN_ATTR), inp.facts.value(UNIT)
    if plan is None or unit is None or plan_state(str(plan.fields.get("plan"))) in holds:
        return []
    unit_id, version = str(unit.fields.get("id")), plan.fields.get("version")
    page = PLANS_FOLDER + versioned_page_name(PlanKind.UNIT_PLAN.value, unit_id, version)
    return [(PLAN_MOVED if held else PLAN_CAME).format(unit=unit_id, version=version, page=page)]


def block_notice(inp: SummaryInput, holds: Tuple[str, ...]) -> Tuple[str, ...]:
    """The summary's last lines: everything the block of this run is behind on (module docstring), or none."""
    lines = _plan_notice(inp, holds)
    for section in inp.descriptor.views.prompt.sections:
        state = section_state(section, inp.facts)
        if state and state not in holds:
            lines.append(section.newer(inp.facts))
    return tuple(lines)
