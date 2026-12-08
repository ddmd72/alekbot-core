"""The playbook vocabulary of the project pilot (`domain/playbook.py`): tree reads, index parsing, path normalisation,
pointer rendering, selector inputs. Wording of the text constants is never pinned here: they are referred to by name."""
from datetime import datetime, timezone

import pytest

from src.domain.llm import LLMResponse, ToolCall, build_tool_turn
from src.domain.playbook import (
    GUIDANCE_FIELD_SENTENCE, POINTER_NOTE, POINTER_PUSH, SELECTOR_POINTER_LINE, Playbook, PlaybookFile, PlaybookTrace,
    index_children, is_playbook_path, playbook_path, relative_path, render_pointer_block, render_pointer_lines,
    render_selector_group, selector_choices, with_guidance_sentence,
)
from src.domain.skill import sha256_text

NOW = datetime(2026, 11, 2, tzinfo=timezone.utc)


def _file(path: str, text: str = "body") -> PlaybookFile:
    return PlaybookFile(path=path, text=text, sha256=sha256_text(text))


def _tree(*paths: str) -> Playbook:
    return Playbook(files={p: _file(p, f"text of {p}") for p in paths}, updated=NOW)


TREE = _tree("playbook/index.md", "playbook/common/index.md", "playbook/common/asked.md", "playbook/common/zeta.md",
             "playbook/common/events/index.md", "playbook/common/events/done.md", "playbook/goal/index.md",
             "playbook/goal/step.md")


class TestPlaybookFile:
    def test_version_is_the_leading_characters_of_the_sha(self):
        f = PlaybookFile(path="playbook/goal/step.md", text="t", sha256="abcdef0123456789abcdef")
        assert f.version == "abcdef012345"

    @pytest.mark.parametrize("path, tag, is_index", [
        ("playbook/goal/step-reported.md", "step-reported", False),
        ("playbook/goal/index.md", "index", True),
        ("playbook/index.md", "index", True),
        ("playbook/common/events/worker.result.md", "worker.result", False),
    ])
    def test_tag_and_index(self, path, tag, is_index):
        f = _file(path)
        assert (f.tag, f.is_index) == (tag, is_index)


class TestPlaybookTree:
    def test_get(self):
        assert TREE.get("playbook/goal/step.md").text == "text of playbook/goal/step.md"
        assert TREE.get("playbook/goal/none.md") is None

    @pytest.mark.parametrize("path, expected", [
        ("playbook/", True), ("playbook/common/", True), ("playbook/common/events/", True),
        ("playbook/common", False),            # a folder is written with its trailing slash
        ("playbook/area/", False), ("playbook/goal/step.md", False), ("playbook/goal/step.md/", False),
    ])
    def test_is_folder(self, path, expected):
        assert TREE.is_folder(path) is expected

    def test_files_under_is_sorted_and_takes_a_folder_or_one_file(self):
        assert [f.path for f in TREE.files_under("playbook/common/")] == [
            "playbook/common/asked.md", "playbook/common/events/done.md", "playbook/common/events/index.md",
            "playbook/common/index.md", "playbook/common/zeta.md"]
        assert [f.path for f in TREE.files_under("playbook/goal/step.md")] == ["playbook/goal/step.md"]
        assert TREE.files_under("playbook/area/") == []

    def test_entries_in_leaves_out_the_index_and_subfolders(self):
        assert [f.path for f in TREE.entries_in("playbook/common/")] == [
            "playbook/common/asked.md", "playbook/common/zeta.md"]
        assert [f.path for f in TREE.entries_in("playbook/common/events/")] == ["playbook/common/events/done.md"]

    def test_index_of(self):
        assert TREE.index_of("playbook/goal/").path == "playbook/goal/index.md"
        assert TREE.index_of("playbook/area/") is None


class TestPaths:
    @pytest.mark.parametrize("raw, expected", [
        ("playbook", True), ("playbook/", True), ("playbook/goal/step.md", True), ("workspace:playbook/goal/", True),
        ("  workspace:playbook  ", True),
        ("projects/shed.md", False), ("playbooks/x.md", False), ("", False), (None, False), (7, False),
    ])
    def test_is_playbook_path(self, raw, expected):
        assert is_playbook_path(raw) is expected

    @pytest.mark.parametrize("raw, expected", [
        ("playbook", "playbook/"),                           # the root reads as a folder
        ("playbook/", "playbook/"),
        ("workspace:playbook/goal", "playbook/goal/"),       # a segment without an extension reads as a folder
        ("playbook/goal/step.md", "playbook/goal/step.md"),
        ("workspace:playbook/goal/step.md", "playbook/goal/step.md"),
        ("playbook/goal/", "playbook/goal/"),
        (None, "/"),
    ])
    def test_playbook_path(self, raw, expected):
        assert playbook_path(raw) == expected

    def test_relative_path(self):
        assert relative_path("playbook/goal/step.md") == "goal/step.md"
        assert relative_path("goal/step.md") == "goal/step.md"


class TestIndexChildren:
    def test_lists_children_in_order_and_ignores_prose(self):
        text = "\n".join([
            "# Goal", "Some prose, with `code` and — dashes.", "- `step.md` — what it is and when",
            "  - `nested/` — a folder, with leading blanks", "- `no-description.md` —", "- not a child line",
            "- `zeta.md` — last"])
        assert index_children(text) == ["step.md", "nested/", "zeta.md"]

    def test_empty(self):
        assert index_children("") == []


class TestPointers:
    def test_lines_use_the_tag_and_the_path(self):
        f = _file("playbook/goal/step.md")
        assert render_pointer_lines([f]) == [
            "Before answering, read and additionally apply the behaviour hint <step>. "
            "If the hint is not yet in the context, read it from playbook/goal/step.md."]

    def test_block_is_lines_then_note_then_push(self):
        a, b = _file("playbook/goal/a.md"), _file("playbook/goal/b.md")
        assert render_pointer_block([a, b]).split("\n") == [
            SELECTOR_POINTER_LINE.format(tag="a", path=a.path), SELECTOR_POINTER_LINE.format(tag="b", path=b.path),
            POINTER_NOTE, POINTER_PUSH]

    def test_block_without_files_is_empty(self):
        assert render_pointer_block([]) == ""


class TestSelectorInputs:
    def test_choices_are_the_group_entries_relative_to_the_root(self):
        assert selector_choices(TREE, "playbook/common/") == ["common/asked.md", "common/zeta.md"]
        assert selector_choices(TREE, "playbook/area/") == []

    def test_group_block_is_the_folder_line_then_the_index_as_written(self):
        tree = Playbook(files={"playbook/goal/index.md": _file("playbook/goal/index.md", "\n- `a.md` — one\n\n")},
                        updated=NOW)
        assert render_selector_group(tree, "playbook/goal/") == "Group folder: goal/\n\n- `a.md` — one"

    def test_group_block_without_an_index(self):
        assert render_selector_group(TREE, "playbook/area/") == "Group folder: area/\n\n"


def test_guidance_sentence_is_appended_to_a_copy():
    declaration = {"name": "delegate", "description": "Delegates.", "parameters": {"type": "object"}}
    out = with_guidance_sentence(declaration)
    assert out["description"] == f"Delegates.\n\n{GUIDANCE_FIELD_SENTENCE}"
    assert out["name"] == "delegate" and out["parameters"] == declaration["parameters"]
    assert declaration["description"] == "Delegates."


def test_guidance_sentence_on_a_declaration_without_a_description():
    assert with_guidance_sentence({"name": "x"})["description"] == f"\n\n{GUIDANCE_FIELD_SENTENCE}"


def test_trace_starts_empty_and_each_trace_has_its_own_lists():
    one = PlaybookTrace(at=NOW, user_id="u", slug="s", project_type="goal", generation=1, run_origin="chat",
                        owner_turn=True)
    two = PlaybookTrace(at=NOW, user_id="u", slug="s", project_type="goal", generation=1, run_origin="chat",
                        owner_turn=True)
    one.placed.append("playbook/goal/a.md")
    assert two.placed == [] and (one.committed, one.ended) == (False, False)


class TestToolTurnGuidance:
    """`build_tool_turn` puts a guidance string beside the result as the declared field; none adds no field."""

    @staticmethod
    def _responses(entry):
        call = ToolCall(name="delegate_to_specialist", args={}, thought_signature="toolu_1")
        messages = build_tool_turn(LLMResponse(text="", tool_calls=[call]), [(call, *entry)])
        return [p.tool_response for p in messages[-1].parts if p.tool_response]

    def test_guidance_rides_beside_the_result(self):
        [response] = self._responses(("done", None, "read it through <step>"))
        assert response["response"] == {"result": "done", "guidance": "read it through <step>"}

    @pytest.mark.parametrize("guidance", [None, ""])
    def test_no_guidance_adds_no_field(self, guidance):
        [response] = self._responses(("done", None, guidance))
        assert response["response"] == {"result": "done"}


# -- placed texts headed by the parts their card was ranked for (SP6) ---------------------------------------------------

def test_placed_entries_without_headings_are_unchanged():
    from src.domain.playbook import PLACED_ENTRIES_HEADER, render_placed_entries
    assert render_placed_entries(["a", "b"]) == f"{PLACED_ENTRIES_HEADER}\n\na\n\nb"
    assert render_placed_entries(["a", "b"], headings=None) == render_placed_entries(["a", "b"])
    assert render_placed_entries(["a", "b"], headings=[None, None]) == render_placed_entries(["a", "b"])
    assert render_placed_entries([], headings=["x"]) == ""


def test_placed_entries_with_headings_carry_the_pair_and_a_line_per_headed_text_in_arrival_order():
    from src.domain.playbook import PLACED_ENTRIES_FOR_EACH, PLACED_ENTRIES_HEADER, render_placed_entries
    got = render_placed_entries(["fixed", "card one", "card two"], headings=[None, "A and B", "B"])
    assert got == "\n\n".join([f"{PLACED_ENTRIES_HEADER} {PLACED_ENTRIES_FOR_EACH}", "fixed", "For A and B:\ncard one",
                               "For B:\ncard two"])


def test_placed_entries_refuse_headings_that_do_not_match_the_views():
    from src.domain.playbook import render_placed_entries
    with pytest.raises(ValueError):
        render_placed_entries(["a", "b"], headings=["x"])
