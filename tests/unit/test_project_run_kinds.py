"""Every way a request or a turn reaches a project session, classified (PROJECT_CHANNELS_RFC §5.3;
decisions/project_prefix_frozen_per_generation.md). Modelled on `test_locked_user_entry_points.py`.

A project generation has one cached prefix: Smart sends the generation's stored prefix on every run, the fold and the
keep-alive re-send the frame of the last turn the talk may go on from, and every stored turn re-sends what its run sent. A new path into a project
session is where that breaks silently: a run that builds its own request, a turn stored in another form than it was
sent. So the AST of `src/` is scanned for the sites such a path goes through, and each must be a row here:
- a `notify(` call (any of them can reach a project: its channel may be a workroom, or it names a project);
- a write of the history-session-id key (`HISTORY_SESSION_ID_KEY`, which makes a run a project run);
- a caller of a project turn writer (`append_*_turn`, `append_background`, `_append_project_pair`, and the handler's
  `_save_project_owner_turn`, through which the owner turn and the late answer are stored);
- a reader of a stored frame (`get_request_frame`, `get_prefix_frame`).

A row is `kind, agent, shares the project prefix, why`. An unclassified site fails, and so does a row whose site is
gone. `smart_run_kinds()` (the kinds whose agent is Smart) parametrizes the byte-identity tests
(`tests/unit/agents/core/test_smart_project_prefix.py`).
"""
import ast
from pathlib import Path
from typing import Dict, List, NamedTuple, Set, Tuple

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
_WRITERS = {"append_owner_turn", "append_unanswered_owner_turn", "append_member_turn", "append_background_turn",
            "append_background", "_append_project_pair", "_save_project_owner_turn"}
_FRAME_READERS = {"get_request_frame", "get_prefix_frame"}


class Row(NamedTuple):
    kind: str
    agent: str          # "smart", "quick" (notify without an agent), another agent type, or "none" (no model request)
    shares: bool        # sends the generation's one prefix (or stores a turn the next request re-sends as sent)
    why: str


_QUICK = ("Quick builds its own request (another prompt and tool list) and is not the project's prefix; its stored pair "
          "comes after the owner's last words, so the next Smart request still reads the cache up to them")
_NO_RUN = "no model request: the turn is stored and the next Smart request re-sends it as stored"

RUN_KINDS: Dict[str, Row] = {
    # -- Smart's runs: the generation's one prefix ----------------------------------------------------------------
    "src/handlers/conversation_handler.py::ConversationHandler._handle_message::history_id": Row(
        "owner_turn", "smart", True, "the owner's turn in a workroom; Smart sends the stored prefix"),
    "src/handlers/conversation_handler.py::ConversationHandler._handle_message::write:_save_project_owner_turn": Row(
        "owner_turn", "smart", True, "stored with its live instant and history mark, re-sent as it was sent"),
    "src/handlers/conversation_handler.py::ConversationHandler._finish_long_turn::write:_save_project_owner_turn": Row(
        "late_answer", "smart", True, "a long turn is the owner's Smart run; its answer is stored as the owner turn"),
    "src/handlers/conversation_handler.py::ConversationHandler._save_project_owner_turn::write:append_owner_turn": Row(
        "owner_turn", "smart", True, "the one writer of an answered owner turn"),
    "src/services/execute_reminder_task.py::ExecuteReminderTask.__call__::notify": Row(
        "project_reminder", "smart", True, "a project's reminder runs on Smart in its workroom (`project_slug`)"),
    "src/services/external_task_delivery_task.py::ExternalTaskDeliveryTask.__call__::notify": Row(
        "external_task_delivery", "smart", True, "the alert turn runs on Smart in the task's origin channel"),
    "src/services/project_draft_event_task.py::ProjectDraftEventTask._turn::notify": Row(
        "draft_event", "smart", True, "the owner's press is told to Smart in the project's place"),
    "src/services/daily_email_review_task.py::DailyEmailReviewTask.__call__::notify": Row(
        "daily_email_review", "smart", True, "runs on Smart in the primary, which may be a workroom"),
    "src/services/voice_note_wake.py::VoiceNoteWake.wake::notify": Row(
        "voice_notes_wake", "smart", True,
        "the voice-notes wake-up runs on Smart in the primary (no override), which may be a workroom "
        "(VOICE_NOTES_RFC §10.4)"),
    "src/services/coaching_types/learning/tutor_call_review_task.py::TutorCallReviewTask._tried::notify": Row(
        "tutor_call", "smart", True,
        "the learner's call sent to the project runs its review on Smart in the Learning project's workroom "
        "(`project_slug`); a late try and a second send are the same run, and that it comes late stands in its turn event, "
        "which is never stored; no talk follows it (`talk_follows=False`): the same prefix on the short cache, no frame kept"),
    # -- notify itself: the project path of every run it starts ---------------------------------------------------
    "src/services/user_notification_service.py::UserNotificationService.notify::history_id": Row(
        "notify", "any", True, "a run delivered into a workroom reads the project session"),
    "src/services/user_notification_service.py::UserNotificationService.notify::write:append_background": Row(
        "notify", "any", True, "the background turn keeps the message as sent (`sent_text`) and its instant; "
        "when the talk may go on from it, `keep_warm` keeps its frame too"),
    "src/services/user_notification_service.py::UserNotificationService.notify_document_link::"
    "write:append_background": Row("document_link", "none", False, _NO_RUN),
    "src/services/user_notification_service.py::UserNotificationService.post_to_workroom::write:append_background": Row(
        "kept_text", "none", False, "a text a coach wrote earlier, posted by code as it stands; " + _NO_RUN),
    "src/services/project_session_target.py::ProjectSessionTarget.append_background::write:append_background_turn": Row(
        "notify", "any", True, "the forward of notify's background turn"),
    # -- the fold and the keep-alive re-send the stored frame: the owner turn's or a posted background run's --------
    "src/agents/project_fold_agent.py::ProjectFoldAgent._session::frame:get_request_frame": Row(
        "fold", "project_fold", True, "the fold's own call and each request of a pass send the stored frame: system, tools, "
        "schema, model and thinking unchanged, the same turns and one message of their own, and store no turn; "
        "their cache writes are short, as no talk follows them"),
    "src/agents/project_keepalive_agent.py::ProjectKeepaliveAgent._ping::frame:get_request_frame": Row(
        "keep_alive", "project_keepalive", True, "re-sends the stored frame up to the words of the turn it belongs to"),
    "src/services/project_session_service.py::ProjectSessionService.get_request_frame::frame:get_request_frame": Row(
        "frame", "none", True, "the forward the fold and the keep-alive read through"),
    "src/services/project_prefix_service.py::ProjectPrefixService._read::frame:get_prefix_frame": Row(
        "prefix", "smart", True, "the generation's stored prefix, reused while its key matches"),
    "src/adapters/firestore_project_store.py::FirestoreProjectStore.claim_prefix_frame::frame:get_prefix_frame": Row(
        "prefix", "smart", True, "a claim that lost reads the winner's prefix back"),
    # -- turns that are no model request ---------------------------------------------------------------------------
    "src/handlers/conversation_handler.py::ConversationHandler._save_unanswered_owner_message::"
    "write:append_unanswered_owner_turn": Row(
        "owner_turn_unanswered", "quick", False,
        "the reply was the fallback's; the owner's words are stored alone and the next request re-sends them"),
    "src/handlers/conversation_handler.py::ConversationHandler._store_member_turn::write:append_member_turn": Row(
        "member_turn", "none", False, _NO_RUN),
    "src/services/command_confirmation/skill_save.py::SkillSaveConfirmation._append_saved_pair::"
    "write:append_background": Row("skill_saved_note", "none", False, _NO_RUN),
    "src/services/long_turn_service.py::LongTurnService._append_project_pair::write:append_background_turn": Row(
        "late_pair", "none", False, "a failed, cancelled or lost long turn's note; " + _NO_RUN),
    "src/services/long_turn_service.py::LongTurnService.save_late_answer::write:_append_project_pair": Row(
        "late_pair", "none", False, "a failed, cancelled or lost long turn's note; " + _NO_RUN),
    # -- notify runs on Quick (no agent named) ---------------------------------------------------------------------
    "src/handlers/agent_worker_handler.py::AgentWorkerHandler._notify_failure::notify": Row(
        "document_failure", "quick", False, _QUICK),
    "src/handlers/agent_worker_handler.py::AgentWorkerHandler._notify_docx_failure::notify": Row(
        "docx_failure", "quick", False, _QUICK),
    "src/handlers/agent_worker_handler.py::AgentWorkerHandler._notify_errand_failure::notify": Row(
        "errand_failure", "quick", False, _QUICK),
    "src/handlers/conversation_handler.py::ConversationHandler.handle_command::notify": Row(
        "consolidate_command", "quick", False, _QUICK),
    "src/services/deep_research_delivery.py::deliver_deep_research::notify": Row(
        "deep_research_failure", "quick", False, _QUICK),
    "src/services/deep_research_notice_sender.py::DeepResearchNoticeSender.send::notify": Row(
        "deep_research_notice", "quick", False, _QUICK),
    "src/services/drive_sync_scheduler_service.py::DriveSyncSchedulerService._reconnect_notice::notify": Row(
        "drive_reconnect", "quick", False, _QUICK),
    "src/services/gmail_reconnect_flag.py::GmailReconnectFlag.flag::notify": Row(
        "gmail_reconnect", "quick", False, _QUICK),
    "src/services/integration_reconnect_service.py::IntegrationReconnectService._notice::notify": Row(
        "integration_reconnect", "quick", False, _QUICK),
    "src/services/language_preference_service.py::LanguagePreferenceService.set_preference::notify": Row(
        "language_change", "quick", False, _QUICK),
    "src/services/video_generation_polling_task.py::VideoGenerationPollingTask.__call__::notify": Row(
        "video_delivery", "quick", False, _QUICK),
}


def smart_run_kinds() -> List[str]:
    """The kinds of the rows whose agent is Smart and that are a run (not the prefix's own reads)."""
    return sorted({row.kind for row in RUN_KINDS.values() if row.agent == "smart" and row.kind != "prefix"})


class _Sites(ast.NodeVisitor):
    def __init__(self) -> None:
        self.stack: List[str] = []
        self.found: List[Tuple[str, str]] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_FunctionDef(self, node) -> None:
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def _add(self, site: str) -> None:
        self.found.append((".".join(self.stack), site))

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
        if name == "notify":
            self._add("notify")
        elif name in _WRITERS:
            self._add(f"write:{name}")
        elif name in _FRAME_READERS:
            self._add(f"frame:{name}")
        self.generic_visit(node)

    def visit_Dict(self, node: ast.Dict) -> None:
        if any(isinstance(k, ast.Name) and k.id == "HISTORY_SESSION_ID_KEY" for k in node.keys):
            self._add("history_id")
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if (isinstance(node.ctx, ast.Store) and isinstance(node.slice, ast.Name)
                and node.slice.id == "HISTORY_SESSION_ID_KEY"):
            self._add("history_id")
        self.generic_visit(node)


def _sites() -> Set[str]:
    keys: Set[str] = set()
    for path in sorted(SRC.rglob("*.py")):
        visitor = _Sites()
        visitor.visit(ast.parse(path.read_text(encoding="utf-8")))
        rel = path.relative_to(SRC.parent).as_posix()
        keys |= {f"{rel}::{where}::{site}" for where, site in visitor.found}
    return keys


@pytest.mark.slow
def test_every_site_that_reaches_a_project_session_is_classified():
    found = _sites()
    unclassified = sorted(found - set(RUN_KINDS))
    assert not unclassified, (
        "New paths into a project session: classify each in RUN_KINDS (does it send the generation's one prefix, or "
        "store its turn as it was sent?):\n" + "\n".join(unclassified))
    gone = sorted(set(RUN_KINDS) - found)
    assert not gone, "Rows whose site is gone: delete them\n" + "\n".join(gone)


def test_every_row_says_why_and_the_smart_kinds_are_the_ones_the_card_names():
    assert all(row.why.strip() and row.kind for row in RUN_KINDS.values())
    assert smart_run_kinds() == sorted(["owner_turn", "late_answer", "project_reminder", "external_task_delivery",
                                        "draft_event", "daily_email_review", "tutor_call", "voice_notes_wake"])
    assert {row.kind for row in RUN_KINDS.values() if row.agent in ("project_fold", "project_keepalive")} == {
        "fold", "keep_alive"}
