"""The production graph's two chat handlers are built from one `ChatServices`: every shared dependency is the same
object on the Slack and the Telegram `ConversationHandler`, and the per-platform inputs differ as declared (Slack alone
has the channel binding and the history source; each has its own platform's RichContentService, the one the
notification service delivers through)."""
from types import SimpleNamespace

import pytest

from src.composition.chat_services import ChatServices
from tests.support.prod_graph import ProdGraph, prod_graph  # noqa: F401  (the fixture)

pytestmark = pytest.mark.slow

# ChatServices field -> the ConversationHandler attribute that holds it (the overflow callback is checked apart)
SHARED = (
    "coordinator", "agent_factory", "consolidation_queue", "global_config", "audio_service", "_notification_service",
    "_localization", "_file_conversion_service", "_fallback_service", "_short_link_service", "_skill_service", "_skill_reader",
    "_memory_facts", "_fact_answers", "_drive_notes", "_long_turns", "_doc_delivery_service",
    "_geo_marks", "_device_sessions", "_facts_pin", "_external_tasks", "_task_send_buttons", "_guide_page_base",
    "_projects", "_project_folds", "_project_keepalive", "_project_commands", "_project_drafts", "_confirmations",
    "_owner_inbox", "_accounts",
)


async def test_both_handlers_share_every_bundle_dependency(prod_graph: ProdGraph):
    app = prod_graph.app
    slack = app.slack_adapter.conversation_handler
    telegram = app.telegram_adapter.conversation_handler

    assert len(SHARED) + 1 == len(ChatServices.__dataclass_fields__)
    for attr in SHARED:
        assert getattr(slack, attr) is getattr(telegram, attr), attr
    assert slack._overflow_callback == telegram._overflow_callback
    assert slack._notification_service is app.notification_service
    assert slack.agent_factory is app.agent_factory and slack.coordinator is app.coordinator
    assert app.external_tasks is not None and slack._external_tasks is app.external_tasks
    # the owner check of `$agent` on a binding with no binder: the graph's one account repository
    assert slack._accounts is app.account_repo
    # `$inbox` and the replies to a digest (VOICE_NOTES_RFC §9.6, §9.7): the owner inbox's one chat service, on both
    assert app.owner_inbox is not None and slack._owner_inbox is app.owner_inbox.chat
    assert app.projects.sessions is not None and slack._projects is app.projects.sessions
    # the fold's trigger scheduler (PROJECT_CHANNELS_RFC §5.5): the one of the Projects bundle, over the graph's queue
    assert app.projects.fold_scheduler is not None and slack._project_folds is app.projects.fold_scheduler
    assert app.projects.fold_scheduler._store is app.projects.store
    # `$project` (PROJECT_CHANNELS_RFC §5.6): built over the graph's own project store, sessions and fold scheduler, the
    # one channel binding service the Slack handler holds, and the notification state the notifier reads
    commands = slack._project_commands
    assert commands is not None and commands._store is app.projects.store
    assert commands._sessions is app.projects.sessions and commands._folds is app.projects.fold_scheduler
    assert commands._bindings is slack._channel_binding
    assert commands._notification_state is app.notification_service._state_repo


async def test_the_platform_inputs_differ_as_declared(prod_graph: ProdGraph):
    app = prod_graph.app
    slack = app.slack_adapter.conversation_handler
    telegram = app.telegram_adapter.conversation_handler
    notifier = app.notification_service

    assert slack._channel_binding is not None and slack._channel_history is not None
    assert telegram._channel_binding is None and telegram._channel_history is None
    assert slack._rich_content_service is notifier._platform_rich_content["slack"]
    assert telegram._rich_content_service is notifier._platform_rich_content["telegram"]
    assert slack._rich_content_service is not telegram._rich_content_service
    assert notifier._platform_media["slack"] is slack._rich_content_service._media_port
    assert notifier._platform_media["telegram"] is telegram._rich_content_service._media_port


async def test_both_handlers_answer_the_pin_commands_through_the_graphs_facts_pin(prod_graph: ProdGraph):
    """`$<digits>` and `$pin cancel` (CABINET_DEVICE_SESSIONS_RFC §7.9) reach the one facts PIN service of the graph,
    whose lock is the graph's account lock."""
    app = prod_graph.app
    for adapter in (app.slack_adapter, app.telegram_adapter):
        assert adapter.conversation_handler._facts_pin is app.facts_pin
    assert app.facts_pin._lock is app.account_lock


async def test_the_project_drafts_are_one_store_one_save_and_one_drafter_over_the_graphs_stores(prod_graph: ProdGraph):
    """Decision project_owner_texts_by_draft.md: one `ProjectTextService` over the Projects bundle's store and packages
    and the container's workspace, held by Smart (`propose_project_text`) and the fold runner (`owner_drafts`); one
    `ProjectDraftService` over the same draft store, dispatching `brief` and `rules` to it (and `create`, `bind`, `attach`, `detach`, `model` and `unbind` to the projects specialist's service), held by both chat handlers
    (`$project save`) and the Save button's handler in the one click service."""
    from src.domain.project_draft import ProjectDraftKind
    app = prod_graph.app
    texts = app.container.project_texts
    assert texts is not None
    assert texts._store is app.projects.store and texts._packages is app.projects.packages
    assert texts._workspace is app.container.workspace_service
    assert texts._workspace_store is app.container.workspace_store
    assert texts._security is app.container.shared_security_port
    assert app.coordinator.agents["smart_response_agent_u1"]._project_texts is texts
    assert app.worker_handler._tasks["project_fold"]._texts is texts
    slack, telegram = app.slack_adapter.conversation_handler, app.telegram_adapter.conversation_handler
    drafts = slack._project_drafts
    assert drafts is not None and telegram._project_drafts is drafts
    assert drafts._drafts is texts._drafts
    # Slice S1 (alek-ops design project_conversational_management.md): the projects specialist's service applies the
    # `create` and `bind` kinds over the same draft store and writes through the chat handlers' one `$project` service;
    # Smart (its offer) and the projects agent hold that same service.
    manager = app.container.project_management
    assert manager is not None and app.agent_factory.project_management is manager
    assert manager._drafts is texts._drafts
    assert manager._commands is slack._project_commands and telegram._project_commands is manager._commands
    assert app.coordinator.agents["smart_response_agent_u1"]._project_management is manager
    assert app.coordinator.agents["projects_agent_u1"]._service is manager
    # S2-S5: the project channel's changes (attach, detach, model, unbind) are applied by the same service, and so are a
    # rename (ENGINEERING.md § 8 "Names") and a mode proposal (RFC D19). The three kinds of a change of subprojects
    # (open, restructure, close one) have one applier, the structure service, over the same store and draft store and
    # writing through the same manager; the projects agent holds that same service for its structure tools.
    structure = app.container.project_structure
    assert structure is not None and structure._manager is manager
    assert structure._store is app.projects.store and structure._drafts is texts._drafts
    # The save writes the record only and the next fold writes the files (owner decision 2026-12-07): the structure
    # service holds no workspace writer, only the store it reads the live files from when it plans the moves.
    assert not hasattr(structure, "_workspace")
    assert structure._workspace_store is app.container.workspace_store
    assert app.coordinator.agents["projects_agent_u1"]._structure is structure
    assert drafts._appliers == {ProjectDraftKind.BRIEF: texts, ProjectDraftKind.RULES: texts,
                                ProjectDraftKind.CREATE: manager, ProjectDraftKind.BIND: manager,
                                ProjectDraftKind.ATTACH: manager, ProjectDraftKind.DETACH: manager,
                                ProjectDraftKind.MODEL: manager, ProjectDraftKind.UNBIND: manager,
                                ProjectDraftKind.ARCHIVE: manager, ProjectDraftKind.RENAME: manager,
                                ProjectDraftKind.MODE: manager, ProjectDraftKind.SUBPROJECT: structure,
                                ProjectDraftKind.RESTRUCTURE: structure, ProjectDraftKind.CLOSE_SUBPROJECT: structure}
    assert set(drafts._appliers) == set(ProjectDraftKind)          # every kind a draft can carry has its applier
    save = app.worker_handler._interactive_choice._handlers["project_draft_save"]
    assert save._drafts is drafts and save._store is app.projects.store
    assert slack._task_send_buttons is app.worker_handler._interactive_choice._interactive


async def test_the_project_commands_lifecycle_is_learnings_releasing_the_graphs_tutor_binding(prod_graph: ProdGraph,
                                                                                               monkeypatch):
    # Hook 5 (P8): the `$project` service's lifecycle is Learning's part over the Projects bundle's one tutor binding: a
    # close releases it for that project, a create or a reopen does not. The no-op default releases nothing.
    from src.domain.coaching_hooks import LifecycleEvent
    app = prod_graph.app
    commands = app.slack_adapter.conversation_handler._project_commands
    binding = app.projects.tutor_binding
    assert commands is not None and binding is not None
    released = []

    async def release(user_id, slug):
        released.append((user_id, slug))
        return True
    monkeypatch.setattr(binding, "release", release)

    project = SimpleNamespace(user_id="u-life", slug="garden-shed", template="goal")   # hook 5 takes the project (P8)
    await commands._lifecycle(LifecycleEvent.CREATED, project)
    await commands._lifecycle(LifecycleEvent.REOPENED, project)
    assert released == []
    await commands._lifecycle(LifecycleEvent.CLOSED, project)
    assert released == [("u-life", "garden-shed")]
