"""Human docs (`<!-- human-doc` pages of docs/): header, lint, links, the "system grew" check, decision-record links.

The pages tell the ideology of the system in plain words; these checks keep them honest
(docs/04_solution_strategy/decisions/living_docs_contract.md and the docs revision plan). The tree checks run over
docs/; the checkers' own tests use invented example text.
"""
from pathlib import Path

import pytest

from scripts.ci.human_docs import broken_links, lint_human_page, major_units, unnamed_units
from scripts.ci.living_docs import (
    effective_about,
    effective_covers,
    has_required_header,
    human_docs,
    living_docs,
    parse_header,
    parse_human_header,
    required_living_docs,
    tracked_files,
)
from scripts.ci.living_docs_pr_check import (
    DECISIONS_DIR,
    decision_record_problems,
    human_docs_line_problems,
    parse_human_docs_line,
)

ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = ROOT / "docs"

HEADER = "<!-- human-doc\nabout:\n  src/example/\n-->\n"
HEADER_LINES = HEADER.count("\n")


# ------------------------------------------------------------------ the checks on the tree


@pytest.mark.parametrize("page", human_docs(ROOT), ids=lambda p: p.relative_to(DOCS_DIR).as_posix())
def test_human_page_is_plain_language(page):
    problems = lint_human_page(page.relative_to(ROOT).as_posix(), page.read_text(encoding="utf-8"))
    assert not problems, "a human page keeps code details for `## Where to start reading`:\n" + "\n".join(problems)


@pytest.mark.parametrize("page", human_docs(ROOT), ids=lambda p: p.relative_to(DOCS_DIR).as_posix())
def test_human_page_links_resolve(page):
    problems = broken_links(page, page.read_text(encoding="utf-8"))
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("page", human_docs(ROOT), ids=lambda p: p.relative_to(DOCS_DIR).as_posix())
def test_human_page_has_about_lines(page):
    parsed = parse_human_header(page.read_text(encoding="utf-8"))
    assert parsed is not None and parsed[0], "header has no `about:` lines (an index page writes `about: none`)"


@pytest.mark.xfail(strict=False, reason="human pages not written yet; remove at the end of the docs revision")
def test_every_major_unit_of_the_system_is_named_by_a_doc():
    files = tracked_files(ROOT)
    lines: list[str] = []
    for page in human_docs(ROOT):
        parsed = parse_human_header(page.read_text(encoding="utf-8"))
        if parsed is not None:
            lines += effective_about(parsed[0])
    for page in living_docs(ROOT):
        parsed_living = parse_header(page.read_text(encoding="utf-8"))
        if parsed_living is not None:
            lines += effective_covers(parsed_living[0])
    missing = unnamed_units(files, lines)
    assert not missing, (
        "units of the system that no doc names; add each to the `about:` of the human page that describes it:\n"
        + "\n".join(missing)
    )


def test_decision_records_with_a_human_docs_line_name_existing_human_pages():
    pages = {p.relative_to(ROOT).as_posix() for p in human_docs(ROOT)}
    problems: list[str] = []
    for record in sorted((ROOT / DECISIONS_DIR).glob("*.md")):
        text = record.read_text(encoding="utf-8")
        if text.startswith("Human docs:") or "\nHuman docs:" in text:
            problems += human_docs_line_problems(record.relative_to(ROOT).as_posix(), text, pages)
    assert not problems, "\n".join(problems)


# ------------------------------------------------------------------ the checkers' own tests


def test_parse_human_header_reads_about_lines_and_none():
    parsed = parse_human_header("<!-- human-doc\nabout:\n  src/a/\n  src/b/*.py\n-->\nbody\n")
    assert parsed is not None
    assert parsed[0] == ["src/a/", "src/b/*.py"] and parsed[1].strip() == "body"
    index = parse_human_header("<!-- human-doc\nabout: none\n-->\n")
    assert index is not None and index[0] == ["none"] and effective_about(index[0]) == []
    assert parse_human_header("<!-- living-doc\ncovers: none\n-->\n") is None
    assert parse_human_header("# plain\n") is None


def test_human_docs_lists_only_human_pages_and_living_docs_only_living(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "human.md").write_text(HEADER + "text\n")
    (tmp_path / "docs" / "eng.md").write_text("<!-- living-doc\ncovers: none\n-->\n")
    (tmp_path / "docs" / "old.md").write_text("# old\n")
    assert [p.name for p in human_docs(tmp_path)] == ["human.md"]
    assert [p.name for p in living_docs(tmp_path)] == ["eng.md"]


def test_required_docs_accept_either_header_and_the_new_locations_are_required(tmp_path):
    assert has_required_header(HEADER) and has_required_header("<!-- living-doc\ncovers: none\n-->\n")
    assert not has_required_header("# plain\n") and not has_required_header(" <!-- human-doc")
    for rel in (
        "docs/01_introduction/README.md", "docs/02_constraints/README.md", "docs/03_context/README.md",
        "docs/13_glossary/README.md", "docs/08_concepts/any_concept.md", "docs/10_rfcs/SOME_RFC.md",
    ):
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("# x\n")
    required = [p.relative_to(tmp_path).as_posix() for p in required_living_docs(tmp_path)]
    assert required == [
        "docs/01_introduction/README.md", "docs/02_constraints/README.md", "docs/03_context/README.md",
        "docs/08_concepts/any_concept.md", "docs/13_glossary/README.md",
    ]


CLEAN = HEADER + (
    "# Example service\n\n## What it is for\n\nThe example service greets visitors. It talks to the Example store "
    "through [its map](../x/README.md) and runs on Cloud Run.\n\n## Where to start reading\n\n- `src/example/`\n"
)


def test_a_clean_page_passes_and_the_start_reading_section_is_exempt():
    assert lint_human_page("p.md", CLEAN) == []
    text = CLEAN + "\n```\nsrc/example/run.py costs $5 on gpt-5\n```\n"
    assert lint_human_page("p.md", text) == []


def test_the_section_ends_at_the_next_second_level_heading():
    text = CLEAN + "\n## Later\n\nSee `src/example/` again.\n"
    assert lint_human_page("p.md", text) == [f"p.md:{len(text.splitlines())}: inline code span"] or (
        f"p.md:{len(text.splitlines())}: inline code span" in lint_human_page("p.md", text)
    )


@pytest.mark.parametrize("line,reason", [
    ("Use `fetch` here.", "inline code span"),
    ("The code lives in src/example/run.py today.", "repository path or code file name"),
    ("Tests sit under tests/unit/ somewhere.", "repository path or code file name"),
    ("It reads the settings.json file.", "repository path or code file name"),
    ("A prompt in greeting.groovy is stored.", "repository path or code file name"),
    ("It runs on GPT-5 mostly.", "model id"),
    ("It prefers claude-sonnet for talk.", "model id"),
    ("Gemini-3 does the reading.", "model id"),
    ("Grok-4 draws pictures.", "model id"),
    ("Opus 5 is the big one.", "model id"),
    ("Sonnet 4 is smaller; haiku 3 too.", "model id"),
    ("A call costs $5 here.", "price"),
    ("A call costs 5 USD here.", "price"),
    ("It is EUR 12 a month.", "price"),
    ("About 3€ a day.", "price"),
])
def test_each_forbidden_kind_is_flagged_with_its_line(line, reason):
    text = HEADER + "# T\n\nFirst plain line.\n\n" + line + "\n"
    assert f"p.md:{HEADER_LINES + 5}: {reason}" in lint_human_page("p.md", text)


def test_a_fenced_block_is_flagged_once_at_its_opening_line():
    text = HEADER + "# T\n\n```\nx = 1\n```\n\nPlain again.\n"
    assert lint_human_page("p.md", text) == [f"p.md:{HEADER_LINES + 3}: fenced code block"]


def test_a_tilde_fence_is_flagged_like_a_backtick_fence():
    text = HEADER + "# T\n\n~~~\nx = 1\n~~~\n\nPlain again.\n"
    assert lint_human_page("p.md", text) == [f"p.md:{HEADER_LINES + 3}: fenced code block"]


def test_a_first_level_heading_also_ends_the_start_reading_section():
    text = CLEAN + "\n# Appendix\n\nSee `src/example/` again.\n"
    last = len(text.splitlines())
    assert lint_human_page("p.md", text) == [
        f"p.md:{last}: inline code span", f"p.md:{last}: repository path or code file name"
    ]


def test_a_heading_inside_a_fence_neither_opens_nor_ends_the_start_reading_section():
    opens = HEADER + "# T\n\n```\n## Where to start reading\n```\n\nUse `fetch` here.\n"
    assert f"p.md:{len(opens.splitlines())}: inline code span" in lint_human_page("p.md", opens)
    stays = CLEAN + "\n```\n## Later\n```\n\nStill `src/example/` here.\n"
    assert lint_human_page("p.md", stays) == []


@pytest.mark.parametrize("line", [
    "It sits in ../src/example/ next door.",
    "It sits in ./scripts/example today.",
    "All *.py files are code.",
    "Prompts are *.groovy files.",
])
def test_relative_paths_and_file_globs_in_prose_are_flagged(line):
    text = HEADER + "# T\n\n" + line + "\n"
    assert lint_human_page("p.md", text) == [f"p.md:{HEADER_LINES + 3}: repository path or code file name"]


def test_link_targets_urls_and_the_header_are_allowed_anywhere():
    text = HEADER + "# T\n\nSee [the record](../04/decisions/example_decision.md) and [site](https://example.org/docs/a.py).\n"
    assert lint_human_page("p.md", text) == []
    plain = "<!-- human-doc\nabout:\n  src/example/*.py\n-->\n# T\n"
    assert lint_human_page("p.md", plain) == []


def test_product_names_and_plain_words_are_not_flagged():
    text = HEADER + "# T\n\nSlack, Telegram, Firestore and OpenAI are products. A sonnet is a poem; an opus is a work.\n"
    assert lint_human_page("p.md", text) == []


def test_relative_link_targets_must_exist_and_anchors_are_ignored(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "other.md").write_text("# other\n")
    (tmp_path / "docs" / "sub").mkdir()
    page = tmp_path / "docs" / "page.md"
    text = HEADER + (
        "[ok](other.md#part) [dir](sub/) [web](https://example.org/a) [anchor](#here) [mail](mailto:a@example.org)\n"
        "[bad](gone.md#part) [bad dir](missing/)\n"
    )
    page.write_text(text)
    assert broken_links(page, text) == [
        "page.md: link 'gone.md#part' - the target does not exist",
        "page.md: link 'missing/' - the target does not exist",
    ]


def test_reference_link_definitions_must_resolve_too(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "other.md").write_text("# other\n")
    page = tmp_path / "docs" / "page.md"
    text = HEADER + "See [one][a] and [two][b].\n\n## Where to start reading\n\n[a]: other.md\n[b]: <gone.md#x>\n"
    assert broken_links(page, text) == ["page.md: link 'gone.md#x' - the target does not exist"]


def test_links_inside_a_tilde_fence_are_not_checked(tmp_path):
    page = tmp_path / "page.md"
    text = HEADER + "~~~\n[x](gone.md)\n~~~\n"
    assert broken_links(page, text) == []


FILES = [
    "main.py", "indexer_main.py", "relay_main.py", "src/agents/base_agent.py", "src/agents/help_agent.py",
    "src/agents/core/smart_agent.py", "src/adapters/slack/__init__.py", "src/adapters/slack/client.py",
    "src/adapters/plain_adapter.py", "src/adapters/__pycache__/__init__.py", "src/services/prompt/__init__.py",
    "src/services/example_service.py", "src/web/landing_app.py", "src/web/cors.py", "archive/old_main.py",
]


def test_major_units_are_computed_from_the_tree():
    assert major_units(FILES) == [
        "indexer_main.py", "main.py", "relay_main.py", "src/adapters/slack/", "src/agents/base_agent.py",
        "src/agents/core/smart_agent.py", "src/agents/help_agent.py", "src/services/prompt/",
        "src/web/landing_app.py",
    ]


def test_an_unnamed_unit_is_reported_and_a_named_one_is_not():
    lines = ["src/adapters/slack/", "src/agents/*_agent.py", "src/agents/core/", "relay_main.py", "src/web/*_app.py"]
    assert unnamed_units(FILES, lines) == ["indexer_main.py", "main.py", "src/services/prompt/"]
    assert unnamed_units(FILES, ["main.py", "*_main.py", "src/adapters/", "src/services/prompt/*", "src/agents/", "src/web/"]) == []


RECORD_NONE = "# Decision\n\nHuman docs: none — internal naming only\n"
PAGE = "docs/05_building_blocks/example/README.md"
REC = DECISIONS_DIR + "example_decision.md"


def test_parse_human_docs_line_forms():
    assert parse_human_docs_line(RECORD_NONE) == ("none", ["internal naming only"])
    assert parse_human_docs_line(f"Human docs: {PAGE}, docs/01_introduction/README.md\n") == (
        "paths", [PAGE, "docs/01_introduction/README.md"]
    )
    assert parse_human_docs_line("# Decision\n\nNo line here.\n") is None
    assert parse_human_docs_line("Human docs: none\n") is None
    assert parse_human_docs_line("Human docs:\n") is None


def test_a_record_with_none_and_a_reason_passes():
    assert decision_record_problems([REC], [REC], {REC: RECORD_NONE}, set()) == []


def test_a_record_without_the_line_fails():
    problems = decision_record_problems([REC], [REC], {REC: "# Decision\n"}, set())
    assert len(problems) == 1 and problems[0].startswith(REC) and "Human docs:" in problems[0]


def test_a_record_naming_a_page_the_pr_changes_passes_and_one_it_does_not_change_fails():
    text = f"# D\n\nHuman docs: {PAGE}\n"
    assert decision_record_problems([REC], [REC, PAGE], {REC: text}, {PAGE}) == []
    problems = decision_record_problems([REC], [REC], {REC: text}, {PAGE})
    assert problems == [f"{REC}: Human docs names {PAGE}, which this PR does not change"]


def test_a_record_naming_a_non_human_page_fails():
    text = f"# D\n\nHuman docs: {PAGE}\n"
    problems = decision_record_problems([REC], [REC, PAGE], {REC: text}, set())
    assert problems == [f"{REC}: Human docs names {PAGE}, which is not an existing human-doc page"]


def test_only_added_decision_records_are_checked():
    other = "docs/10_rfcs/X.md"
    assert decision_record_problems([other], [other], {other: "# no line\n"}, set()) == []
    assert decision_record_problems([], [REC], {REC: "# old record without the line\n"}, set()) == []
