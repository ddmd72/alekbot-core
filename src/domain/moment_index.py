"""The generated index of the moment playbook and the per-project slice of its tree. Pure: stdlib and domain.

The moment files (`src/skills/playbook_moments/`, `domain/moment_playbook.py`) carry no `index.md`: every index is
generated here from the moments' own names and `When:` lines, so a name, a `When:` line and its index line can never
disagree. An index line says what a person or the main model needs to choose an entry: the moment, the mode of project
it is for, the input that brings it, and when it applies. The phrases below are model-facing: they are read in the
index of the served tree, so each states its value in words instead of repeating the file name's code.

`moment_tree` builds the `Playbook` (`domain/playbook.py`) a turn serves: of a ranked table the moments whose mode
restriction allows at least one contour of the project (the cut, `domain/moment_cut.py`); of an unranked table (the
events) every entry unrestricted in mode, unless each contour's type has its own variant of that event
(`MOMENT_EVENT_OVERRIDES`), and an entry restricted in mode (`_for_<type>`) only where it applies, by the same cut;
inputs are never cut here, the input is known only when the owner's message arrives. Every folder that holds a kept
file gets a generated `index.md` with one line per child.

Events are typed: an event points to its general entries (`MOMENT_EVENT_POINTERS`), and a project type may have its own
variant of an event (`MOMENT_EVENT_OVERRIDES`: an `events/<moment>_for_<type>.md` entry, a moment card, or no entry at
all). A run of that type gets its variant and never the general entries (`event_paths`): the general texts are written for
a project manager and its team, and a type like Learning, whose bot is a tutor, would read them as its own job. An event
without general entries (what a coaching programme's own run was started for) brings a text to such a type alone.

Public interface:
    INDEX_INPUT_PHRASES, INDEX_MODE_PHRASES           value -> the phrase an index line prints
    TABLE_LINES                                       table folder -> its line in the root index
    MOMENT_EVENT_POINTERS                             PlaybookEvent -> the paths of the entries code places
    MOMENT_EVENT_OVERRIDES                            PlaybookEvent -> project type -> the paths placed instead
    event_paths(event, project_type, pointers=, overrides=) -> tuple[str, ...]
    index_line(moment) -> str                         one index line of a moment
    moment_tree(files, updated, contours=None) -> Playbook
"""
from __future__ import annotations

from datetime import datetime
from types import MappingProxyType
from typing import Mapping, Optional, Sequence

from .moment_cut import Contour, mode_allows
from .moment_name import Restriction, RestrictionKind
from .moment_playbook import MOMENT_TABLES, Moment, bot_text, load_moment_playbook
from .moment_vocabulary import INPUT_DIMENSION, MODE_DIMENSION, ContourType, Dimension
from .playbook import INDEX_FILE, PLAYBOOK_ROOT, Playbook, PlaybookEvent, PlaybookFile
from .skill import sha256_text

INDEX_INPUT_PHRASES: Mapping[str, str] = MappingProxyType({
    "owner-message": "when the owner's message is what you are answering",
    "file-read": "when a file or an attachment you read in this turn brought it",
    "worker-result": "when an outside worker's finished or failed task brought it",
    "web-search": "when a web search result brought it",
    "specialist-answer": "when the answer of one of your own specialists inside this turn brought it",
    "checkpoint-due": "when a reminder you set for yourself fell due and started the run",
    "day-message": "when you write first, with the day's message of a programme",
    "code-signal": "when code counted a fact in the project's records at the start of the run",
    "lesson-state": "when the state of the open lesson shows it",
})
INDEX_MODE_PHRASES: Mapping[str, str] = MappingProxyType({
    "goal": "for a goal: work toward one result that ends the work",
    "area": "for an area: an ongoing zone with no end, kept to a standard or followed as a topic",
    "work": "for a work: a created or produced body of work, kept consistent with its canon",
    "case": "for a case: an open matter driven by outside events, followed to its deadlines",
    "goal-dispatcher": "for a goal whose result and way are both clear: execution against dates",
    "goal-engineer": "for a goal whose result is clear and whose way is not yet found",
    "goal-shaping": "for a goal whose result is not yet clear while the way to work is",
    "goal-mapping": "for a goal where neither the result nor the way is clear yet",
    "area-standard": "for an area kept to a standard on a cadence",
    "area-topic": "for an area followed as a topic of interest, with no standard",
    "learning": "for a learning project: a learner building a language, with code keeping the schedule",
    "learning-words": "for a learning project at the stage of building words",
    "learning-sentences": "for a learning project at the stage of building sentences",
    "learning-grammar": "for a learning project at the stage of working on grammar",
    "learning-independent": "for a learning project at the stage of independent use",
    "learning-assessment": "for a learning project while what the learner can do is being found out",
})
TABLE_LINES: Mapping[str, str] = MappingProxyType({
    "moments": (
        "entries for the moments of a project's work; code ranks them against each new input and names the ones that "
        "apply; each entry's name says which input and which kind of project it is for."),
    "events": (
        "entries code places when an event starts the run or reaches the turn (an outside worker's result delivered, "
        "a specialist's answer read inside the turn, the first run after a fold, a new project's first turn, the "
        "owner's return after a long gap, many outside items at once); they are never ranked."),
})
_FOLDER_LINE = "more entries of this table"
_ANY_MODE = "for a project of any type"
_ANY_INPUT = "whatever brought it"
MOMENT_EVENT_POINTERS: Mapping[PlaybookEvent, tuple[str, ...]] = MappingProxyType({
    PlaybookEvent.WORKER_RESULT: (PLAYBOOK_ROOT + "events/worker-result.md",),
    PlaybookEvent.DELEGATED_RESULT: (PLAYBOOK_ROOT + "events/specialist-answer.md",),
    PlaybookEvent.FOLD: (PLAYBOOK_ROOT + "events/after-fold.md",),
    PlaybookEvent.PROJECT_OPENED: (PLAYBOOK_ROOT + "events/project-opened.md",),
    PlaybookEvent.OWNER_RETURNS: (PLAYBOOK_ROOT + "events/owner-returns.md",),
    PlaybookEvent.MANY_ITEMS: (PLAYBOOK_ROOT + "events/many-items.md",),
})
def _own(*names: str) -> Mapping[ContourType, tuple[str, ...]]:
    return MappingProxyType({ContourType.LEARNING: tuple(
        f"{PLAYBOOK_ROOT}events/{n}_for_learning-or-learning-assessment.md" for n in names)})


# A project type's own variant of an event, placed instead of the general entries (`event_paths`). A row names
# `ContourType` -> paths under its event; no path means that the event brings that type no text at all.
# Learning's: the general texts of a new project, an owner's return, a worker's result and the first turn after a fold
# speak to the manager of a project, and a course meets those moments with its own steps, its summary, its hints on the
# learner's message and what the result's alert says. The last four events are the runs a course itself starts, one hint each,
# in an assessment too.
MOMENT_EVENT_OVERRIDES: Mapping[PlaybookEvent, Mapping[ContourType, tuple[str, ...]]] = MappingProxyType({
    PlaybookEvent.WORKER_RESULT: _own(),
    PlaybookEvent.PROJECT_OPENED: _own(),
    PlaybookEvent.OWNER_RETURNS: _own(),
    PlaybookEvent.FOLD: _own(),
    PlaybookEvent.COMEBACK: _own("week-of-silence"),
    PlaybookEvent.PAUSE_NOTE: _own("long-pause-note"),
    PlaybookEvent.WELCOME_BACK: _own("the-agreed-day-back"),
    PlaybookEvent.CALL_REPORT: _own("call-report-in"),
})


def event_paths(event: PlaybookEvent, project_type: str,
                pointers: Mapping[PlaybookEvent, Sequence[str]] = MOMENT_EVENT_POINTERS,
                overrides: Mapping[PlaybookEvent, Mapping[ContourType, Sequence[str]]] = MOMENT_EVENT_OVERRIDES,
                ) -> tuple[str, ...]:
    """The entries an event points to in a run of `project_type`: the type's own variant when it has one, never
    together with the general entries; else the general entries (none when the event has none)."""
    for kind, paths in overrides.get(event, {}).items():
        if kind.value == project_type:
            return tuple(paths)
    return tuple(pointers.get(event, ()))


def index_line(moment: Moment) -> str:
    """One index line of a moment: `- `<file name>` — <moment>; <mode part>; <input part> — <When>` in a ranked
    table; in an unranked one `- `<file name>` — <When>`, with the mode and input parts only for a dimension its name
    restricts."""
    file_name = moment.path.rsplit("/", 1)[-1]
    name = moment.name
    mode = _part(name.mode, MODE_DIMENSION, INDEX_MODE_PHRASES, _ANY_MODE, "not ")
    owner_input = _part(name.input, INPUT_DIMENSION, INDEX_INPUT_PHRASES, _ANY_INPUT, "except ")
    if MOMENT_TABLES[moment.table] is None:
        restricted = [
            part for part, restriction in ((mode, name.mode), (owner_input, name.input))
            if restriction.kind is not RestrictionKind.ANY
        ]
        head = f"- `{file_name}` — " + ("; ".join(restricted) + " — " if restricted else "")
        return head + moment.when
    return f"- `{file_name}` — " + "; ".join((name.moment.replace("-", " "), mode, owner_input)) + " — " + moment.when


def moment_tree(
    files: Mapping[str, str], updated: datetime, contours: Optional[Sequence[Contour]] = None,
) -> Playbook:
    """The tree a turn serves: `files` (path relative to the playbook root -> raw text) parsed and checked, cut to the
    moments of ranked tables that apply on at least one of `contours` (None: no cut; `()`: only moments unrestricted
    in mode), with a generated `index.md` in the root and in every folder that holds a kept file."""
    loaded = load_moment_playbook(files)
    kept = [
        moment for table, moments in loaded.tables.items() for moment in moments
        if (_event_kept(moment, contours) if MOMENT_TABLES[table] is None else _applies(moment, contours))
    ]
    tree: dict[str, PlaybookFile] = {}
    for moment in kept:
        text = bot_text(files[moment.path[len(PLAYBOOK_ROOT):]])   # the bot never reads the ranker's `Rank:` line
        tree[moment.path] = PlaybookFile(path=moment.path, text=text, sha256=sha256_text(text))
    folders: dict[str, list[str]] = {}
    for table in MOMENT_TABLES:
        in_table = [m for m in kept if m.table == table]
        if not in_table:
            continue
        folders.setdefault(PLAYBOOK_ROOT, []).append(f"- `{table}/` — {TABLE_LINES[table]}")
        for moment in in_table:
            _add_to_folders(folders, moment)
    for folder, lines in folders.items():
        text = "\n".join(lines) + "\n"
        tree[folder + INDEX_FILE] = PlaybookFile(path=folder + INDEX_FILE, text=text, sha256=sha256_text(text))
    return Playbook(files=MappingProxyType(dict(sorted(tree.items()))), updated=updated)


def _add_to_folders(folders: dict[str, list[str]], moment: Moment) -> None:
    """Add the moment's line to its folder's index, and each folder's own line to its parent's, up to the table."""
    segments = moment.path[len(PLAYBOOK_ROOT):].split("/")
    folders.setdefault(PLAYBOOK_ROOT + "/".join(segments[:-1]) + "/", []).append(index_line(moment))
    for depth in range(len(segments) - 1, 1, -1):
        parent = PLAYBOOK_ROOT + "/".join(segments[:depth - 1]) + "/"
        line = f"- `{segments[depth - 1]}/` — {_FOLDER_LINE}"
        if line not in folders.setdefault(parent, []):
            folders[parent].append(line)


def _event_kept(moment: Moment, contours: Optional[Sequence[Contour]]) -> bool:
    """An entry of an unranked table: one restricted in mode (a type's own variant) where it applies on a contour; one
    unrestricted in every slice, except where each contour's type has its own variant of its event (no contour, or no
    cut, keeps it)."""
    if moment.name.mode.kind is not RestrictionKind.ANY:
        return _applies(moment, contours)
    if not contours:
        return True
    for event, paths in MOMENT_EVENT_POINTERS.items():
        if moment.path in paths and all(c.type in MOMENT_EVENT_OVERRIDES.get(event, {}) for c in contours):
            return False
    return True


def _applies(moment: Moment, contours: Optional[Sequence[Contour]]) -> bool:
    if contours is None:
        return True
    if not contours:
        return moment.name.mode.kind is RestrictionKind.ANY
    return any(mode_allows(moment.name.mode, contour) for contour in contours)


def _part(restriction: Restriction, dimension: Dimension, phrases: Mapping[str, str], any_text: str,
          not_prefix: str) -> str:
    if restriction.kind is RestrictionKind.ANY:
        return any_text
    items = _items(dimension, restriction.values)
    if restriction.kind is RestrictionKind.ONLY:
        return " or ".join(phrases[item] for item in items)
    return " or ".join(not_prefix + phrases[item] for item in items)


def _items(dimension: Dimension, values: frozenset[str]) -> list[str]:
    """The values in vocabulary order, a contour type standing for its modes when the restriction holds all of them."""
    items: list[str] = []
    covered: set[str] = set()
    for group, members in dimension.groups.items():
        if values.issuperset(members):
            items.append(group)
            covered.update(members)
    items.extend(values - covered)

    def order(item: str) -> int:
        return dimension.values.index(dimension.groups[item][0] if item in dimension.groups else item)

    return sorted(items, key=order)
