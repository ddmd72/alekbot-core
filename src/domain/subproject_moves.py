"""The moves of a restructure: which items may change contour, where each lands, and the text edits that move them
(alek-ops design `project_subprojects_design.md` §5; cards SP7). Pure: stdlib and domain only.

A contour is the project (`""`) or one of its subprojects (its id, `S1`…). An item moves from the contour whose state
file holds its line to another contour's section, by the fixed table `MOVE_HOMES`: the same section of the same type
for every itemised section of a pack, and the three pairs of different types that hold the same kind of thing (an
area's Topics and a goal's Notes, an area's Ideas and a goal's Parked, Agenda and Agenda). Everything else has no home
and stays where it is, each with its reason in words: a goal has no place for recurring checks, an area none for
milestones, risks, waits or lessons. Decisions in force, Open questions, the Handoff, the registries and the notes
files are the family's and never move; an id of one of them, or an id nothing leads, is a problem and the whole
proposal is refused.

One id space per family: an item keeps its id when its target section has the same prefix, otherwise it takes the
next free id of the target's prefix (counted over every contour and the log, so no id is reused). The line is carried
over as it is with only its id replaced, so its fields keep their positions (an area's Topics `topic · note` becomes a
goal's Notes `subject · note`).

`plan_moves` decides a proposal's moves, stays and problems; `apply_moves` edits the state texts (removal from the
sources, insertion into the targets; running it again over its own result changes nothing, which the applier's
re-press relies on); `child_skeleton` is the state file a new child starts with.

Public interface:
    MOVE_HOMES                                      the table of movable sections
    FAMILY_HEADINGS                                 the sections that never move
    MovePlan                                        the moves, the stays and the problems of a proposal
    family_free_ids(...) -> Dict[str, str]          the next free id of every item prefix over the family
    plan_moves(...) -> MovePlan
    moved_line(line, new_id) -> str                 an item line with its id replaced
    edit_contour(contour, text, template, moves) -> str   one contour's text after the moves
    apply_moves(texts, templates, moves) -> Dict[str, str]
    child_skeleton(type_skeleton_state, child_template, brief) -> str
"""
import re
from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple

from .project import text_digest
from .project_composition import DECISIONS_HEADING, QUESTIONS_HEADING
from .project_fold import drop_sections, insert_items, item_ids, item_lines, remove_items, replace_section_body
from .project_fold_inputs import next_free_ids
from .project_proposal import MoveSpec, StaySpec
from .project_template import ProjectTemplate, SectionClass, StateSection, TemplateError, canonical_id, read_fields

FAMILY_HEADINGS = frozenset({DECISIONS_HEADING, QUESTIONS_HEADING})

_GOAL_SECTIONS = ("Milestones", "Risks", "Waiting for", "Parked", "Lessons", "Notes", "Agenda")
_AREA_SECTIONS = ("Topics", "Recurring checks", "Ideas", "Spawned goals", "Agenda")
# Cross-type pairs: (heading of a goal, heading of an area) holding the same kind of thing.
_CROSS_PAIRS = (("Notes", "Topics"), ("Parked", "Ideas"), ("Agenda", "Agenda"))


def _homes() -> Dict[Tuple[str, str], Dict[str, str]]:
    homes: Dict[Tuple[str, str], Dict[str, str]] = {}
    for heading in _GOAL_SECTIONS:
        homes[("goal", heading)] = {"goal": heading}
    for heading in _AREA_SECTIONS:
        homes[("area", heading)] = {"area": heading}
    for goal_heading, area_heading in _CROSS_PAIRS:
        homes[("goal", goal_heading)]["area"] = area_heading
        homes[("area", area_heading)]["goal"] = goal_heading
    return homes


# (source type, heading) -> {target type: the heading it lands under}.
MOVE_HOMES: Mapping[Tuple[str, str], Mapping[str, str]] = _homes()

_ONLY_IN_AREA = frozenset({"Recurring checks", "Spawned goals"})
_ONLY_IN_GOAL = frozenset({"Milestones", "Risks", "Waiting for", "Lessons"})
_ID_AT_START = re.compile(r"(\s*(?:[-*]\s+)?)([A-Z]+\d+)")


@dataclass(frozen=True)
class MovePlan:
    """What a proposal's requested moves came to: the moves, the items that stay with code's reason, and the problems
    (one line each; any problem refuses the proposal)."""
    moves: List[MoveSpec] = field(default_factory=list)
    stays: List[StaySpec] = field(default_factory=list)
    problems: List[str] = field(default_factory=list)


def _type_of(template: ProjectTemplate) -> str:
    return template.project_type.value if template.project_type is not None else ""


def _label(contour: str) -> str:
    return contour or "the project"


def _no_home_reason(heading: str, target_type: str) -> str:
    word = heading.lower()
    if target_type == "goal" and heading in _ONLY_IN_AREA:
        return f"a goal has no place for {word}; they belong to an area"
    if target_type == "area" and heading in _ONLY_IN_GOAL:
        return f"an area has no place for {word}; they belong to a goal"
    return f"a {target_type or 'part'} of this kind has no section for {word}"


def _home(source_type: str, heading: str, target_type: str, target: ProjectTemplate) -> Optional[StateSection]:
    """The itemised section of `target` an item of `source_type`'s `heading` lands in, or None: the table, and for a
    type the table does not list the same heading of the same type."""
    landing = MOVE_HOMES.get((source_type, heading), {}).get(target_type)
    if landing is None and source_type == target_type and (source_type, heading) not in MOVE_HOMES:
        landing = heading
    return next((s for s in target.itemised_sections() if s.heading == landing), None) if landing else None


def family_free_ids(templates_by_contour: Mapping[str, ProjectTemplate], texts_by_contour: Mapping[str, str],
                    log_text: str) -> Dict[str, str]:
    """The next free id of every item prefix any contour's template has: one past the highest number written in any
    state file of the family or in the log (the fold's `next_free_ids`, over every contour)."""
    free: Dict[str, str] = {}
    everything = tuple(texts_by_contour.values())
    for template in templates_by_contour.values():
        found = next_free_ids(template, "", log_text, {}, other_states=everything)
        for section in template.itemised_sections():
            prefix = section.id_prefix or ""
            free[prefix] = found[prefix]
    return free


def moved_line(line: str, new_id: str) -> str:
    """`line` with the id that leads it replaced by `new_id`; its bullet and its fields stay as they are."""
    found = _ID_AT_START.match(line)
    if found is None:
        raise ValueError(f"no item id leads the line {line!r}")
    return line[:found.start(2)] + new_id + line[found.end(2):]


def _number(item_id: str) -> int:
    return int(re.sub(r"\D", "", item_id))


def plan_moves(texts_by_contour: Mapping[str, str], templates_by_contour: Mapping[str, ProjectTemplate],
               requested: Sequence[Tuple[str, str]], family_free_ids: Mapping[str, str]) -> MovePlan:
    """Decide the `requested` moves, each `(item id, target contour)`, over the family's state texts (`""` the project;
    a child the proposal opens is a contour too, with its skeleton as its text). An unknown id, an id of a section
    that never moves, a target that is no contour of the family, an item sent where it already is, an item named twice,
    a line whose fields do not fit its target section and a target section left over its cap are problems; an item
    whose section has no home in the target's type is a stay with its reason; every other item is a move, keeping its
    id when the target's prefix is the same and taking the next free id of the target's prefix otherwise."""
    moves: List[MoveSpec] = []
    stays: List[StaySpec] = []
    problems: List[str] = []
    counters = {prefix: _number(free) for prefix, free in family_free_ids.items()}
    index: Dict[str, Tuple[str, StateSection, str, str]] = {}
    for contour, template in templates_by_contour.items():
        text = texts_by_contour.get(contour, "")
        for section in template.itemised_sections():
            for item_id, line in item_lines(text, template, section.heading):
                index.setdefault(canonical_id(item_id), (contour, section, item_id, line))
    seen: Set[str] = set()
    for item, target in requested:
        wanted = canonical_id(item.strip())
        if wanted in seen:
            problems.append(f"{item} is named twice; name each item once")
            continue
        seen.add(wanted)
        if target not in templates_by_contour:
            problems.append(f"{item} is to move to {target!r}, which is not the project or one of its subprojects")
            continue
        found = index.get(wanted)
        if found is None:
            problems.append(f"{item} leads no line of the project's state or of an open subproject's; only items "
                            "with an id there move, never registry records, notes files or an id you have not read")
            continue
        source, section, item_id, line = found
        if section.heading in FAMILY_HEADINGS:
            problems.append(f"{item} is under {section.heading}, which is the whole project's and never moves")
            continue
        if source == target:
            problems.append(f"{item} is in {_label(target)} already")
            continue
        target_template = templates_by_contour[target]
        home = _home(_type_of(templates_by_contour[source]), section.heading, _type_of(target_template),
                     target_template)
        if home is None or home.id_prefix is None:
            stays.append(StaySpec(item=item_id, source=source,
                                  reason=_no_home_reason(section.heading, _type_of(target_template))))
            continue
        new_id = item_id
        if home.id_prefix != section.id_prefix:
            new_id = f"{home.id_prefix}{counters.get(home.id_prefix, 1)}"
            counters[home.id_prefix] = counters.get(home.id_prefix, 1) + 1
        new_line = moved_line(line, new_id)
        rest = home.item_id_pattern().fullmatch(new_line)
        if rest is None or (home.fields and read_fields(rest.group(2) or "", home.fields) is None):
            problems.append(f"{item} cannot be a {home.heading} item of {_label(target)}: its fields do not fit")
            continue
        moves.append(MoveSpec(item=item_id, source=source, target=target, target_heading=home.heading,
                              new_item=new_id, line=line, line_digest=text_digest(line)))
    problems.extend(_cap_problems(moves, texts_by_contour, templates_by_contour))
    return MovePlan(moves=moves, stays=stays, problems=problems)


def _cap_problems(moves: Sequence[MoveSpec], texts: Mapping[str, str],
                  templates: Mapping[str, ProjectTemplate]) -> List[str]:
    problems: List[str] = []
    for target, heading in sorted({(m.target, m.target_heading) for m in moves}):
        template = templates[target]
        section = next(s for s in template.itemised_sections() if s.heading == heading)
        held = len(item_lines(texts.get(target, ""), template, heading))
        incoming = sum(1 for m in moves if (m.target, m.target_heading) == (target, heading))
        outgoing = sum(1 for m in moves if m.source == target and
                       getattr(template.section_for_item_id(m.item), "heading", None) == heading)
        if section.max_items is not None and held + incoming - outgoing > section.max_items:
            problems.append(f"{heading} of {_label(target)} would hold {held + incoming - outgoing} items, over its "
                            f"cap of {section.max_items}")
    return problems


def edit_contour(contour: str, text: str, template: ProjectTemplate, moves: Sequence[MoveSpec]) -> str:
    """One contour's state text after `moves`: the lines of the items that leave it are removed, the lines of those
    that arrive inserted under their target heading (a line already there is not inserted twice, a line already gone
    is not missed, so the edit applied again changes nothing). Moves that touch no part of this contour are ignored."""
    leaving = [m.item for m in moves if m.source == contour]
    result = remove_items(text, template, leaving) if leaving else text
    for move in moves:
        if move.target != contour:
            continue
        if canonical_id(move.new_item) in {canonical_id(i) for i in item_ids(result, template)}:
            continue
        result = insert_items(result, template, move.target_heading, [moved_line(move.line, move.new_item)])
    return result


def apply_moves(texts: Mapping[str, str], templates: Mapping[str, ProjectTemplate],
                moves: Sequence[MoveSpec]) -> Dict[str, str]:
    """The state texts after `moves` (`edit_contour` of every contour a move touches); applying the moves again to
    the result changes nothing."""
    result = dict(texts)
    touched = {m.source for m in moves} | {m.target for m in moves}
    for contour in touched:
        result[contour] = edit_contour(contour, result.get(contour, ""), templates[contour], moves)
    return result


def child_skeleton(type_skeleton_state: str, child_template: ProjectTemplate, brief: str) -> str:
    """The state file a new child starts with: the type's skeleton `state.md` without the sections the child template
    does not name (the family's own), its Brief section holding `brief`. TemplateError when the template has no Brief
    section or the skeleton lacks it."""
    heading = next((s.heading for s in child_template.sections if s.section_class is SectionClass.OWNER_ONLY), None)
    body = drop_sections(type_skeleton_state, child_template)
    replaced = replace_section_body(body, child_template, heading, brief) if heading is not None else None
    if replaced is None:
        raise TemplateError("the child's state skeleton has no owner-only section for the brief")
    return replaced
