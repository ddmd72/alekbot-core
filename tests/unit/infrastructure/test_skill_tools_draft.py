from unittest.mock import AsyncMock

import pytest

from src.domain.agent import DeliveryItem
from src.domain.exceptions import SkillCapExceeded, SkillNameReserved, SkillRejected
from src.domain.llm import ToolCall
from src.domain.skill import SKILL_PREVIEW_DELIVERY, DraftResult, FileChangeLine, Skill, render_skill_md, save_command
from src.infrastructure.skill_tools import build_draft_skill_tool_declaration, make_draft_skill_handler


def _call(**kwargs):
    return ToolCall(name="draft_skill", args=kwargs)


def test_declaration_shape():
    d = build_draft_skill_tool_declaration()
    assert d["name"] == "draft_skill"
    assert d["parameters"]["required"] == ["name", "description", "body"]
    # Delivery C (RFC §15.5): an optional `files` property joins; it stays out of `required`.
    assert set(d["parameters"]["properties"]) == {"name", "description", "body", "files"}


async def test_success_delivers_preview_without_leaking_code_in_result_str():
    expected_skill = Skill(name="flight-status", description="Use when a flight is asked about.", body="1. Open.")
    draft = AsyncMock(return_value=DraftResult(code="ab12", skill=expected_skill))
    handle = make_draft_skill_handler(draft)

    r = await handle(_call(name="flight-status", description="Use when a flight is asked about.", body="1. Open."))

    assert not r.failed
    assert "ab12" not in r.result_str
    assert "$skill save" not in r.result_str
    assert len(r.delivery_items) == 1
    item = r.delivery_items[0]
    assert item.type == SKILL_PREVIEW_DELIVERY
    assert item.data["name"] == "flight-status"
    assert item.data["skill_md"] == render_skill_md(expected_skill)
    assert item.data["command"] == save_command("ab12")
    assert "ab12" in item.data["command"]

    draft.assert_awaited_once()
    passed_skill, passed_changes = draft.await_args.args
    assert isinstance(passed_skill, Skill)
    assert passed_skill == expected_skill
    assert passed_changes == []


async def test_validation_error_is_a_failed_result_without_calling_draft():
    draft = AsyncMock()
    handle = make_draft_skill_handler(draft)

    r = await handle(_call(name="Not Kebab Case", description="desc", body="body"))

    assert r.failed
    assert "Tool note: draft rejected" in r.result_str
    assert r.delivery_items == []
    draft.assert_not_awaited()


async def test_empty_body_is_a_validation_error():
    draft = AsyncMock()
    handle = make_draft_skill_handler(draft)

    r = await handle(_call(name="ok-name", description="desc", body="   "))

    assert r.failed
    assert "Tool note: draft rejected" in r.result_str
    draft.assert_not_awaited()


@pytest.mark.parametrize("exc", [SkillRejected("flagged text"), SkillNameReserved("reserved"), SkillCapExceeded("cap")])
async def test_service_rejection_is_a_failed_result_with_reason(exc):
    draft = AsyncMock(side_effect=exc)
    handle = make_draft_skill_handler(draft)

    r = await handle(_call(name="ok-name", description="desc", body="body"))

    assert r.failed
    assert "Tool note: draft rejected" in r.result_str
    assert str(exc) in r.result_str
    assert r.delivery_items == []


async def test_other_exception_is_a_generic_failed_result():
    draft = AsyncMock(side_effect=RuntimeError("firestore down"))
    handle = make_draft_skill_handler(draft)

    r = await handle(_call(name="ok-name", description="desc", body="body"))

    assert r.failed
    assert r.result_str == "Tool note: draft could not be stored."
    assert "firestore down" not in r.result_str


async def test_success_text_says_done_and_forbids_a_repeat_call():
    skill = Skill(name="flight-status", description="Use when a flight is asked about.", body="1. Open.")
    handle = make_draft_skill_handler(AsyncMock(return_value=DraftResult(code="ab12", skill=skill)))

    r = await handle(_call(name="flight-status", description="Use when a flight is asked about.", body="1. Open."))

    assert not r.failed
    assert "Done." in r.result_str
    assert "do not call draft_skill again" in r.result_str
    assert "NOT saved yet" not in r.result_str


async def test_success_result_lists_the_staged_file_changes_for_the_model_to_relay():
    skill = Skill(name="notes-helper", description="Use when notes are asked about.", body="1. Open.")
    summary = [
        FileChangeLine(kind="new", path="notes.md", size=3),
        FileChangeLine(kind="removed", path="old.md"),
        FileChangeLine(kind="unchanged", count=2),
    ]
    handle = make_draft_skill_handler(AsyncMock(return_value=DraftResult(code="ab12", skill=skill, summary=summary)))

    r = await handle(_call(name="notes-helper", description="Use when notes are asked about.", body="1. Open."))

    assert "new notes.md; removed old.md; 2 other files carry over unchanged." in r.result_str
    assert "do not repeat it" in r.result_str
    assert r.result_str.endswith(
        "Now tell the owner in one or two sentences what the skill does, what the draft changes in its files "
        "and that pasting the command activates it.")
    assert "ab12" not in r.result_str


async def test_success_result_without_file_changes_has_no_changes_sentence():
    skill = Skill(name="notes-helper", description="Use when notes are asked about.", body="1. Open.")
    handle = make_draft_skill_handler(AsyncMock(return_value=DraftResult(code="ab12", skill=skill)))

    r = await handle(_call(name="notes-helper", description="Use when notes are asked about.", body="1. Open."))

    assert "What this draft does to the skill's files" not in r.result_str
    assert r.result_str.endswith("what the skill does and that pasting the command activates it.")


async def test_body_only_redraft_with_only_unchanged_lines_has_no_changes_sentence():
    skill = Skill(name="notes-helper", description="Use when notes are asked about.", body="1. Open.")
    summary = [FileChangeLine(kind="unchanged", count=3)]
    handle = make_draft_skill_handler(AsyncMock(return_value=DraftResult(code="ab12", skill=skill, summary=summary)))

    r = await handle(_call(name="notes-helper", description="Use when notes are asked about.", body="1. Open."))

    assert "unchanged" not in r.result_str
    assert "What this draft does" not in r.result_str
    assert r.result_str.endswith("what the skill does and that pasting the command activates it.")
