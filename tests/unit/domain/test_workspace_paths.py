"""Path rule, kinds, generations and reminder-field values (AGENT_WORKSPACE_RFC §6, §7.2, §8.3)."""
from datetime import datetime, timezone

import pytest

from src.domain.exceptions import WorkspaceConflict, WorkspaceRefused
from src.domain.workspace import (
    BINDING_INSTRUCTION_NOTE,
    BINDING_NOT_APPLIED,
    BINDING_ONE_REMINDER,
    COMMANDS,
    MUTATING_COMMANDS,
    ReminderField,
    binding_system_line,
    fire_key,
    folder_of,
    is_text,
    parse_generation,
    parse_reminder_field,
    parse_workspace_path,
    validate_workspace_file,
    workspace_kind,
)


class TestPathRule:
    @pytest.mark.parametrize("raw,expected", [
        ("projects/garden-shed.md", "projects/garden-shed.md"),
        ("workspace:projects/garden-shed.md", "projects/garden-shed.md"),
        ("  references/where_things_live.txt ", "references/where_things_live.txt"),
        ("scratch/a/b/draft.v2.md", "scratch/a/b/draft.v2.md"),
        ("binary_files/lease.pdf", "binary_files/lease.pdf"),
    ])
    def test_valid_file_paths(self, raw, expected):
        assert parse_workspace_path(raw) == expected

    @pytest.mark.parametrize("raw,rule", [
        ("Projects/a.md", "lowercase"),
        ("projects/a:b.md", "lowercase"),
        ("projects/../x.md", "'..' are not allowed"),
        ("projects/./x.md", "'..' are not allowed"),
        ("projects/.hidden.md", "starts with a letter or digit"),
        ("/projects/a.md", "no leading '/'"),
        ("projects//a.md", "no '//'"),
        ("notes/a.md", "start with cases/, projects/, references/, scratch/ or binary_files/"),
        ("projects/a", "needs an extension"),
        ("projects/a/b/c/d/e/f/g/h.md", "at most 8 segments"),  # 9 segments
        ("projects/" + "a" * 189 + ".md", "at most 200 characters"),  # 201 characters
        ("projects/a.md/", "no trailing '/'"),
        ("", "a path is required"),
    ])
    def test_invalid_paths_name_the_rule(self, raw, rule):
        with pytest.raises(WorkspaceRefused) as e:
            parse_workspace_path(raw)
        assert rule in str(e.value)
        assert str(e.value).startswith("invalid workspace path")
        assert e.value.reason == "path"

    @pytest.mark.parametrize("raw,tool", [
        ("drive:01ABC", "work_with_drive_files"),
        ("skill:flight-status/references/airlines.md", "open_file"),
        ("report (1).pdf", "copy"),
    ])
    def test_refs_of_other_stores_name_the_right_tool(self, raw, tool):
        with pytest.raises(WorkspaceRefused) as e:
            parse_workspace_path(raw)
        assert tool in str(e.value)
        assert e.value.reason == "wrong_store"

    @pytest.mark.parametrize("raw,expected", [
        ("", ""),
        ("workspace:", ""),
        ("projects", "projects/"),
        ("projects/", "projects/"),
        ("workspace:projects/garden/", "projects/garden/"),
        ("projects/garden", "projects/garden/"),
        ("projects/garden-shed.md", "projects/garden-shed.md"),
    ])
    def test_folders_for_view_and_history(self, raw, expected):
        assert parse_workspace_path(raw, allow_folder=True) == expected

    def test_unknown_folder_is_refused_even_for_view(self):
        with pytest.raises(WorkspaceRefused):
            parse_workspace_path("notes/", allow_folder=True)


class TestKinds:
    @pytest.mark.parametrize("path,kind", [
        ("projects/a.md", "text"), ("references/r.txt", "text"), ("binary_files/data.csv", "text"),
        ("binary_files/t.tsv", "text"), ("binary_files/c.json", "text"), ("binary_files/c.yaml", "text"), ("binary_files/c.yml", "text"),
        ("binary_files/lease.pdf", "binary"), ("binary_files/photo.jpg", "binary"),
    ])
    def test_kind_from_extension(self, path, kind):
        assert workspace_kind(path) == kind

    def test_text_needs_utf8_too(self):
        assert is_text("binary_files/a.txt", "привіт".encode("utf-8"))
        assert not is_text("binary_files/a.txt", b"\xff\xfe\x00bad")
        assert not is_text("binary_files/a.pdf", b"plain")

    def test_folder_of(self):
        assert folder_of("projects/a/b.md") == "projects/"
        assert folder_of("binary_files/lease.pdf") == "binary_files/"


class TestCommands:
    def test_ten_commands_seven_mutating(self):
        assert COMMANDS == (
            "view", "create", "str_replace", "insert", "delete", "rename", "copy", "history", "restore", "grep",
        )
        assert MUTATING_COMMANDS == {"create", "str_replace", "insert", "delete", "rename", "copy", "restore"}


class TestGeneration:
    @pytest.mark.parametrize("raw", [None, "", " ", "none", "NULL", "n/a", "0", 0])
    def test_not_given(self, raw):
        assert parse_generation(raw) is None

    @pytest.mark.parametrize("raw,expected", [("101", 101), (" 102 ", 102), (103, 103)])
    def test_given(self, raw, expected):
        assert parse_generation(raw) == expected

    @pytest.mark.parametrize("raw", ["abc", "-5", "1.5", True])
    def test_invalid(self, raw):
        with pytest.raises(WorkspaceRefused) as e:
            parse_generation(raw)
        assert e.value.reason == "generation"


class TestFireKey:
    def test_shape(self):
        due = datetime(2026, 10, 20, 6, 0, tzinfo=timezone.utc)
        assert fire_key("1729401234567", due) == "reminder:1729401234567@2026-10-20T06:00:00+00:00"


class TestReminderField:
    @pytest.mark.parametrize("raw", ["remove", "REMOVE", " Remove "])
    def test_remove_clears(self, raw):
        assert parse_reminder_field(raw) == ReminderField(clear=True)
        assert parse_reminder_field(raw).provided

    @pytest.mark.parametrize("raw", [None, "", "  ", "none", "None", "null", "NULL", "n/a", "N/A"])
    def test_fillers_mean_not_provided(self, raw):
        assert parse_reminder_field(raw) == ReminderField()
        assert not parse_reminder_field(raw).provided

    def test_value(self):
        assert parse_reminder_field(" projects/morning-briefing.md ") == ReminderField(
            value="projects/morning-briefing.md")


class TestWorkspaceFile:
    @pytest.mark.parametrize("raw,expected", [
        ("cases/morning-briefing.md", "cases/morning-briefing.md"),
        ("workspace:references/sources.txt", "references/sources.txt"),
        ("scratch/draft.md", "scratch/draft.md"),       # any folder (D17); scratch expires (§10 row 12)
        ("binary_files/lease.pdf", "binary_files/lease.pdf"),         # any kind: what the run does with it is the instruction's
    ])
    def test_any_valid_path(self, raw, expected):
        assert validate_workspace_file(raw) == expected

    @pytest.mark.parametrize("raw", ["projects/morning-briefing.md", "workspace:projects/log.md"])
    def test_a_file_directly_under_projects_is_refused_with_its_cases_path(self, raw):
        """T7a: every entry directly under projects/ is a project's folder, so no reminder's file can live there."""
        name = raw.rsplit("/", 1)[-1]
        with pytest.raises(WorkspaceRefused) as e:
            validate_workspace_file(raw)
        assert e.value.reason == "workspace_file"
        assert str(e.value) == (
            f"workspace_file: projects/{name} is refused: directly under projects/ every entry is the folder of one "
            "of the owner's projects, each with or without a channel, so no reminder's file can live there. A "
            f"reminder's working file is your own work and lives in cases/: pass cases/{name}. Nothing was saved.")

    @pytest.mark.parametrize("raw", ["Morning Briefing", "projects/../x.md", "drive:01ABC", "projects/"])
    def test_an_invalid_path_names_the_field(self, raw):
        with pytest.raises(WorkspaceRefused) as e:
            validate_workspace_file(raw)
        assert str(e.value).startswith("workspace_file: ")
        assert e.value.reason == "workspace_file"


class TestBindingLine:
    def test_attach(self):
        assert binding_system_line(ReminderField(value="projects/morning-briefing.md")) == (
            "Tool note: workspace_file=projects/morning-briefing.md will be attached by code to the reminder you create "
            "or update in this request. Call update_self_reminder with its note_id even if nothing else changes. "
            "Keep the instruction short and let it refer to the file."
        )

    def test_remove(self):
        assert binding_system_line(ReminderField(clear=True)) == (
            "Tool note: the workspace file will be removed by code from the reminder you update in this request. Call "
            "update_self_reminder with its note_id even if nothing else changes."
        )

    def test_texts(self):
        assert BINDING_INSTRUCTION_NOTE == (
            "When a workspace file is attached to the reminder, keep this short and let it refer to the file.")
        assert BINDING_ONE_REMINDER == (
            "workspace_file applies to one reminder per request; create or update exactly one")
        assert BINDING_NOT_APPLIED == "workspace_file was not applied"


def test_exceptions():
    e = WorkspaceRefused("x is wrong", reason="path")
    assert str(e) == "x is wrong" and e.reason == "path"
    assert WorkspaceRefused("y").reason == "refused"
    assert isinstance(WorkspaceConflict("projects/a.md"), Exception)


class TestWorkspaceFileNeverAProjectLog:
    """PROJECT_CHANNELS_RFC §5.8 (D3): a project's log.md is the fold's record, never a reminder's file."""

    @pytest.mark.parametrize("raw", ["projects/x/log.md", "workspace:projects/demo-project/log.md"])
    def test_a_project_log_is_refused(self, raw):
        with pytest.raises(WorkspaceRefused) as e:
            validate_workspace_file(raw)
        assert e.value.reason == "workspace_file"
        slug = raw.split("/")[1]
        assert str(e.value) == (
            f"workspace_file: projects/{slug}/log.md is refused: under projects/, a folder's log.md is a project's log, "
            "which only the fold appends to after a session, and a reminder's run pointed at it could write into the "
            "record of what was decided and done. A project's own reminder keeps its file elsewhere in that project's "
            "folder (not a file the fold rebuilds); any other reminder's file lives in cases/.")

    @pytest.mark.parametrize("raw", ["projects/x/state.md", "projects/x/people.md", "cases/log.md", "scratch/log.md",
                                     "projects/x/notes/log.md"])
    def test_other_files_are_accepted(self, raw):
        assert validate_workspace_file(raw) == raw


# --- the cases/ root (decision workspace_cases_root.md) ----------------------------------------------------------------

@pytest.mark.parametrize("room,empty,copy_hint", [
    (None, "a path is required, such as cases/<name>.md",
     "(a text file: cases/, references/ or scratch/; a binary file: under binary_files/)"),
    ("garden-shed", "a path is required under projects/garden-shed/",
     "(a text file: under projects/garden-shed/; a binary file: under projects/garden-shed/files/)"),
])
def test_a_path_error_names_the_folders_this_run_may_use(room, empty, copy_hint):
    from src.domain.workspace import parse_workspace_path
    with pytest.raises(WorkspaceRefused) as missing:
        parse_workspace_path("", writable=True, by_model=True, room=room)
    with pytest.raises(WorkspaceRefused) as bare:
        parse_workspace_path("shed-plan.pdf", writable=True, by_model=True, room=room)

    assert empty in str(missing.value)
    assert str(bare.value).endswith(copy_hint)
    assert "paths start with cases/, projects/, references/, scratch/ or binary_files/" in str(bare.value)


def test_cases_is_a_text_root_any_run_of_no_project_writes():
    from src.domain.workspace import TEXT_FOLDERS, parse_workspace_path
    assert "cases/" in TEXT_FOLDERS
    assert parse_workspace_path("workspace:cases/coimbra-weekend/plan.md", writable=True, by_model=True) == (
        "cases/coimbra-weekend/plan.md")


# --- the path gate as a table (decision workspace_cases_root.md): path × the run's project × reading or writing ->
# which refusal, or None. N = a run of no project; P = a run of project garden-shed.

R1, R3, RP = "R1", "R3", "RP"


@pytest.mark.parametrize("path,room,writing,expected", [
    # N reads everything.
    ("projects/garden-shed/state.md", None, False, None),
    ("projects/notes.md", None, False, None),
    ("cases/coimbra-weekend.md", None, False, None),
    ("", None, False, None),
    # N writes everything but a project's folder (R1) and a file directly under projects/ (R3).
    ("projects/garden-shed/notes.md", None, True, R1),
    ("projects/garden-shed/files/plan.pdf", None, True, R1),
    ("projects/notes.md", None, True, R3),
    ("cases/coimbra-weekend.md", None, True, None),
    ("references/where.md", None, True, None),
    ("scratch/draft.md", None, True, None),
    ("binary_files/plan.pdf", None, True, None),
    # P reads and writes only its own folder; "" and projects/ stay viewable, scoped by the caller.
    ("projects/garden-shed/notes.md", "garden-shed", False, None),
    ("projects/garden-shed/notes.md", "garden-shed", True, None),
    ("projects/garden-shed/files/plan.pdf", "garden-shed", True, None),
    ("", "garden-shed", False, None),
    ("projects/", "garden-shed", False, None),
    ("projects/kitchen-garden/state.md", "garden-shed", False, RP),
    ("projects/kitchen-garden/state.md", "garden-shed", True, RP),
    ("projects/notes.md", "garden-shed", False, RP),
    ("cases/coimbra-weekend.md", "garden-shed", False, RP),
    ("cases/coimbra-weekend.md", "garden-shed", True, RP),
    ("scratch/draft.md", "garden-shed", True, RP),
    ("binary_files/plan.pdf", "garden-shed", False, RP),
    ("", "garden-shed", True, RP),
])
def test_the_path_gate_table(path, room, writing, expected):
    from src.domain.workspace import FOREIGN_PROJECT, run_folder_refusal
    refused = run_folder_refusal(path, room, writing=writing)
    if expected is None:
        assert refused is None
        return
    assert refused is not None and refused.reason == FOREIGN_PROJECT
    text = str(refused)
    shape = {R1: "nothing was written. projects/ holds only the folders", R3: "would sit directly under projects/",
             RP: f"is outside projects/{room}/, and this run belongs to project {room}."}
    assert text.startswith(path) and shape[expected] in text
    assert sum(marker in text for marker in shape.values() if marker) == 1
