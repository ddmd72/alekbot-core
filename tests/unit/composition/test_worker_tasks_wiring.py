"""The production graph's `execute_reminder` runner holds the graph's own objects (S5b; the P9 net does not see a wrong
object of the right type)."""
import pytest

from src.services.billing_daily_summary_task import BillingDailySummaryTask
from src.services.coaching.day_tick_task import DayTickTask
from src.services.coaching.reminder_gate import ReminderGate
from src.services.daily_email_review_task import DailyEmailReviewTask
from src.services.deep_research_failed_task import DeepResearchFailedTask
from src.services.execute_reminder_task import ExecuteReminderTask
from src.services.gmail_reconnect_flag import GmailReconnectFlag
from src.services.start_daily_email_review_task import StartDailyEmailReviewTask
from tests.support import worker_triggers as wt
from src.services.video_generation_delivery import deliver_video
from src.services.video_generation_polling_task import VideoGenerationPollingTask
from tests.support.prod_graph import ProdGraph, prod_graph  # noqa: F401  (the fixture)

pytestmark = pytest.mark.slow


async def test_the_reminder_runner_is_built_from_the_graphs_note_store_users_agents_and_notifier(prod_graph: ProdGraph):
    app = prod_graph.app
    runner = app.worker_handler._tasks["execute_reminder"]

    assert type(runner) is ExecuteReminderTask
    assert runner._notes_port is app.container.notes_adapter
    assert runner._notes_port is app.worker_handler._reminders_service._notes_port
    assert runner._user_repo is app.user_repo
    assert runner._ensure_agents == app.agent_factory.ensure_agents_for_user
    assert runner._notification is app.notification_service
    assert runner._effective_config == app.container.config_service.effective_for    # S4: the graph's one resolver
    # COACHING_PLATFORM_RFC §5.4.7 (P13): hook 4 is the kernel's reminders gate, built over the graph's project store,
    # users and the engine's store and registry (the ones the day tick holds); dark, no type is registered, so it
    # answers RUN for every fire before any read, as the P3 no-op default did.
    gate = runner._reminder_fire.__self__
    tick = app.worker_handler._tasks["coaching_day_tick"]
    assert runner._reminder_fire.__func__ is ReminderGate.decide and type(gate) is ReminderGate
    assert type(tick) is DayTickTask and gate._users is app.user_repo
    assert gate._projects is tick._projects and gate._projects is not None
    assert gate._store is tick._store and gate._registry is tick._registry and not gate._registry.descriptors()
    assert vars(runner).keys() == {"_notes_port", "_user_repo", "_effective_config", "_ensure_agents", "_notification",
                                  "_reminder_fire"}


async def test_the_static_reading_of_the_registry_is_the_production_handlers_registry(prod_graph: ProdGraph):
    """`worker_triggers` reads the task types and runner classes from source; this ties that reading to the built graph,
    so a runner registered another way (or a class the reader names wrongly) fails here."""
    handler = prod_graph.app.worker_handler
    composed = wt.composed_runners()

    assert handler.task_types() == wt.dispatch_branches()
    for task_type, runners in composed.items():
        assert type(handler._tasks[task_type]).__name__ in {r.cls for r in runners}, task_type
    assert set(handler._tasks) - set(wt.registry_in_source(wt.WORKER_HANDLER.read_text())) == set(composed)


async def test_the_video_runner_is_built_from_the_graphs_registry_dispatcher_storage_quota_and_link_services(
        prod_graph: ProdGraph):
    app = prod_graph.app
    runner = app.worker_handler._tasks["video_generation_polling"]

    assert type(runner) is VideoGenerationPollingTask
    assert runner._video_registry is app.agent_factory.video_registry and runner._video_registry is not None
    assert runner._task_dispatch is app.task_dispatch and runner._task_dispatch is not None
    assert runner._ensure_agents == app.agent_factory.ensure_agents_for_user
    assert runner._notification is app.notification_service
    assert runner._media_storage is app.media_storage
    assert runner._quota_service is app.quota_service
    assert runner._link_service is app.agent_worker_handler._link_service
    assert runner._short_link_service is app.short_link_service
    assert runner._deliver_video is deliver_video


async def test_the_deep_research_failure_runner_is_built_from_the_graphs_agents_notifier_and_ops_sink(
        prod_graph: ProdGraph):
    app = prod_graph.app
    failed = app.worker_handler._tasks["deep_research_failed"]

    assert type(failed) is DeepResearchFailedTask
    assert failed._ensure_agents == app.agent_factory.ensure_agents_for_user
    assert failed._notice_sender._notification is app.notification_service
    assert failed._notice_sender._empty_answer_reporter._alert_sink is app.alert_sink and app.alert_sink is not None


async def test_the_review_runners_are_built_from_the_graphs_review_service_queue_marks_users_agents_notifier_and_flag(
        prod_graph: ProdGraph):
    app = prod_graph.app
    handler = app.worker_handler
    fan_out = handler._tasks["start_daily_email_review"]
    review = handler._tasks["daily_email_review"]
    flag = handler._gmail_reconnect_flag

    assert type(fan_out) is StartDailyEmailReviewTask
    assert fan_out._email_review is app.container.email_review_service and fan_out._email_review is not None
    assert fan_out._task_dispatch is handler._task_dispatch and fan_out._task_dispatch is not None
    assert fan_out._user_repo is app.user_repo
    assert fan_out._marks is not None
    assert type(review) is DailyEmailReviewTask
    assert review._email_review is app.container.email_review_service
    assert review._ensure_agents == app.agent_factory.ensure_agents_for_user
    assert review._notification is app.notification_service
    assert review._empty_answer_reporter._alert_sink is app.alert_sink and app.alert_sink is not None
    assert review._empty_answer_reporter is handler._tasks["deep_research_failed"]._notice_sender._empty_answer_reporter
    assert type(flag) is GmailReconnectFlag and review._gmail_reconnect_flag is flag
    assert flag._oauth_credentials is app.container.oauth_credentials and flag._oauth_credentials is not None
    assert flag._mail_connector is app.container.connectors.get("gmail")
    assert flag._notification is app.notification_service
    assert flag._ensure_agents == app.agent_factory.ensure_agents_for_user


async def test_the_billing_runner_is_built_from_the_graphs_ops_sink_account_store_and_users(prod_graph: ProdGraph):
    app = prod_graph.app
    runner = app.worker_handler._tasks["billing_daily_summary"]

    assert type(runner) is BillingDailySummaryTask
    assert runner._billing_webhook is app.alert_sink and runner._billing_webhook is not None
    assert runner._account_repo is app.account_repo
    assert runner._user_repo is app.user_repo


async def test_the_review_runner_reads_the_language_from_the_graphs_resolver_and_default(prod_graph: ProdGraph):
    app = prod_graph.app
    review = app.worker_handler._tasks["daily_email_review"]

    assert type(review) is DailyEmailReviewTask
    assert review._language is app.language_service and review._language is not None
    assert review._system_default is app.language_service.system_default
