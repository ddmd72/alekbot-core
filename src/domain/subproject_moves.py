"""The moves of a restructure: which items may change contour, where each lands, and the fold's application of the
moves the owner confirmed (alek-ops design `project_subprojects_design.md` §5; cards SP7, SP4). Pure: stdlib and domain
only.

A contour is the project (`""`) or one of its subprojects (its id, `S1`…). An item moves from the contour whose state
file holds its line to another contour's section, by the fixed table `MOVE_HOMES`: the same section of the same type
for every itemised section of a pack, and the three pairs of different types that hold the same kind of thing (an
area's Topics and a goal's Notes, an area's Ideas and a goal's Parked, Agenda and Agenda). Everything else has no home
and stays where it is, each with its reason in words: a goal has no place for recurring checks, an area none for
milestones, risks, waits or lessons. Decisions in force, Open questions, the Handoff, the registries and the notes
files are the family's and never move; an id of one of them, or an id nothing leads, is a problem and the whole
proposal is refused.

The press only records; the fold moves. `plan_moves` decides a proposal's moves, stays and problems over the live
files; the owner's press stores one MOVED event per move (the item, where it leaves, where it lands) and writes no file.
The next fold applies the structure events past its watermark in code, before it builds the model's inputs
(`apply_structure`): a child opened without a file starts from its skeleton (`child_skeleton`, with the Brief it opened
with), and each moved item's line is put into its target and taken out of its source, in memory. The fold writes the
results with its own crash-safe writes (its stored output is re-applied from the same inputs), so a move is never half
done and a refused or never-folded press leaves no file behind. The model then reads the files as they are after the
moves.

One id space per family, allocated in one place: the fold. A moved item keeps its id when its target section has the
same prefix; otherwise it takes the next free id of the target's prefix at the fold (counted over every contour and the
log, the space the fold's new items take theirs from, so nothing collides), and the id it left is never reused. The
line is carried over as it is with only its id replaced, so its fields keep their positions (an area's Topics
`topic · note` becomes a goal's Notes `subject · note`). An item the fold no longer finds in its source (gone, or
already in its target), or one whose target is closed or full, stays where it is, and its log line says why.

Waived on purpose (one concept, several small types): the plan of a proposal and what the fold made of the moves.

Public interface:
    MOVE_HOMES                                      the table of movable sections
    FAMILY_HEADINGS                                 the sections that never move
    MovePlan                                        the moves, the stays and the problems of a proposal
    family_free_ids(...) -> Dict[str, str]          the next free id of every item prefix over the family
    plan_moves(...) -> MovePlan
    moved_line(line, new_id) -> str                 an item line with its id replaced
    child_skeleton(type_skeleton_state, child_template, brief) -> str
    FamilyStructure                                 the contours' texts after the structure events, and their lines
    apply_structure(...) -> FamilyStructure         the fold's application of the structure events
"""
import re
from dataclasses import dataclass, field
from typing import Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from .project_composition import DECISIONS_HEADING, QUESTIONS_HEADING
from .project_fold import drop_sections, insert_items, item_lines, remove_items, replace_section_body
from .project_fold_inputs import next_free_ids
from .project_proposal import MoveSpec, StaySpec
from .project_template import ProjectTemplate, SectionClass, StateSection, TemplateError, canonical_id, read_fields
from .subproject import StructureEvent, StructureEventKind, structure_line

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


def _fits(home: StateSection, line: str, item_id: str) -> bool:
    """Whether `line`, led by an id of `home`'s prefix in place of `item_id`, is a line `home` reads with its fields."""
    rest = home.item_id_pattern().fullmatch(moved_line(line, f"{home.id_prefix}{_number(item_id)}"))
    return rest is not None and not (home.fields and read_fields(rest.group(2) or "", home.fields) is None)


def plan_moves(texts_by_contour: Mapping[str, str], templates_by_contour: Mapping[str, ProjectTemplate],
               requested: Sequence[Tuple[str, str]]) -> MovePlan:
    """Decide the `requested` moves, each `(item id, target contour)`, over the family's state texts (`""` the project;
    a child the proposal opens is a contour too, with its skeleton as its text). An unknown id, an id of a section
    that never moves, a target that is no contour of the family, an item sent where it already is, an item named twice,
    a line whose fields do not fit its target section and a target section left over its cap are problems; an item
    whose section has no home in the target's type is a stay with its reason; every other item is a move. No id is
    given here: the fold that applies the move decides it (`apply_structure`)."""
    moves: List[MoveSpec] = []
    stays: List[StaySpec] = []
    problems: List[str] = []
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
        if not _fits(home, line, item_id):
            problems.append(f"{item} cannot be a {home.heading} item of {_label(target)}: its fields do not fit")
            continue
        moves.append(MoveSpec(item=item_id, source=source, target=target, target_heading=home.heading, line=line))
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


def child_skeleton(type_skeleton_state: str, child_template: ProjectTemplate, brief: Optional[str]) -> str:
    """The state file a new child starts with: the type's skeleton `state.md` without the sections the child template
    does not name (the family's own), its Brief section holding `brief` (None: the skeleton's own). TemplateError when
    the template has no Brief section or the skeleton lacks it."""
    heading = next((s.heading for s in child_template.sections if s.section_class is SectionClass.OWNER_ONLY), None)
    body = drop_sections(type_skeleton_state, child_template)
    if brief is None and heading is not None and replace_section_body(body, child_template, heading, "") is not None:
        return body
    replaced = replace_section_body(body, child_template, heading, brief or "") if heading is not None else None
    if replaced is None:
        raise TemplateError("the child's state skeleton has no owner-only section for the brief")
    return replaced


@dataclass(frozen=True)
class FamilyStructure:
    """What the fold made of the structure events it applies: each contour's state text after them (`""` the project,
    a child id), the text of each event's `[subproject]` log line in event order, and the ids that left the family
    under a new id (an `add` never reuses one)."""
    texts: Dict[str, str]
    lines: Tuple[str, ...] = ()
    left: Tuple[str, ...] = ()


def _find(text: str, template: ProjectTemplate, item: str) -> Optional[Tuple[StateSection, str, str]]:
    """The section, id and line of the item `item` leads in `text`, or None."""
    wanted = canonical_id(item)
    for section in template.itemised_sections():
        for item_id, line in item_lines(text, template, section.heading):
            if canonical_id(item_id) == wanted:
                return section, item_id, line
    return None


def apply_structure(texts: Mapping[str, str], templates: Mapping[str, ProjectTemplate],
                    events: Sequence[StructureEvent], *, log_text: str, starts: Optional[Mapping[str, str]] = None,
                    closing: Collection[str] = ()) -> FamilyStructure:
    """Apply the structure events a fold logs to the family's state texts, in memory (module docstring).

    `texts` and `templates` are by contour: the project (`""`) and every child the fold folds; `starts` the text a
    child starts from when its file holds nothing yet (its skeleton with its Brief); `closing` the children the fold
    folds as closing, which take no item. Each MOVED event, in order, moves its item's line from its source to its
    target: the id kept when the target section has the same prefix, else the next free id of the target's prefix
    (`family_free_ids` over the texts and `log_text`, counted on from move to move). An item that is not in its source
    any more, a target that is not open in this fold, a target section with no home or no room, or a line that does
    not fit its target stays, and its line says why. Every event gets its line (`structure_line`). Pure: the same
    inputs give the same texts and lines (the fold's re-apply rule)."""
    starts = starts or {}
    result = {contour: text if text.strip() or contour not in starts else starts[contour]
              for contour, text in texts.items()}
    counters = {prefix: _number(free) for prefix, free in family_free_ids(templates, result, log_text).items()}
    lines: List[str] = []
    left: List[str] = []
    for event in events:
        if event.kind is not StructureEventKind.MOVED:
            lines.append(structure_line(event))
            continue
        new_id, stayed = _apply_move(event, result, templates, counters, closing)
        if new_id is not None and canonical_id(new_id) != canonical_id(event.item or ""):
            left.append(event.item or "")
        lines.append(structure_line(event, new_item=new_id, stayed=stayed))
    return FamilyStructure(texts=result, lines=tuple(lines), left=tuple(left))


def _apply_move(event: StructureEvent, texts: Dict[str, str], templates: Mapping[str, ProjectTemplate],
                counters: Dict[str, int], closing: Collection[str]) -> Tuple[Optional[str], Optional[str]]:
    """Move one item in `texts` (the line inserted into the target first, then removed from the source); (the id it
    took, None), or (None, why it stayed)."""
    source, target, item = event.source or "", event.subproject, event.item or ""
    if target not in templates or target in closing:
        return None, f"{_label(target)} is not open at this fold"
    if source not in templates:
        return None, f"{_label(source)} is closed and folded, so nothing moves out of it any more"
    found = _find(texts.get(source, ""), templates[source], item)
    if found is None:
        if _find(texts.get(target, ""), templates[target], item) is not None:
            return None, f"it is in {_label(target)} already"
        return None, f"it is no longer in {_label(source)}"
    section, item_id, line = found
    target_template = templates[target]
    home = _home(_type_of(templates[source]), section.heading, _type_of(target_template), target_template)
    if home is None or home.id_prefix is None:
        return None, _no_home_reason(section.heading, _type_of(target_template))
    held = len(item_lines(texts.get(target, ""), target_template, home.heading))
    if home.max_items is not None and held + 1 > home.max_items:
        return None, f"{home.heading} of {_label(target)} is full"
    if not _fits(home, line, item_id):
        return None, f"it cannot be a {home.heading} item of {_label(target)}: its fields do not fit"
    new_id = item_id if home.id_prefix == section.id_prefix else f"{home.id_prefix}{counters.get(home.id_prefix, 1)}"
    try:
        inserted = insert_items(texts.get(target, ""), target_template, home.heading, [moved_line(line, new_id)])
    except ValueError:
        return None, f"the file of {_label(target)} has no {home.heading} section"
    if new_id != item_id:
        counters[home.id_prefix] = counters.get(home.id_prefix, 1) + 1
    texts[target] = inserted
    texts[source] = remove_items(texts.get(source, ""), templates[source], [item_id])
    return new_id, None
