"""
Unit tests for NotesAgent.

Mock boundary: AgentNotePort and LLM (_call_llm patched).

Tests cover:
- can_handle: accepts manage_self_reminders, rejects other intents and non-QUERY
- create_self_reminder: LLM selects tool, port called, result returned
- update_self_reminder: LLM selects tool, port called with str note_id
- delete_self_reminder: LLM selects tool, port called
- delete not found: port returns False → AgentResponse.FAILED
- note_id int coercion: int note_id coerced to str before port call
- no tool call from LLM: FAILED response
- unknown tool: _execute_tool returns error dict without raising
"""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.adapters.dateutil_recurrence_adapter import DateutilRecurrenceAdapter
from src.agents.notes_agent import (
    _NOTES_SOFT_THRESHOLD, ANSWER_CUT, ANSWER_NOTE_HEAD, ANSWER_RESULTS_HEAD, ANSWER_UNFINISHED,
    NotesAgent,
)
from src.domain.exceptions import LLMUnavailableError
from src.domain.llm import LLMRequest
from src.domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentStatus
from src.domain.agent_note import AgentNote, NoteCreate, NoteUpdate
from src.domain.workspace import BINDING_ONE_REMINDER
from src.infrastructure.agent_manifest import Intent
from src.ports.agent_note_port import AgentNotePort
from src.ports.llm_port import AgentExecutionContext, LLMResponse, ToolCall
from src.ports.prompt_builder_port import PromptBuilderPort
from tests.support.scripted_llm import ScriptedLLM, text, tool_results, tools
from tests.unit.agents.test_notes_agent_tool_fields_e2e import (
    CREATE_ALL, CREATE_BAD_COMPLEXITY, CREATE_BAD_RULE, DELETE, FILE, PARAMS_BIND, UPDATE_ALL, UPDATE_BAD_DUE, Rig,
    _call, _utc,
)

_USER_ID = "user-abc123"
_NOTE_ID = "1741525822123"
_DUE_DT = datetime(2026, 3, 10, 9, 0, 0, tzinfo=timezone.utc)


def _make_note(note_id: str = _NOTE_ID, text: str = "Remind about dentist") -> AgentNote:
    return AgentNote(
        note_id=note_id,
        user_id=_USER_ID,
        text=text,
        instruction=text,
        created_at=datetime(2026, 3, 9, 14, 30, 22, tzinfo=timezone.utc),
        due=_DUE_DT,
    )


def _make_agent():
    port = AsyncMock(spec=AgentNotePort)
    port.list_active_notes.return_value = []
    port.get_note.return_value = _make_note()

    # Real evaluator, not a stub: the agent's create/update paths validate and snap
    # against it, and a mock would let a broken rule through the assertions.
    recurrence = DateutilRecurrenceAdapter()

    execution_context = MagicMock(spec=AgentExecutionContext)
    execution_context.provider = AsyncMock()
    execution_context.model_name = "test-model"

    prompt_builder = AsyncMock(spec=PromptBuilderPort)
    prompt_builder.build_for_agent.return_value = ""

    agent = NotesAgent(
        config=AgentConfig(
            agent_id=f"notes_agent_{_USER_ID}",
            agent_type="notes",
            timeout_ms=10_000,
            capabilities=["note_management"],
        ),
        execution_context=execution_context,
        notes_port=port,
        recurrence=recurrence,
        prompt_builder=prompt_builder,
    )
    return agent, port


def _make_message(query: str = "create a reminder", intent: str = Intent.MANAGE_SELF_REMINDERS) -> AgentMessage:
    return AgentMessage.create(
        sender="quick_response_agent",
        recipient=f"notes_agent_{_USER_ID}",
        intent=AgentIntent.QUERY,
        payload={"intent": intent, "query": query},
        context={"user_id": _USER_ID},
    )


def _tool_response(tool_name: str, tool_args: dict) -> LLMResponse:
    return LLMResponse(text="", tool_calls=[ToolCall(name=tool_name, args=tool_args, id="tc-1")])


def _no_tool_response() -> LLMResponse:
    return LLMResponse(text="I'm not sure what to do.", tool_calls=[])


# =============================================================================
# can_handle
# =============================================================================


class TestCanHandle:

    async def test_accepts_manage_self_reminders(self):
        agent, _ = _make_agent()
        msg = _make_message()
        assert await agent.can_handle(msg) is True

    async def test_rejects_unknown_intent(self):
        agent, _ = _make_agent()
        msg = _make_message(intent="search_memory")
        assert await agent.can_handle(msg) is False

    async def test_rejects_non_query_message_intent(self):
        agent, _ = _make_agent()
        msg = AgentMessage.create(
            sender="router",
            recipient="notes_agent",
            intent=AgentIntent.INFORM,
            payload={"intent": Intent.MANAGE_SELF_REMINDERS},
            context={"user_id": _USER_ID},
        )
        assert await agent.can_handle(msg) is False


# =============================================================================
# create_self_reminder
# =============================================================================


class TestCreateSelfReminder:

    async def test_create_calls_port(self):
        agent, port = _make_agent()
        port.create_note.return_value = _make_note()

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "create_self_reminder", {"text": "Remind about dentist", "due": "2026-03-10T09:00:00+00:00"}
        ), _no_tool_response()]):
            response = await agent.execute(_make_message("remind me about dentist tomorrow at 9am"))

        assert response.status == AgentStatus.SUCCESS
        port.create_note.assert_called_once()

    async def test_create_passes_text_to_port(self):
        agent, port = _make_agent()
        port.create_note.return_value = _make_note(text="Prague hotel booked")

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "create_self_reminder", {"text": "Prague hotel booked", "due": "2026-03-10T09:00:00+00:00"}
        ), _no_tool_response()]):
            await agent.execute(_make_message())

        call_arg: NoteCreate = port.create_note.call_args[0][0]
        assert call_arg.text == "Prague hotel booked"
        assert call_arg.user_id == _USER_ID

    async def test_create_result_is_success(self):
        agent, port = _make_agent()
        port.create_note.return_value = _make_note()

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "create_self_reminder", {"text": "Note text", "due": "2026-03-10T09:00:00+00:00"}
        ), _no_tool_response()]):
            response = await agent.execute(_make_message())

        assert response.status == AgentStatus.SUCCESS

    async def test_create_accepts_a_sub_hourly_rule(self):
        """The 2026-09-30 flight-tracking request: the model's MINUTELY rule was
        refused. It must now reach the port as given."""
        agent, port = _make_agent()
        port.create_note.return_value = _make_note()

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "create_self_reminder", {
                "text": "Track flight", "due": "2026-03-10T09:00:00+00:00",
                "recurrence": "FREQ=MINUTELY;INTERVAL=10",
            }
        ), _no_tool_response()]):
            await agent.execute(_make_message())

        call_arg: NoteCreate = port.create_note.call_args[0][0]
        assert call_arg.recurrence == "FREQ=MINUTELY;INTERVAL=10"

    def test_instruction_param_forbids_guessed_ids(self):
        """The ID is minted by create_note — any ID in the instruction is invented."""
        from src.agents.notes_agent import _TOOL_DECLARATIONS
        create = next(t for t in _TOOL_DECLARATIONS if t["name"] == "create_self_reminder")
        desc = create["parameters"]["properties"]["instruction"]["description"]
        assert "Never write a reminder ID" in desc

    async def test_create_missing_due_returns_failure(self):
        agent, port = _make_agent()

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "create_self_reminder", {"text": "Remind about dentist"}  # no due
        ), _no_tool_response()]):
            response = await agent.execute(_make_message())

        assert response.status == AgentStatus.FAILED
        port.create_note.assert_not_called()


# =============================================================================
# update_self_reminder
# =============================================================================


class TestUpdateSelfReminder:

    async def test_update_calls_port(self):
        agent, port = _make_agent()
        port.update_note.return_value = _make_note(text="Updated text")

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "update_self_reminder", {"note_id": _NOTE_ID, "text": "Updated text"}
        ), _no_tool_response()]):
            response = await agent.execute(_make_message(f"update reminder {_NOTE_ID}"))

        assert response.status == AgentStatus.SUCCESS
        port.update_note.assert_called_once()

    async def test_update_passes_correct_data_to_port(self):
        agent, port = _make_agent()
        port.update_note.return_value = _make_note()

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "update_self_reminder", {"note_id": _NOTE_ID, "text": "New text"}
        ), _no_tool_response()]):
            await agent.execute(_make_message())

        call_arg: NoteUpdate = port.update_note.call_args[0][0]
        assert call_arg.note_id == _NOTE_ID
        assert call_arg.user_id == _USER_ID
        assert call_arg.text == "New text"

    async def test_update_coerces_int_note_id_to_str(self):
        agent, port = _make_agent()
        port.update_note.return_value = _make_note()

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "update_self_reminder", {"note_id": 1741525822123, "text": "Fixed"}
        ), _no_tool_response()]):
            await agent.execute(_make_message())

        call_arg: NoteUpdate = port.update_note.call_args[0][0]
        assert isinstance(call_arg.note_id, str)
        assert call_arg.note_id == "1741525822123"


# =============================================================================
# delete_self_reminder
# =============================================================================


class TestDeleteSelfReminder:

    async def test_delete_calls_port(self):
        agent, port = _make_agent()
        port.delete_note.return_value = True

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "delete_self_reminder", {"note_id": _NOTE_ID}
        ), _no_tool_response()]):
            response = await agent.execute(_make_message(f"delete reminder {_NOTE_ID}"))

        assert response.status == AgentStatus.SUCCESS
        port.delete_note.assert_called_once_with(note_id=_NOTE_ID, user_id=_USER_ID)

    async def test_delete_coerces_int_note_id_to_str(self):
        agent, port = _make_agent()
        port.delete_note.return_value = True

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "delete_self_reminder", {"note_id": 1741525822123}
        ), _no_tool_response()]):
            await agent.execute(_make_message())

        call_kwargs = port.delete_note.call_args.kwargs
        assert isinstance(call_kwargs["note_id"], str)
        assert call_kwargs["note_id"] == "1741525822123"

    async def test_delete_not_found_returns_failure(self):
        agent, port = _make_agent()
        port.delete_note.return_value = False

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "delete_self_reminder", {"note_id": "nonexistent"}
        ), _no_tool_response()]):
            response = await agent.execute(_make_message())

        assert response.status == AgentStatus.FAILED


# =============================================================================
# LLM returns no tool call
# =============================================================================


class TestNoToolCall:

    async def test_no_tool_call_returns_text_response(self):
        """LLM returning text without tool calls is valid — error messages, clarifications."""
        agent, _ = _make_agent()

        with patch.object(agent, "_call_llm", side_effect=[_no_tool_response()]):
            response = await agent.execute(_make_message("do something unclear"))

        assert response.status == AgentStatus.SUCCESS


# =============================================================================
# _execute_tool — unknown tool name
# =============================================================================


class TestExecuteTool:

    async def test_unknown_tool_returns_error_dict(self):
        agent, _ = _make_agent()
        result = await agent._execute_tool("unknown_tool", {}, _USER_ID, _USER_ID)
        assert "error" in result
        assert "unknown_tool" in result["error"]


# =============================================================================
# _resolve_tz
# =============================================================================


class TestResolveTz:

    def test_none_input_returns_utc(self):
        from src.agents.notes_agent import _resolve_tz
        from zoneinfo import ZoneInfo

        result = _resolve_tz(None)
        assert result == ZoneInfo("UTC")

    def test_empty_string_returns_utc(self):
        from src.agents.notes_agent import _resolve_tz
        from zoneinfo import ZoneInfo

        result = _resolve_tz("")
        assert result == ZoneInfo("UTC")

    def test_invalid_timezone_returns_utc(self):
        from src.agents.notes_agent import _resolve_tz
        from zoneinfo import ZoneInfo

        result = _resolve_tz("Invalid/TZ")
        assert result == ZoneInfo("UTC")

    def test_valid_timezone_returned(self):
        from src.agents.notes_agent import _resolve_tz
        from zoneinfo import ZoneInfo

        result = _resolve_tz("Europe/Madrid")
        assert result == ZoneInfo("Europe/Madrid")


# =============================================================================
# _parse_dt
# =============================================================================


class TestParseDt:

    def test_naive_datetime_gets_user_tz(self):
        from src.agents.notes_agent import _parse_dt
        from zoneinfo import ZoneInfo

        user_tz = ZoneInfo("Europe/Madrid")
        # naive datetime — no tzinfo
        result = _parse_dt("2026-03-01T10:00:00", user_tz)

        assert result is not None
        assert result.tzinfo == timezone.utc
        # 10:00 Europe/Madrid in March (UTC+1) → 09:00 UTC
        assert result.hour == 9

    def test_invalid_string_returns_none(self):
        from src.agents.notes_agent import _parse_dt
        from zoneinfo import ZoneInfo

        user_tz = ZoneInfo("UTC")
        result = _parse_dt("not-a-date", user_tz)
        assert result is None

    def test_none_input_returns_none(self):
        from src.agents.notes_agent import _parse_dt
        from zoneinfo import ZoneInfo

        result = _parse_dt(None, ZoneInfo("UTC"))
        assert result is None

    def test_tz_aware_datetime_converted_to_utc(self):
        from src.agents.notes_agent import _parse_dt
        from zoneinfo import ZoneInfo

        user_tz = ZoneInfo("UTC")
        result = _parse_dt("2026-03-10T09:00:00+00:00", user_tz)
        assert result is not None
        assert result.tzinfo == timezone.utc


# =============================================================================
# _parse_recurrence
# =============================================================================


class TestNormalizeRule:
    """Replaces TestParseRecurrence: the tool argument is an RRULE string now, and
    the agent canonicalises it through RecurrencePort instead of building a value
    object from a {type, interval} map."""

    def test_valid_rule_is_canonicalised(self):
        agent, _ = _make_agent()
        assert agent._normalize_rule("rrule:freq=weekly;byday=tu,fr") == "FREQ=WEEKLY;BYDAY=TU,FR"

    def test_none_input_returns_none(self):
        agent, _ = _make_agent()
        assert agent._normalize_rule(None) is None

    def test_blank_input_returns_none(self):
        agent, _ = _make_agent()
        assert agent._normalize_rule("   ") is None

    def test_invalid_rule_raises_with_the_reason(self):
        """The message reaches the LLM as a tool error, so it must name the rule and
        why it was refused — enough to retry without guessing."""
        agent, _ = _make_agent()
        with pytest.raises(ValueError, match="FREQ"):
            agent._normalize_rule("INTERVAL=2")


# =============================================================================
# _run — missing prompt_builder raises
# =============================================================================


class TestRunMissingPromptBuilder:

    async def test_raises_when_no_prompt_builder(self):
        port = AsyncMock(spec=AgentNotePort)
        execution_context = MagicMock(spec=AgentExecutionContext)
        execution_context.provider = AsyncMock()
        execution_context.model_name = "test-model"

        agent = NotesAgent(
            config=AgentConfig(
                agent_id=f"notes_agent_{_USER_ID}",
                agent_type="notes",
                timeout_ms=10_000,
                capabilities=["note_management"],
            ),
            execution_context=execution_context,
            notes_port=port,
            recurrence=DateutilRecurrenceAdapter(),
            prompt_builder=None,  # explicitly no prompt_builder
        )

        with pytest.raises(ValueError, match="NotesAgent requires prompt_builder"):
            await agent._run("remind me of something", _USER_ID, _USER_ID)


# =============================================================================
# _run — active_notes formatting appended to system_prompt
# =============================================================================


class TestRunActiveNotesFormatting:

    async def test_active_notes_block_appended_to_system_prompt(self):
        port = AsyncMock(spec=AgentNotePort)
        note = _make_note()
        # list_active_notes is called twice: once in _run, once after create in _execute_tool
        port.list_active_notes.return_value = [note]
        port.create_note.return_value = note

        execution_context = MagicMock(spec=AgentExecutionContext)
        execution_context.provider = AsyncMock()
        execution_context.model_name = "test-model"

        prompt_builder = AsyncMock(spec=PromptBuilderPort)
        prompt_builder.build_for_agent.return_value = "BASE_PROMPT"

        agent = NotesAgent(
            config=AgentConfig(
                agent_id=f"notes_agent_{_USER_ID}",
                agent_type="notes",
                timeout_ms=10_000,
                capabilities=["note_management"],
            ),
            execution_context=execution_context,
            notes_port=port,
            recurrence=DateutilRecurrenceAdapter(),
            prompt_builder=prompt_builder,
        )

        captured_request = []

        async def fake_call_llm(request, turn):
            captured_request.append(request)
            resp = MagicMock()
            resp.tool_calls = []
            resp.text = "ok"
            resp.raw_content = None
            return resp

        with patch.object(agent, "_call_llm", side_effect=fake_call_llm):
            await agent._run("do something", _USER_ID, _USER_ID)

        assert len(captured_request) == 1
        system_instr = captured_request[0].system_instruction
        assert "active_reminders {" in system_instr
        assert note.note_id in system_instr
        assert note.text in system_instr
        assert note.instruction in system_instr


# =============================================================================
# _execute_tool create — soft threshold alert
# =============================================================================


class TestCreateSoftThresholdAlert:

    async def test_alert_set_when_at_soft_threshold(self):
        from src.agents.notes_agent import _NOTES_SOFT_THRESHOLD

        agent, port = _make_agent()
        note = _make_note()
        port.create_note.return_value = note
        # Return exactly _NOTES_SOFT_THRESHOLD notes so len(active) >= threshold
        port.list_active_notes.return_value = [_make_note(note_id=str(i)) for i in range(_NOTES_SOFT_THRESHOLD)]

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
            "create_self_reminder",
            {"text": "Remind about dentist", "instruction": "Call dentist", "due": "2026-03-10T09:00:00+00:00"},
        ), _no_tool_response()]):
            response = await agent.execute(_make_message("remind me about dentist"))

        assert response.status == AgentStatus.SUCCESS
        # Verify alert was set: re-run _execute_tool directly
        port.list_active_notes.return_value = [_make_note(note_id=str(i)) for i in range(_NOTES_SOFT_THRESHOLD)]
        result = await agent._execute_tool(
            "create_self_reminder",
            {"text": "Another reminder", "instruction": "Do it", "due": "2026-03-10T09:00:00+00:00"},
            _USER_ID,
            _USER_ID,
        )
        assert "alert" in result

    async def test_no_alert_below_soft_threshold(self):
        from src.agents.notes_agent import _NOTES_SOFT_THRESHOLD

        agent, port = _make_agent()
        note = _make_note()
        port.create_note.return_value = note
        # Return fewer notes than threshold
        port.list_active_notes.return_value = [_make_note(note_id=str(i)) for i in range(_NOTES_SOFT_THRESHOLD - 1)]

        result = await agent._execute_tool(
            "create_self_reminder",
            {"text": "Single reminder", "instruction": "Do it", "due": "2026-03-10T09:00:00+00:00"},
            _USER_ID,
            _USER_ID,
        )
        assert "alert" not in result


# =============================================================================
# _notify — no notification_service and exception swallowing
# =============================================================================


class TestNotify:

    async def test_returns_early_when_no_notification_service(self):
        agent, _ = _make_agent()
        # _make_agent does not inject notification_service → it is None
        # Should return without raising
        await agent._notify(_USER_ID, _USER_ID, "test message")

    async def test_exception_in_notify_raw_is_swallowed(self):
        from unittest.mock import AsyncMock as _AsyncMock

        notification_service = MagicMock()
        notification_service.notify_raw = _AsyncMock(side_effect=RuntimeError("channel unavailable"))

        port = AsyncMock(spec=AgentNotePort)
        execution_context = MagicMock(spec=AgentExecutionContext)
        execution_context.provider = AsyncMock()
        execution_context.model_name = "test-model"

        agent = NotesAgent(
            config=AgentConfig(
                agent_id=f"notes_agent_{_USER_ID}",
                agent_type="notes",
                timeout_ms=10_000,
                capabilities=["note_management"],
            ),
            execution_context=execution_context,
            notes_port=port,
            recurrence=DateutilRecurrenceAdapter(),
            notification_service=notification_service,
        )

        # Must not raise despite notify_raw raising
        await agent._notify(_USER_ID, _USER_ID, "test message")
        notification_service.notify_raw.assert_called_once()


# =============================================================================
# set / updated notices: the instruction the reminder runs, as reminder.txt
# =============================================================================


def _agent_with_notify():
    port = AsyncMock(spec=AgentNotePort)
    port.list_active_notes.return_value = []
    port.get_note.return_value = _make_note()
    execution_context = MagicMock(spec=AgentExecutionContext)
    execution_context.provider = AsyncMock()
    execution_context.model_name = "test-model"
    prompt_builder = AsyncMock(spec=PromptBuilderPort)
    prompt_builder.build_for_agent.return_value = ""
    notify = MagicMock()
    notify.notify_raw = AsyncMock()
    agent = NotesAgent(
        config=AgentConfig(agent_id=f"notes_agent_{_USER_ID}", agent_type="notes", timeout_ms=10_000,
                           capabilities=["note_management"]),
        execution_context=execution_context, notes_port=port, recurrence=DateutilRecurrenceAdapter(),
        prompt_builder=prompt_builder, notification_service=notify,
    )
    return agent, port, notify


class TestReminderNoticeFile:

    @pytest.mark.parametrize("tool, args", [
        ("create_self_reminder", {"text": "Remind about dentist", "instruction": "Remind about dentist",
                                  "due": "2026-03-10T09:00:00+00:00"}),
        ("update_self_reminder", {"note_id": _NOTE_ID, "due": "2026-03-10T09:00:00+00:00"}),
    ])
    async def test_the_notice_files_the_stored_instruction_and_names_the_reminder_in_the_message(self, tool, args):
        """On an update that leaves the instruction alone, the file holds the stored one: what the reminder will run."""
        agent, port, notify = _agent_with_notify()
        stored = AgentNote(note_id=_NOTE_ID, user_id=_USER_ID, text="Prague hotel booked",
                           instruction="Remind about dentist\n`$task send x` <!channel>",
                           created_at=_DUE_DT, due=_DUE_DT)
        port.create_note.return_value = stored
        port.update_note.return_value = stored

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(tool, args), _no_tool_response()]):
            await agent.execute(_make_message())

        kwargs = notify.notify_raw.call_args.kwargs
        file = kwargs["attachment"]
        assert kwargs["literal"] is True and kwargs["text"] == file.message
        assert file.filename == "reminder.txt" and file.title == "Prague hotel booked"
        assert file.content == stored.instruction.encode("utf-8")
        assert file.message.split("\n")[0].endswith('Reminder ' + ("set" if tool.startswith("create") else "updated")
                                                     + ': "Prague hotel booked"')
        assert stored.instruction not in file.message

    async def test_a_reminder_with_no_instruction_gets_its_message_and_no_file(self):
        agent, port, notify = _agent_with_notify()
        port.create_note.return_value = AgentNote(note_id=_NOTE_ID, user_id=_USER_ID, text="Remind about dentist",
                                                  instruction="", created_at=_DUE_DT, due=_DUE_DT)

        with patch.object(agent, "_call_llm", side_effect=[_tool_response(
                "create_self_reminder", {"text": "Remind about dentist", "due": "2026-03-10T09:00:00+00:00"}),
                _no_tool_response()]):
            await agent.execute(_make_message())

        kwargs = notify.notify_raw.call_args.kwargs
        assert "attachment" not in kwargs and kwargs["text"].startswith('📌 Reminder set: "Remind about dentist"')


# =============================================================================
# The run on DelegationEngine: the answer to the orchestrator is composed by code from the record of writes
# =============================================================================
# The real agent behind the real coordinator, over the real note adapter on the evaluating Firestore fake, with a
# scripted model (the rig of the tool-field e2e file). Every assertion reads the delegation's answer, a stored document
# or what the model was sent.


class TestTheAnswerIsTheRecordOfWrites:

    async def test_a_write_then_a_closing_text_gives_the_code_built_receipt_and_the_note(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), text("Reminder set.")]).start()

        response = await rig.delegate(PARAMS_BIND)

        assert response.status == AgentStatus.SUCCESS
        [note_id] = rig.docs
        assert response.result == (
            f"{ANSWER_RESULTS_HEAD}\n"
            f"- created \"Springfield news every morning\" (id {note_id}): fires 13 Mar 2030 08:00 CET, repeats every "
            f"day at 08:00 · workspace file {FILE}\n\n"
            f"{ANSWER_NOTE_HEAD}\nReminder set."
        )
        assert rig.finished()

    async def test_the_call_after_a_write_carries_the_same_tools_and_prompt(self):
        """The cached prefix holds: the second request re-sends the first one's tools and system prompt."""
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), text("Reminder set.")]).start()

        await rig.delegate()

        first, second = rig.llm.requests
        assert second.tools == first.tools and [t["name"] for t in first.tools][:3] == [
            "create_self_reminder", "update_self_reminder", "delete_self_reminder"]
        assert second.system_instruction == first.system_instruction
        assert rig.finished()

    async def test_a_failed_write_is_fixed_in_the_same_run_and_both_are_reported(self):
        """The model reads the tool error and retries; the bound workspace file goes to the write that succeeded."""
        fixed = {**CREATE_BAD_RULE, "recurrence": "FREQ=DAILY"}
        rig = await Rig([tools(("create_self_reminder", CREATE_BAD_RULE)), tools(("create_self_reminder", fixed)),
                         text("Reminder set.")]).start()

        response = await rig.delegate(PARAMS_BIND)

        assert response.status == AgentStatus.SUCCESS
        [(note_id, doc)] = rig.docs.items()
        assert doc["recurrence"] == "FREQ=DAILY" and doc["workspace_file"] == FILE
        assert "Invalid recurrence rule" in str(rig.results_of("create_self_reminder")[0])
        lines = str(response.result).split("\n")
        assert lines[1].startswith("- create_self_reminder failed: Invalid recurrence rule")
        assert lines[2].startswith(f"- created \"Call dad\" (id {note_id}): fires ")
        assert len(rig.receipts) == 1
        assert rig.finished()

    async def test_a_partial_failure_lists_the_failed_write_and_the_stored_one_in_call_order(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), text("Updated.")]).start()
        seeded = await rig.seed(recurrence=None)
        rig.llm.script[0] = tools(("update_self_reminder", _call(UPDATE_BAD_DUE, seeded)),
                                  ("create_self_reminder", CREATE_ALL))

        response = await rig.delegate()

        assert response.status == AgentStatus.SUCCESS
        lines = str(response.result).split("\n")
        assert lines[0] == ANSWER_RESULTS_HEAD
        assert lines[1].startswith("- update_self_reminder failed: update_self_reminder: 'due' 'next tuesday 9am'")
        assert lines[2].startswith("- created \"Springfield news every morning\"")
        assert rig.docs[seeded]["due"] == _utc(2030, 7, 1, 9, 0) and len(rig.docs) == 2
        assert rig.finished()

    async def test_an_update_reports_old_to_new_and_a_delete_its_label_and_fire_time(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), text("Done.")]).start()
        updated, deleted = await rig.seed(), await rig.seed(text="Weather in Springfield")
        rig.llm.script[0] = tools(("update_self_reminder", _call(UPDATE_ALL, updated)),
                                  ("delete_self_reminder", _call(DELETE, deleted)))

        response = await rig.delegate()

        assert response.status == AgentStatus.SUCCESS
        weekly_mo, weekly_fr = (DateutilRecurrenceAdapter().describe(r)
                                for r in ("FREQ=WEEKLY;BYDAY=MO", "FREQ=WEEKLY;BYDAY=FR"))
        update_line, delete_line = str(response.result).split("\n")[1:3]
        assert update_line == (
            f"- updated \"Weather in Springfield\" (id {updated}): fires 17 May 2030 09:00 CEST, repeats {weekly_fr} "
            f"· workspace file {FILE}; changed: label \"Springfield news every morning\" → \"Weather in Springfield\"; "
            f"instruction rewritten; fire time 01 Jul 2030 11:00 CEST → 17 May 2030 09:00 CEST; "
            f"schedule {weekly_mo} → {weekly_fr}; complexity small_talk → simple_analytics"
        )
        assert delete_line == (f"- deleted \"Weather in Springfield\" (id {deleted}), which was due 01 Jul 2030 11:00 "
                               f"CEST, repeats {weekly_mo}")
        assert rig.finished()

    async def test_the_binding_guard_still_refuses_several_binding_writes_then_binds_the_next_one(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), tools(("create_self_reminder", CREATE_ALL)),
                         text("Updated.")]).start()
        seeded = await rig.seed(workspace_file=None)
        rig.llm.script[0] = tools(("create_self_reminder", CREATE_ALL),
                                  ("update_self_reminder", _call(UPDATE_ALL, seeded)))
        rig.llm.script[1] = tools(("update_self_reminder", _call(UPDATE_ALL, seeded)))

        response = await rig.delegate(PARAMS_BIND)

        assert response.status == AgentStatus.SUCCESS
        assert list(rig.docs) == [seeded] and rig.docs[seeded]["workspace_file"] == FILE
        assert all(BINDING_ONE_REMINDER in str(result) for _, result in tool_results(rig.llm)[:2])
        lines = str(response.result).split("\n")
        assert [line.split(" failed:")[0] for line in lines[1:3]] == ["- create_self_reminder", "- update_self_reminder"]
        assert lines[3].startswith(f"- updated \"Weather in Springfield\" (id {seeded})")
        assert rig.finished()

    async def test_the_read_only_path_answers_with_the_models_text(self):
        rig = await Rig([text("One reminder: Springfield news every morning.")]).start()
        await rig.seed()
        before = {k: dict(v) for k, v in rig.docs.items()}

        response = await rig.delegate(query="list my reminders")

        assert response.status == AgentStatus.SUCCESS
        assert response.result == f"{ANSWER_NOTE_HEAD}\nOne reminder: Springfield news every morning."
        assert "active_reminders {" in rig.llm.requests[0].system_instruction
        assert rig.docs == before and rig.receipts == []
        assert rig.finished()

    async def test_a_run_cut_at_the_turn_cap_still_reports_its_writes(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)),
                         *[tools(("create_self_reminder", CREATE_BAD_RULE))] * (NotesAgent.MAX_TURNS - 1)]).start()

        response = await rig.delegate()

        assert response.status == AgentStatus.SUCCESS
        result = str(response.result)
        assert result.split("\n")[1].startswith("- created \"Springfield news every morning\"")
        assert result.endswith(ANSWER_CUT) and ANSWER_NOTE_HEAD not in result
        assert len(rig.docs) == 1
        assert rig.finished()

    async def test_a_model_error_after_a_stored_write_answers_from_the_record(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), RuntimeError("the model is gone")]).start()

        response = await rig.delegate()

        assert response.status == AgentStatus.SUCCESS
        result = str(response.result)
        assert "- created \"Springfield news every morning\"" in result and result.endswith(ANSWER_CUT)
        assert rig.finished()

    async def test_a_run_that_stored_nothing_and_failed_a_write_fails_with_its_lines_and_note(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_BAD_RULE)), text("Could not set it.")]).start()

        response = await rig.delegate()

        assert response.status == AgentStatus.FAILED
        assert response.error.startswith(f"{ANSWER_RESULTS_HEAD}\n- create_self_reminder failed: Invalid recurrence")
        assert response.error.endswith(f"{ANSWER_NOTE_HEAD}\nCould not set it.")
        assert rig.finished()


async def _seed_up_to(rig, count: int) -> list:
    return [await rig.seed(text=f"Springfield news every morning {i}") for i in range(count)]


class _SlowSecondCall(ScriptedLLM):
    """The second model call outlasts any deadline of the test (it is cancelled, never answered)."""

    async def generate_content(self, request: LLMRequest) -> LLMResponse:
        if len(self.requests) == 1:
            self.requests.append(request.model_copy(deep=True))
            await asyncio.sleep(30)
        return await super().generate_content(request)


class TestTheReceiptsWordingAndTheRunsLimits:

    async def test_the_header_and_a_refused_call_line_name_the_tool_once(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_BAD_COMPLEXITY)), text("Could not set it.")]).start()

        response = await rig.delegate()

        head, line = response.error.split("\n")[:2]
        assert head == ("What the notes specialist's tools did, in order. A refused call is followed by the corrected "
                        "call when the specialist could fix it; error texts were written for the specialist:")
        assert line.startswith("- create_self_reminder call refused: unknown 'complexity' 'deep'")
        assert "create_self_reminder: " not in line
        assert rig.finished()

    async def test_a_delete_line_says_when_the_reminder_was_set_to_fire(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), text("Deleted.")]).start()
        deleted = await rig.seed(recurrence=None)
        rig.llm.script[0] = tools(("delete_self_reminder", _call(DELETE, deleted)))

        response = await rig.delegate()

        assert str(response.result).split("\n")[1] == (
            f"- deleted \"Springfield news every morning\" (id {deleted}), which was set to fire 01 Jul 2030 11:00 "
            "CEST, one-time")
        assert rig.finished()

    async def test_the_soft_cap_alert_states_the_count_and_the_receipt_carries_it(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), text("Reminder set.")]).start()
        await _seed_up_to(rig, _NOTES_SOFT_THRESHOLD - 1)

        response = await rig.delegate()

        [alert] = [r["alert"] if isinstance(r, dict) else str(r) for r in rig.results_of("create_self_reminder")]
        assert f"There are now {_NOTES_SOFT_THRESHOLD} active reminders" in alert
        assert "Code reports this count to the orchestrator" in alert and "Review working_memory" not in alert
        assert "Delete no reminder this request did not name." in alert
        created = [line for line in str(response.result).split("\n") if line.startswith("- created")]
        assert created[0].endswith(f" · now {_NOTES_SOFT_THRESHOLD} active reminders, at or above the soft cap of "
                                   f"{_NOTES_SOFT_THRESHOLD}")
        assert rig.finished()

    async def test_the_active_count_is_left_out_after_a_later_delete_of_the_run(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), tools(("delete_self_reminder", DELETE)),
                         text("Done.")]).start()
        seeded = await _seed_up_to(rig, _NOTES_SOFT_THRESHOLD - 1)
        rig.llm.script[1] = tools(("delete_self_reminder", _call(DELETE, seeded[0])))

        response = await rig.delegate()

        lines = str(response.result).split("\n")
        assert lines[1].startswith("- created ") and "active reminders" not in lines[1]
        assert lines[2].startswith("- deleted ")
        assert rig.finished()

    async def test_a_failed_soft_cap_read_never_marks_a_stored_create_as_failed(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), text("Reminder set.")]).start()
        listing = rig.notes.list_active_notes
        calls = []

        async def list_until_stored(*args, **kwargs):
            # 1: the prompt's active_reminders block; 2: the adapter's own hard-cap read inside create_note;
            # 3: the soft-cap count after the create is stored.
            calls.append(1)
            if len(calls) > 2:
                raise RuntimeError("the store is gone")
            return await listing(*args, **kwargs)

        rig.notes.list_active_notes = list_until_stored

        response = await rig.delegate()

        assert response.status == AgentStatus.SUCCESS and len(rig.docs) == 1
        assert str(response.result).split("\n")[1].startswith("- created \"Springfield news every morning\"")
        [result] = rig.results_of("create_self_reminder")
        assert "'status': 'created'" in str(result) and "alert" not in str(result)
        assert len(rig.receipts) == 1 and len(calls) == 3
        assert rig.finished()

    async def test_an_error_exit_after_a_stored_write_gets_its_own_line(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), RuntimeError("the model is gone")]).start()

        response = await rig.delegate()

        assert response.status == AgentStatus.SUCCESS
        assert str(response.result).endswith(
            "\n\nTool note: the notes specialist stopped on an error; the lines above are what ran.")
        assert rig.finished()

    async def test_a_transient_error_out_of_the_run_is_not_retried_by_a_whole_run_retry(self):
        """NO_RETRY_POLICY: BaseAgent never re-executes the run, so its writes cannot run twice. The transient error
        comes from the prompt build, where it reaches BaseAgent as raised; a retrying policy would build it again."""
        rig = await Rig([]).start()
        builds = []

        async def build_for_agent(**kwargs):
            builds.append(kwargs)
            raise LLMUnavailableError("overloaded")

        rig.agent._prompt_builder.build_for_agent = build_for_agent

        response = await rig.delegate()

        assert response.status == AgentStatus.FAILED
        assert len(builds) == 1 and rig.llm.requests == []

    @pytest.mark.slow
    async def test_a_slow_step_near_the_hard_timeout_still_returns_the_receipt(self):
        rig = await Rig([]).start()
        rig.llm = rig.agent._llm = _SlowSecondCall([tools(("create_self_reminder", CREATE_ALL)), text("unused")])
        rig.agent.config.timeout_ms = 1_500     # the loop stops deadline_margin_s (1 s) before it

        response = await rig.delegate()

        assert response.status == AgentStatus.SUCCESS and len(rig.docs) == 1
        result = str(response.result)
        assert result.split("\n")[1].startswith("- created \"Springfield news every morning\"")
        assert result.endswith(ANSWER_CUT)

    @pytest.mark.slow
    async def test_a_write_still_running_at_the_deadline_is_reported_as_unknown_never_as_not_done(self):
        rig = await Rig([tools(("create_self_reminder", CREATE_ALL)), text("unused")]).start()
        rig.agent.config.timeout_ms = 1_500

        async def hang(*args, **kwargs):
            await asyncio.sleep(30)

        rig.notes.create_note = hang

        response = await rig.delegate()

        assert response.status == AgentStatus.SUCCESS
        lines = str(response.result).split("\n")
        assert lines[1] == f"- create_self_reminder {ANSWER_UNFINISHED}"
        assert lines[-1] == ANSWER_CUT
