"""The `cases/` move map (design `workspace_cases_root` M2, amendments F9 and F12): every path class, folder tokens,
the F9 home, and the reference rewrite of free text. Invented universe: the projects garden-shed and kitchen-garden;
the bot's own case coimbra-weekend."""
import pytest

from src.domain.workspace import workspace_kind
from src.domain.workspace_move_map import (
    destination_problem,
    map_old_folder,
    map_old_path,
    referenced_paths,
    reminder_home,
    revert_path_value,
    revert_references,
    rewrite_path_value,
    rewrite_references,
)

PROJECTS = frozenset({"garden-shed", "kitchen-garden"})


@pytest.mark.parametrize("path, expected", [
    ("projects/cases/coimbra-weekend.md", "cases/coimbra-weekend.md"),
    ("projects/cases/coimbra-weekend/plan.md", "cases/coimbra-weekend/plan.md"),
    ("projects/coimbra-weekend/plan.md", "cases/coimbra-weekend/plan.md"),
    ("projects/coimbra-weekend/sub/notes.md", "cases/coimbra-weekend/sub/notes.md"),
    ("projects/coimbra-weekend.md", "cases/coimbra-weekend.md"),
    ("projects/coimbra-weekend/files/tickets.pdf", "binary_files/coimbra-weekend/tickets.pdf"),
    ("projects/coimbra-weekend/map.png", "binary_files/coimbra-weekend/map.png"),
    ("projects/cases/coimbra-weekend/files/tickets.pdf", "binary_files/coimbra-weekend/tickets.pdf"),
    ("projects/cases/files/tickets.pdf", "binary_files/tickets.pdf"),
    ("projects/tickets.pdf", "binary_files/tickets.pdf"),
    ("projects/garden-shed/state.md", None),
    ("projects/garden-shed/files/felt-invoice.pdf", None),
    ("projects/kitchen-garden/beds.md", None),
    ("references/where-things-live.md", None),
    ("cases/coimbra-weekend.md", None),
])
def test_map_old_path_covers_every_class(path, expected):
    assert map_old_path(path, PROJECTS, workspace_kind(path)) == expected


def test_binary_class_comes_from_workspace_kind_not_from_the_folder():
    # F12: a text file under a non-project files/ folder is text, so it goes to cases/ with its folder kept.
    assert map_old_path("projects/coimbra-weekend/files/notes.md", PROJECTS, "text") \
        == "cases/coimbra-weekend/files/notes.md"
    assert map_old_path("projects/coimbra-weekend/files/notes.md", PROJECTS, "binary") \
        == "binary_files/coimbra-weekend/notes.md"


def test_an_override_wins_over_the_map():
    overrides = {"projects/shed-check.md": "projects/garden-shed/shed-check.md"}
    assert map_old_path("projects/shed-check.md", PROJECTS, "text", overrides) == "projects/garden-shed/shed-check.md"
    assert map_old_path("projects/other.md", PROJECTS, "text", overrides) == "cases/other.md"


@pytest.mark.parametrize("folder, expected", [
    ("projects/coimbra-weekend/", "cases/coimbra-weekend/"),
    ("projects/cases/", "cases/"),
    ("projects/coimbra-weekend/files/", "binary_files/coimbra-weekend/"),
    ("projects/garden-shed/", None),
    ("projects/", None),
])
def test_map_old_folder(folder, expected):
    assert map_old_folder(folder, PROJECTS) == expected


def test_f9_home_is_the_project_folder_and_never_a_fold_or_owner_file():
    assert reminder_home("projects/shed-check.md", "garden-shed") == "projects/garden-shed/shed-check.md"
    assert reminder_home("projects/felt.pdf", "garden-shed") == "projects/garden-shed/files/felt.pdf"
    for kept in ("state.md", "log.md", "rules.md"):
        assert reminder_home(f"projects/{kept}", "garden-shed") is None


def test_destination_problem_applies_the_path_caps():
    assert destination_problem("cases/coimbra-weekend.md") is None
    assert destination_problem("binary_files/" + "a" * 190 + ".pdf") is not None
    assert destination_problem("cases/" + "/".join("abcdefgh") + "/x.md") is not None


def test_rewrite_maps_workspace_tokens_and_keeps_the_prefix():
    moved = {"projects/coimbra-weekend.md": "cases/coimbra-weekend.md",
             "projects/coimbra-weekend/files/tickets.pdf": "binary_files/coimbra-weekend/tickets.pdf"}
    text = ("Read workspace:projects/coimbra-weekend.md first. Shed state: workspace:projects/garden-shed/state.md. "
            "Tickets at workspace:projects/coimbra-weekend/files/tickets.pdf.")
    result = rewrite_references(text, PROJECTS, moved)
    assert result.text == ("Read workspace:cases/coimbra-weekend.md first. Shed state: "
                           "workspace:projects/garden-shed/state.md. "
                           "Tickets at workspace:binary_files/coimbra-weekend/tickets.pdf.")
    assert result.changes == (
        ("workspace:projects/coimbra-weekend.md", "workspace:cases/coimbra-weekend.md"),
        ("workspace:projects/coimbra-weekend/files/tickets.pdf", "workspace:binary_files/coimbra-weekend/tickets.pdf"),
    )
    assert result.unknown == ()


def test_rewrite_classifies_bare_tokens():
    moved = {
        "projects/coimbra-weekend.md": "cases/coimbra-weekend.md",
        "projects/trip-ideas/porto.md": "cases/trip-ideas/porto.md",
        "projects/shed-check.md": "projects/garden-shed/shed-check.md",       # F9
    }
    text = ("See projects/coimbra-weekend.md, the folder projects/trip-ideas/ and projects/trip-ideas, "
            "a new projects/trip-ideas/braga.md, projects/shed-check.md, projects/garden-shed/log.md, "
            "projects/kitchen-garden and projects/old-plan.md and projects/lost-folder/.")
    result = rewrite_references(text, PROJECTS, moved)
    assert result.text == (
        "See cases/coimbra-weekend.md, the folder cases/trip-ideas/ and cases/trip-ideas, "
        "a new projects/trip-ideas/braga.md, projects/garden-shed/shed-check.md, projects/garden-shed/log.md, "
        "projects/kitchen-garden and projects/old-plan.md and projects/lost-folder/.")
    assert result.unknown == ("projects/trip-ideas/braga.md", "projects/old-plan.md", "projects/lost-folder/")


def test_rewrite_leaves_longer_paths_and_other_refs_alone():
    moved = {"projects/coimbra-weekend.md": "cases/coimbra-weekend.md"}
    text = "playbook/projects/coimbra-weekend.md drive:projects/coimbra-weekend.md view projects/ now"
    result = rewrite_references(text, PROJECTS, moved)
    assert result.text == text
    assert not result.changed


def test_rewrite_path_value_for_stored_fields():
    moved = {"projects/coimbra-weekend.md": "cases/coimbra-weekend.md"}
    assert rewrite_path_value("projects/coimbra-weekend.md", PROJECTS, moved) == "cases/coimbra-weekend.md"
    assert rewrite_path_value("workspace:projects/coimbra-weekend.md", PROJECTS, moved) \
        == "workspace:cases/coimbra-weekend.md"
    assert rewrite_path_value("projects/garden-shed/notes.md", PROJECTS, moved) is None
    assert rewrite_path_value("drive:abc:123", PROJECTS, moved) is None


def test_referenced_paths_reads_both_forms():
    text = "workspace:projects/shed-check.md and projects/garden-shed/notes.md. And projects/ alone."
    assert referenced_paths(text) == {"projects/shed-check.md", "projects/garden-shed/notes.md"}


def test_a_file_link_follows_only_a_move_that_landed():
    moved = {"projects/coimbra-weekend.md": "cases/coimbra-weekend.md"}
    text = ("workspace:projects/coimbra-weekend.md workspace:projects/porto-notes.md "
            "workspace:projects/trip-ideas/files/map.png workspace:projects/trip-ideas/")
    result = rewrite_references(text, PROJECTS, moved)
    assert result.text == ("workspace:cases/coimbra-weekend.md workspace:projects/porto-notes.md "
                           "workspace:projects/trip-ideas/files/map.png workspace:cases/trip-ideas/")
    assert rewrite_path_value("projects/porto-notes.md", PROJECTS, moved) is None
    bare = rewrite_references("projects/trip-ideas/braga.md", PROJECTS, {"projects/trip-ideas/porto.md": "cases/x"})
    assert (bare.text, bare.unknown) == ("projects/trip-ideas/braga.md", ("projects/trip-ideas/braga.md",))


@pytest.mark.parametrize("text", [
    "https://example.com/view?f=projects/coimbra-weekend.md",
    "https://example.com/page#projects/coimbra-weekend.md",
    "https://example.com/view?a=1&projects/coimbra-weekend.md",
])
def test_a_path_inside_a_url_is_left_alone(text):
    moved = {"projects/coimbra-weekend.md": "cases/coimbra-weekend.md"}
    assert rewrite_references(text, PROJECTS, moved).text == text
    assert referenced_paths(text) == set()


def test_revert_puts_back_exact_destination_tokens_only():
    inverse = {"cases/coimbra-weekend.md": "projects/coimbra-weekend.md",
               "projects/garden-shed/shed-check.md": "projects/shed-check.md"}
    text = ("workspace:cases/coimbra-weekend.md, cases/coimbra-weekend.md. workspace:cases/lisbon-trip.md "
            "projects/garden-shed/shed-check.md")
    result = revert_references(text, inverse)
    assert result.text == ("workspace:projects/coimbra-weekend.md, projects/coimbra-weekend.md. "
                           "workspace:cases/lisbon-trip.md projects/shed-check.md")
    assert revert_path_value("workspace:cases/coimbra-weekend.md", inverse) == "workspace:projects/coimbra-weekend.md"
    assert revert_path_value("cases/lisbon-trip.md", inverse) is None


def test_revert_maps_folder_links_through_the_folders_that_went_back():
    inverse = {"cases/trip-ideas/porto.md": "projects/trip-ideas/porto.md",
               "binary_files/trip-ideas/map.png": "projects/trip-ideas/files/map.png",
               "cases/coimbra-weekend.md": "projects/coimbra-weekend.md"}
    text = ("workspace:cases/trip-ideas/ and cases/trip-ideas, workspace:binary_files/trip-ideas/ "
            "workspace:cases/lisbon-trip/ workspace:cases/")
    assert revert_references(text, inverse).text == (
        "workspace:projects/trip-ideas/ and projects/trip-ideas, workspace:projects/trip-ideas/files/ "
        "workspace:cases/lisbon-trip/ workspace:cases/")
