"""The production graph wires an owner's button press from the Slack route to the question's answer path (Facts S4 · T8g, T5d).

Each check reads the attribute that holds the value in the object production uses, on the graph built over the deploy's
sealed environment: the route queues on the main task queue with the app's signing secret, and the worker's choice
service resolves users with the same identity service the chat adapter uses, hands `fact_question` choices to the one
answer service the memory review closes questions through, and re-renders through the one interactive-message router.
Its second kind, `external_task_send` (the Send button), is pinned in test_application_graph_task_send_button.py; its
third, `project_draft_save` (a project draft's Save button), and its fourth, `confirm_command` (the confirm button of a
command confirmed by code), here."""
import pytest

from src.domain.confirm_command import CONFIRM_COMMAND_KIND
from src.domain.external_task_receipt import EXTERNAL_TASK_SEND_KIND
from src.domain.fact_review_question import FACT_QUESTION_KIND
from src.domain.owner_inbox_digest import OWNER_INBOX_KIND, OWNER_INBOX_PICK_KIND
from src.domain.project_draft_receipt import PROJECT_DRAFT_SAVE_KIND
from src.services.confirm_command_choice import ConfirmCommandChoice
from src.services.fact_answer_service import FactAnswerService
from src.services.interactive_choice_service import InteractiveChoiceService
from src.services.project_draft_save_choice import ProjectDraftSaveChoice
from tests.support.prod_graph import ProdGraph, prod_graph  # noqa: F401  (the fixture)


@pytest.mark.slow
async def test_the_worker_has_the_choice_service_with_the_graphs_identity_router_and_answer_service(prod_graph: ProdGraph):
    app = prod_graph.app
    service = app.worker_handler._interactive_choice
    review = app.worker_handler._fact_review

    assert isinstance(service, InteractiveChoiceService)
    assert service._iam is app.slack_adapter.iam_service
    # the fifth and sixth kinds, the owner inbox's digest buttons and its picker's OK (VOICE_NOTES_RFC §9.6, §9.7), are
    # pinned in test_the_worker_has_the_owner_inbox_handlers_over_the_graphs_one_decisions_seam below
    assert list(service._handlers) == [FACT_QUESTION_KIND, EXTERNAL_TASK_SEND_KIND, PROJECT_DRAFT_SAVE_KIND,
                                       CONFIRM_COMMAND_KIND, OWNER_INBOX_KIND, OWNER_INBOX_PICK_KIND]
    assert isinstance(service._handlers[FACT_QUESTION_KIND], FactAnswerService)
    assert service._handlers[FACT_QUESTION_KIND] is review._answer_service
    assert service._interactive is review._interactive
    # the third kind, the Save button of a project draft (decision project_owner_texts_by_draft.md): the one save the
    # chat handlers' `$project save` runs, over the graph's project store
    save = service._handlers[PROJECT_DRAFT_SAVE_KIND]
    assert isinstance(save, ProjectDraftSaveChoice) and save.kind == PROJECT_DRAFT_SAVE_KIND
    assert save._drafts is not None and save._drafts is app.slack_adapter.conversation_handler._project_drafts
    assert save._store is app.projects.store
    # the fourth kind, the confirm button of a command confirmed by code (decision confirm_command_button.md): it answers
    # from the one registry the chat handlers' typed commands use, and the handlers post it through this service's router
    confirm = service._handlers[CONFIRM_COMMAND_KIND]
    assert isinstance(confirm, ConfirmCommandChoice) and confirm.kind == CONFIRM_COMMAND_KIND
    typed = app.slack_adapter.conversation_handler._confirmations
    assert typed and typed is app.telegram_adapter.conversation_handler._confirmations
    assert confirm._confirmations.keys() == typed.keys()
    assert all(confirm._confirmations[family] is answer for family, answer in typed.items())
    assert app.slack_adapter.conversation_handler._confirm_buttons is service._interactive


@pytest.mark.slow
async def test_the_slack_route_queues_on_the_main_task_queue_and_checks_the_apps_signing_secret(prod_graph: ProdGraph):
    app = prod_graph.app
    route = app.slack_adapter._interactivity

    assert route._queue is app.agent_task_queue and route._queue is not None
    assert route._secret == prod_graph.offline.env["SLACK_SIGNING_SECRET"] != ""
    assert route._secret == app.slack_adapter.slack_signing_secret


@pytest.mark.slow
async def test_the_worker_has_the_owner_inbox_handlers_over_the_graphs_one_decisions_seam(prod_graph: ProdGraph):
    from src.domain.owner_inbox_digest import OWNER_INBOX_KIND, OWNER_INBOX_PICK_KIND
    from src.services.owner_inbox_choice import OwnerInboxChoice
    from src.services.owner_inbox_pick_choice import OwnerInboxPickChoice
    app = prod_graph.app
    inbox = app.owner_inbox
    handlers = app.worker_handler._interactive_choice._handlers

    assert inbox is not None and inbox.decisions is not None and inbox.chat is not None
    press, pick = handlers[OWNER_INBOX_KIND], handlers[OWNER_INBOX_PICK_KIND]
    assert isinstance(press, OwnerInboxChoice) and isinstance(pick, OwnerInboxPickChoice)
    assert press._decisions is inbox.decisions and inbox.chat._decisions is inbox.decisions
    assert pick._chat is inbox.chat and tuple(inbox.choices) == (press, pick)
    # the chat turn of both platforms gets the same chat service, and the process runner the digest's delivery
    assert app.slack_adapter.conversation_handler._owner_inbox is inbox.chat
    assert app.telegram_adapter.conversation_handler._owner_inbox is inbox.chat
    assert inbox.deliver_run == inbox.digests.deliver_run
