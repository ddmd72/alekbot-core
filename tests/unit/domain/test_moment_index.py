"""The generated index and the per-project slice of the moment playbook (`domain/moment_index.py`)."""
from datetime import datetime, timezone

import pytest

from src.domain.moment_cut import Contour
from src.domain.moment_index import (
    INDEX_INPUT_PHRASES, INDEX_MODE_PHRASES, MOMENT_EVENT_POINTERS, TABLE_LINES, index_line, moment_tree,
)
from src.domain.moment_playbook import MOMENT_TABLES, load_moment_playbook
from src.domain.moment_vocabulary import INPUTS, MODES, ContourType
from src.domain.playbook import index_children
from src.domain.skill import sha256_text

UPDATED = datetime(2026, 12, 1, tzinfo=timezone.utc)
GOAL = Contour(("Garden shed",), ContourType.GOAL)
AREA = Contour(("Car",), ContourType.AREA)
WORK = Contour(("p1",), ContourType.WORK)
OWNER = INDEX_INPUT_PHRASES["owner-message"]


def _file(when: str = "when a step is reported.") -> str:
    return f"When: {when}\n\nRead the report against the plan.\n"


FILES = {
    "moments/new-work_by_owner-message.md": _file("when work is added."),
    "moments/step-reported_by_owner-message_for_goal.md": _file(),
    "moments/check-reported_by_owner-message_for_area.md": _file("when a check is reported."),
    "moments/status-asked_not-by_file-read_not-for_goal-shaping.md": _file("when status is asked."),
    "events/worker-result.md": _file("when a worker returns."),
    "events/specialist-answer.md": _file("when a specialist answers."),
    "events/after-fold.md": _file("when a fold happened."),
    "events/odd_by_worker-result-or-web-search_for_area.md": _file("when odd."),
}


def _moment(name: str):
    playbook = load_moment_playbook({name: _file("when it applies.")})
    return next(m for moments in playbook.tables.values() for m in moments)


@pytest.mark.parametrize("name, expected", [
    ("moments/new-work_by_owner-message.md",
     f"- `new-work_by_owner-message.md` — new work; for a project of any type; {OWNER} — when it applies."),
    ("moments/new-work.md",
     "- `new-work.md` — new work; for a project of any type; whatever brought it — when it applies."),
    ("moments/step-reported_by_owner-message_for_goal.md",
     f"- `step-reported_by_owner-message_for_goal.md` — step reported; {INDEX_MODE_PHRASES['goal']}; {OWNER}"
     " — when it applies."),
    ("moments/status-asked_not-by_file-read_not-for_goal-shaping.md",
     f"- `status-asked_not-by_file-read_not-for_goal-shaping.md` — status asked; not {INDEX_MODE_PHRASES['goal-shaping']}; "
     f"except {INDEX_INPUT_PHRASES['file-read']} — when it applies."),
    ("moments/x_not-for_goal-shaping-or-area-topic.md",
     f"- `x_not-for_goal-shaping-or-area-topic.md` — x; not {INDEX_MODE_PHRASES['goal-shaping']} or "
     f"not {INDEX_MODE_PHRASES['area-topic']}; whatever brought it — when it applies."),
    ("moments/x_for_goal-dispatcher-or-area.md",
     f"- `x_for_goal-dispatcher-or-area.md` — x; {INDEX_MODE_PHRASES['goal-dispatcher']} or "
     f"{INDEX_MODE_PHRASES['area']}; whatever brought it — when it applies."),
    ("moments/x_by_worker-result-or-web-search.md",
     f"- `x_by_worker-result-or-web-search.md` — x; for a project of any type; "
     f"{INDEX_INPUT_PHRASES['worker-result']} or {INDEX_INPUT_PHRASES['web-search']} — when it applies."),
    ("events/worker-result.md", "- `worker-result.md` — when it applies."),
    ("events/odd_by_web-search_for_area.md",
     f"- `odd_by_web-search_for_area.md` — {INDEX_MODE_PHRASES['area']}; {INDEX_INPUT_PHRASES['web-search']}"
     " — when it applies."),
])
def test_index_line(name, expected):
    assert index_line(_moment(name)) == expected


def _tree(contours):
    return moment_tree(FILES, UPDATED, contours)


def _tags(tree, table="moments"):
    return {p.rsplit("/", 1)[-1][:-3] for p in tree.files if f"/{table}/" in p and not p.endswith("index.md")}


def test_a_goal_slice():
    assert _tags(_tree([GOAL])) == {
        "new-work_by_owner-message", "step-reported_by_owner-message_for_goal",
        "status-asked_not-by_file-read_not-for_goal-shaping"}


def test_a_goal_in_a_mode_the_not_list_names_loses_that_moment():
    shaping = Contour(("Garden shed",), ContourType.GOAL, "goal-shaping")
    assert "status-asked_not-by_file-read_not-for_goal-shaping" not in _tags(_tree([shaping]))


def test_an_area_slice():
    assert _tags(_tree([AREA])) == {
        "new-work_by_owner-message", "check-reported_by_owner-message_for_area",
        "status-asked_not-by_file-read_not-for_goal-shaping"}


def test_both_contours_hold_both():
    assert len(_tags(_tree([GOAL, AREA]))) == 4


def test_a_work_slice_holds_the_moments_without_a_mode_for_it():
    assert _tags(_tree([WORK])) == {"new-work_by_owner-message", "status-asked_not-by_file-read_not-for_goal-shaping"}


def test_no_contours_holds_only_moments_unrestricted_in_mode():
    assert _tags(_tree(())) == {"new-work_by_owner-message"}


def test_none_is_no_cut():
    assert len(_tags(_tree(None))) == 4


# An event unrestricted in mode is kept in every slice; one restricted to a type (`_for_<type>`) only where that type
# applies, like a ranked moment (U1: a type's own event variant never reaches another type's slice).
@pytest.mark.parametrize("contours, typed_kept", [
    (None, True), ((), False), ([GOAL], False), ([AREA], True), ([GOAL, AREA], True), ([WORK], False)])
def test_events_are_kept_in_every_slice(contours, typed_kept):
    general = {"worker-result", "specialist-answer", "after-fold"}
    assert _tags(_tree(contours), "events") == (
        general | {"odd_by_worker-result-or-web-search_for_area"} if typed_kept else general)


@pytest.mark.parametrize("contours", [None, (), [GOAL], [AREA], [GOAL, AREA], [WORK]])
def test_every_index_lists_exactly_its_folders_children(contours):
    tree = _tree(contours)
    indexes = [f for f in tree.files.values() if f.is_index]
    assert indexes
    for file in indexes:
        folder = file.path[:-len("index.md")]
        expected = sorted({
            p[len(folder):].split("/")[0] + ("/" if "/" in p[len(folder):] else "")
            for p in tree.files if p.startswith(folder) and p != file.path
        })
        listed = index_children(file.text)
        assert sorted(listed) == expected and len(listed) == len(set(listed)), file.path
        assert all(not line.endswith(" ") for line in file.text.splitlines())


def test_the_root_lists_the_tables_that_keep_a_file_in_table_order():
    assert index_children(_tree([GOAL]).files["playbook/index.md"].text) == [f"{t}/" for t in MOMENT_TABLES]
    only_events = moment_tree({k: v for k, v in FILES.items() if k.startswith("events/")}, UPDATED, [GOAL])
    assert index_children(only_events.files["playbook/index.md"].text) == ["events/"]
    assert "playbook/moments/index.md" not in only_events.files


def test_the_root_index_prints_the_table_lines():
    root = _tree([GOAL]).files["playbook/index.md"].text
    for table, line in TABLE_LINES.items():
        assert f"- `{table}/` — {line}" in root


def test_raw_text_and_sha_are_kept_and_the_date_is_passed_through():
    tree = _tree([GOAL])
    entry = tree.files["playbook/moments/new-work_by_owner-message.md"]
    assert entry.text == FILES["moments/new-work_by_owner-message.md"] and entry.sha256 == sha256_text(entry.text)
    assert tree.updated == UPDATED


def test_a_subfolder_gets_its_own_index_and_a_line_in_its_parent():
    files = {"moments/more/new-work.md": _file("when work is added."), "moments/status-asked.md": _file()}
    tree = moment_tree(files, UPDATED, None)
    assert sorted(index_children(tree.files["playbook/moments/index.md"].text)) == ["more/", "status-asked.md"]
    assert index_children(tree.files["playbook/moments/more/index.md"].text) == ["new-work.md"]


def test_phrase_tables_cover_the_vocabulary():
    assert set(INDEX_INPUT_PHRASES) == set(INPUTS)
    assert set(INDEX_MODE_PHRASES) == set(MODES) | {t.value for t in ContourType}
    assert set(TABLE_LINES) == set(MOMENT_TABLES)


def test_event_pointers_name_paths_of_the_events_table():
    assert all(p.startswith("playbook/events/") for paths in MOMENT_EVENT_POINTERS.values() for p in paths)


def test_the_served_tree_and_its_index_never_carry_the_rank_line():
    files = {"moments/felt-arrived.md": "When: the felt arrived\nRank: the roofing felt for the shed was delivered\n\n"
                                        "Check the felt.\n",
             "events/worker-result.md": "When: a worker's result arrived\n\nRead it.\n"}
    tree = moment_tree(files, datetime(2026, 12, 7, tzinfo=timezone.utc))
    card = tree.get("playbook/moments/felt-arrived.md")
    assert card.text == "When: the felt arrived\n\nCheck the felt.\n" and card.sha256 == sha256_text(card.text)
    assert tree.get("playbook/events/worker-result.md").text == files["events/worker-result.md"]
    assert all("Rank" not in f.text and "roofing felt" not in f.text for f in tree.files.values())


# --- typed events: a project type's own variant of an event --------------------------------------------------------

from src.domain.moment_index import MOMENT_EVENT_OVERRIDES, event_paths  # noqa: E402
from src.domain.moment_name import Restriction, RestrictionKind, parse_moment_name  # noqa: E402
from src.domain.playbook import PlaybookEvent  # noqa: E402

LEARNING = Contour(("Lessons",), ContourType.LEARNING)
GENERAL_EVENT_PATHS = {
    PlaybookEvent.WORKER_RESULT: ("playbook/events/worker-result.md",),
    PlaybookEvent.DELEGATED_RESULT: ("playbook/events/specialist-answer.md",),
    PlaybookEvent.FOLD: ("playbook/events/after-fold.md",),
    PlaybookEvent.PROJECT_OPENED: ("playbook/events/project-opened.md",),
    PlaybookEvent.OWNER_RETURNS: ("playbook/events/owner-returns.md",),
    PlaybookEvent.MANY_ITEMS: ("playbook/events/many-items.md",),
}


# What a run of a coaching programme was started for: no general entry, so a type without a row of its own gets nothing.
PROGRAMME_EVENTS = (PlaybookEvent.COMEBACK, PlaybookEvent.PAUSE_NOTE, PlaybookEvent.WELCOME_BACK,
                    PlaybookEvent.CALL_REPORT)


@pytest.mark.parametrize("project_type", ["goal", "area", "work", "case"])
def test_the_manager_types_get_exactly_the_general_event_entries(project_type):
    assert {event: event_paths(event, project_type) for event in PlaybookEvent} == {
        **GENERAL_EVENT_PATHS, **{event: () for event in PROGRAMME_EVENTS}}


def test_learning_has_its_own_entry_for_its_own_runs_none_for_a_managers_events_and_the_general_ones_for_the_rest():
    own = dict(zip(PROGRAMME_EVENTS, ("week-of-silence", "long-pause-note", "the-agreed-day-back", "call-report-in")))
    assert {event: event_paths(event, "learning") for event in PlaybookEvent} == {
        **{event: GENERAL_EVENT_PATHS[event] for event in (PlaybookEvent.DELEGATED_RESULT, PlaybookEvent.MANY_ITEMS)},
        **{event: () for event in (PlaybookEvent.WORKER_RESULT, PlaybookEvent.PROJECT_OPENED,
                                   PlaybookEvent.OWNER_RETURNS, PlaybookEvent.FOLD)},
        **{event: (f"playbook/events/{name}_for_learning-or-learning-assessment.md",) for event, name in own.items()}}


def test_a_type_without_a_variant_or_outside_the_types_gets_the_general_entries():
    overrides = {PlaybookEvent.FOLD: {ContourType.AREA: ("playbook/events/after-fold_for_area.md",)}}
    assert event_paths(PlaybookEvent.FOLD, "area", MOMENT_EVENT_POINTERS, overrides) == (
        "playbook/events/after-fold_for_area.md",)
    assert event_paths(PlaybookEvent.FOLD, "goal", MOMENT_EVENT_POINTERS, overrides) == GENERAL_EVENT_PATHS[
        PlaybookEvent.FOLD]
    assert event_paths(PlaybookEvent.FOLD, "unknown") == GENERAL_EVENT_PATHS[PlaybookEvent.FOLD]
    assert event_paths(PlaybookEvent.FOLD, "goal", {}, {}) == ()


def test_every_override_names_a_type_variant():
    """A variant is of its own type alone and of every mode a run of it may have, one of the run alone too."""
    for event, by_type in MOMENT_EVENT_OVERRIDES.items():
        for kind, paths in by_type.items():
            own = Restriction(RestrictionKind.ONLY, frozenset(v for v, mode in MODES.items() if mode.type is kind))
            assert all(parse_moment_name(p.rsplit("/", 1)[-1]).mode == own for p in paths), (event, kind)
            assert paths or event in MOMENT_EVENT_POINTERS, (event, kind)        # no entry: a general one is silenced


TYPED_FILES = {
    **{k: v for k, v in FILES.items() if k.startswith("events/")},
    "events/after-fold_for_learning.md": _file("when a fold happened in a learning project."),
}


@pytest.mark.parametrize("contours, kept", [
    (None, {"worker-result", "specialist-answer", "after-fold", "after-fold_for_learning",
            "odd_by_worker-result-or-web-search_for_area"}),
    ((), {"worker-result", "specialist-answer", "after-fold"}),
    ([GOAL], {"worker-result", "specialist-answer", "after-fold"}),
    ([AREA], {"worker-result", "specialist-answer", "after-fold", "odd_by_worker-result-or-web-search_for_area"}),
    ([LEARNING], {"worker-result", "specialist-answer", "after-fold_for_learning"}),
    ([LEARNING, GOAL], {"worker-result", "specialist-answer", "after-fold", "after-fold_for_learning"}),
])
def test_a_types_event_is_kept_only_where_it_applies_and_replaces_the_general_one_where_every_part_has_it(
        contours, kept, monkeypatch):
    # The shipped table has no variant since P5b1 (COACHING_PLATFORM_RFC §6.3), so the cut is checked against a table
    # that gives Learning its own fold entry, the row the shipped table held before.
    import src.domain.moment_index as moment_index
    monkeypatch.setattr(moment_index, "MOMENT_EVENT_OVERRIDES", {
        PlaybookEvent.FOLD: {ContourType.LEARNING: ("playbook/events/after-fold_for_learning.md",)}})
    assert _tags(moment_tree(TYPED_FILES, UPDATED, contours), "events") == kept
