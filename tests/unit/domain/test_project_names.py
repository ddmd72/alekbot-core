"""A project's title and aliases (`src/domain/project_names.py`): one namespace per owner over slugs, titles and aliases
(closed projects included), a match by the owner's words that never guesses, and how a project is shown."""
from datetime import datetime, timezone

import pytest

from src.domain.project import Project, ProjectArchive, ProjectExecutionSetting
from src.domain.project_names import (
    ALIAS_MAX_CHARS,
    DESCRIPTION_MAX_CHARS,
    MAX_ALIASES,
    TITLE_MAX_CHARS,
    aliases_problem,
    clean_description,
    description_problem,
    display_name,
    match_projects,
    model_name,
    name_clash,
    names_of,
    normalize,
    title_problem,
)
from src.domain.user import PerformanceTier

T0 = datetime(2026, 12, 3, tzinfo=timezone.utc)
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED)


def _project(slug, title=None, aliases=(), closed=False):
    return Project(user_id="usr-1", slug=slug, template="goal", created_at=T0, execution=SETTING,
                   provenance_key="amber-falcon-river", title=title, aliases=list(aliases),
                   archived=ProjectArchive(outcome="reached", archived_at=T0) if closed else None)


SHED = _project("garden-shed", "Garden shed", ["shed"])
COIMBRA = _project("coimbra-weekend", "Weekend in Coimbra", ["Coimbra"], closed=True)
LEGACY = _project("herb-bed")                       # made before titles: no title, no alias
OWNER = [SHED, COIMBRA, LEGACY]


@pytest.mark.parametrize("text, normal", [
    ("Garden shed", "garden shed"), ("garden-shed", "garden shed"), ("  Garden__Shed  ", "garden shed"),
    ("ＧＡＲＤＥＮ shed", "garden shed"), ("КОЇМБРА", "коїмбра"),
])
def test_names_compare_after_normalizing(text, normal):
    assert normalize(text) == normal


def test_a_project_answers_to_its_slug_title_and_aliases_and_a_legacy_one_to_its_slug():
    assert names_of(SHED) == {"garden shed", "shed"}
    assert names_of(LEGACY) == {"herb bed"}


@pytest.mark.parametrize("title, problem", [
    ("Garden shed", None), ("Коїмбра", None), ("", "title is empty"), ("   ", "title is empty"),
    ("x" * (TITLE_MAX_CHARS + 1), f"title is {TITLE_MAX_CHARS + 1} characters, over the cap of {TITLE_MAX_CHARS}"),
    ("Shed\nplan", "title holds a line break, a backtick, '<' or '>'"),
    ("<!channel> shed", "title holds a line break, a backtick, '<' or '>'"),
    ("`shed`", "title holds a line break, a backtick, '<' or '>'"),
])
def test_a_title_is_one_short_line_that_cannot_format_or_ping(title, problem):
    assert title_problem(title) == problem


@pytest.mark.parametrize("aliases, problem", [
    ([], None), (["shed", "the hut"], None),
    (["a"] * (MAX_ALIASES + 1), f"{MAX_ALIASES + 1} aliases, over the cap of {MAX_ALIASES}"),
    (["shed", ""], "aliases[1] is empty"),
    (["x" * (ALIAS_MAX_CHARS + 1)], f"aliases[0] is {ALIAS_MAX_CHARS + 1} characters, over the cap of {ALIAS_MAX_CHARS}"),
    (["Shed", "shed"], "two aliases are the same name"),
])
def test_aliases_are_few_short_distinct_names(aliases, problem):
    assert aliases_problem(aliases) == problem


@pytest.mark.parametrize("slug, title, aliases, clash", [
    ("garden-shed", "Garden shed", ["shed", "Hut"], None),                      # its own names are no clash
    ("new-shed", "Shed", [], "'Shed' is already a name of project garden-shed"),
    ("new-shed", "New shed", ["herb bed"], "'herb bed' is already a name of project herb-bed"),
    ("trip", "Coimbra", [], "'Coimbra' is already a name of project coimbra-weekend (closed; its names stay taken)"),
    ("trip", "Lisbon trip", ["lisbon"], None),
    ("trip", "Lisbon trip", ["Lisbon  trip"], "an alias is the same name as the title"),
    ("shed", "Tool hut", [], "'shed' is already a name of project garden-shed"),   # a new id is a name too
])
def test_a_name_clashes_with_any_name_of_another_project(slug, title, aliases, clash):
    assert name_clash(OWNER, slug, title, aliases) == clash


@pytest.mark.parametrize("words, exact", [
    ("garden-shed", "garden-shed"), ("Garden Shed", "garden-shed"), ("shed", "garden-shed"),
    ("coimbra", "coimbra-weekend"), ("herb bed", "herb-bed"),
])
def test_an_exact_name_finds_the_one_project(words, exact):
    match = match_projects(OWNER, words)
    assert match.project is not None and match.project.slug == exact and match.candidates == ()


@pytest.mark.parametrize("words, candidates", [
    ("weekend", ["coimbra-weekend"]), ("garden", ["garden-shed"]), ("the garden shed project", ["garden-shed"]),
    ("boat", []), ("", []),
])
def test_anything_else_is_candidates_to_ask_from_never_a_guess(words, candidates):
    match = match_projects(OWNER, words)
    assert match.project is None and [p.slug for p in match.candidates] == candidates


@pytest.mark.parametrize("words, exact", [
    ("Garden shed (garden-shed)", "garden-shed"), ("garden SHED  (garden shed)", "garden-shed"),
    ("Garden shed (herb-bed)", None),                # a title with another project's id names neither
    ("Garden shed (garden-shed); also called shed", None),     # the whole line is no name
])
def test_the_title_and_id_head_of_a_list_line_copied_whole_finds_its_project(words, exact):
    match = match_projects(OWNER, words)
    assert (match.project.slug if match.project else None) == exact


def test_two_projects_with_one_name_are_both_candidates():
    twin = _project("shed-two", "Garden shed")       # cannot be stored, but a match must not pick one
    match = match_projects([SHED, twin], "garden shed")
    assert match.project is None and {p.slug for p in match.candidates} == {"garden-shed", "shed-two"}


def test_a_project_is_shown_title_first_and_by_its_slug_alone_until_it_has_one():
    assert display_name("garden-shed", "Garden shed") == "Garden shed (`garden-shed`)"
    assert display_name("herb-bed", None) == "`herb-bed`"
    assert model_name(SHED) == "Garden shed (garden-shed); also called shed"
    assert model_name(LEGACY) == "herb-bed"


# --- the description: one sentence beside the names -------------------------------------------------------------------

SHED_LINE = "A dry garden shed, standing and locking by June"


@pytest.mark.parametrize("description, refusal", [
    (SHED_LINE, None),
    (f"  {SHED_LINE}  ", None),                                        # checked as stored: stripped
    ("x" * DESCRIPTION_MAX_CHARS, None),
    ("x" * (DESCRIPTION_MAX_CHARS + 1), f"description is {DESCRIPTION_MAX_CHARS + 1} characters, over the cap"),
    ("", "description is empty"),
    ("   ", "description is empty"),
    ("A dry garden shed.\nThe roof before the rain.", "description holds a line break"),
    ("A dry shed\r\n", None),                                          # a trailing break is stripped away
    ("Shed <!channel>", "description holds a line break, a backtick, '<' or '>'"),
])
def test_a_description_is_one_line_that_says_something_within_its_cap(description, refusal):
    problem = description_problem(description)
    assert (problem is None) if refusal is None else (problem is not None and refusal in problem)


def test_a_description_is_stored_stripped_and_a_project_made_before_it_has_none():
    assert clean_description(f"  {SHED_LINE}\n") == SHED_LINE
    assert LEGACY.description is None


def test_a_description_is_no_name():
    described = SHED.model_copy(update={"description": SHED_LINE})
    assert names_of(described) == names_of(SHED)
    assert match_projects([described], SHED_LINE).project is None
