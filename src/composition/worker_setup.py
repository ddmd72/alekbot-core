"""Composition helper: the `/worker` task runners that live outside `WorkerHandler` (composition-root assessment §3 B).

`build_application_graph` passes the returned registry to `WorkerHandler(tasks=...)`, which merges it over the tasks it
still serves itself and refuses a key it already has. Each runner owns only its own dependencies; a feature whose
dependency is absent gets a `DisabledTask` answering the refusal the task gave before it left the handler.

What a missing dependency means, per parameter of `build_worker_tasks`: `geo_mark_turn` is the platform's runner of a
queued `$geo` question (the Slack adapter's entry); None: the task answers 501. `external_tasks` None (no task queue):
the three external task types answer 501; `workspace` None: a delivered result gets no workspace copy. `memory_inbox`
None (no task queue) or `account_repo` None: the three memory inbox task types answer 501. `owner_inbox` None (no task
queue): the three owner inbox task types answer 501. `project_fold` None (no workspace): the fold answers 501.
`project_store` or `draft_event_marks` None: the turn after a project draft's save answers 501. `project_keepalive` None
(no task queue): the cache ping answers 501. `project_store` or `workspace_store` None: the tutor call review and
the reading of a course's call before it answer 501. `call_reader`
(`coaching_checker_setup.build_call_reader`) None: that reading only queues the review; `call_bricks_reader` is what reads the bricks
of a call of the intake beside it. `geoip_download` (the
MaxMind download, `geoip_setup`) or `media_storage` None: `geoip_refresh` answers 501. `coaching` None: the coaching day tick
and the day task answer 501 and every reminder fire runs (the default gate); with it (`coaching_engine_setup`, dark while
no coaching type is registered), the reminders gate, and with `task_dispatch` and `project_store` too, the day tick
(enqueuing each day under the REMINDER kind's dispatch deadline: the day message is a reminder-kind run) and the day
task. `coaching` or `plan_checker` (`coaching_checker_setup`) or `project_store` None: the plan check answers 501. The plan
run (COACHING_PLATFORM_RFC §5.4.8) is built with the day task, both over the engine's `plan_runs`, which it has whenever there
is a task queue; so is the giving of a text a closed sitting keeps (§5.4.9), which posts through `notification_service`, over
its `kept_texts`. The reading of a talk after its fold (§5.7, hook 10) writes by the fold's own writer (`project_fold`) and asks
the model through `talk_reader`; either None, or no task queue: it answers 501. What was kept to be read is looked after by the
day tick all the same, over the same keeper (`talk_read_setup.build_talk_reads`). `policy_of` (`ProjectPackages.policy`) is what the plan check and the call review ask
for their execution setting; not given: both are on the project's own.
"""
from typing import Any, Awaitable, Callable, Dict, Mapping, Optional, Tuple

from ..domain.coaching_hooks import run_every_reminder
from ..domain.worker_task import WorkerTask
from ..domain.notification_kind import NotificationKind
from ..domain.project_policy import PolicyOf, default_policy
from ..infrastructure.notification_sla import dispatch_deadline_s
from ..infrastructure.project_flags import talk_read_enabled
from ..ports.account_repository import AccountRepository
from ..ports.agent_note_port import AgentNotePort
from ..ports.alert_sink import AlertSinkPort
from ..ports.dedup_store import DedupStore
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.billing_daily_summary_task import BillingDailySummaryTask
from ..services.background_empty_answer_reporter import BackgroundEmptyAnswerReporter
from ..services.daily_email_review_task import DailyEmailReviewTask
from ..services.deep_research_failed_task import DeepResearchFailedTask
from ..services.deep_research_notice_sender import DeepResearchNoticeSender
from ..services.disabled_task import DisabledTask
from ..domain.language import LanguageCode
from ..ports.language_service_port import LanguageServicePort
from ..services.email_review_service import EmailReviewService
from ..services.execute_reminder_task import ExecuteReminderTask
from ..services.external_task_delivery_task import ExternalTaskDeliveryTask
from ..services.external_task_service import ExternalTaskService
from ..services.external_task_timer_task import ExternalTaskTimerTask
from ..services.external_task_wake_task import ExternalTaskWakeTask
from ..services.geo_database_refresh_task import GeoDatabaseRefreshTask
from ..services.geo_mark_turn_task import GeoMarkTurnTask
from ..services.memory_inbox_final_task import MemoryInboxFinalTask
from ..services.memory_inbox_sweep_task import MemoryInboxSweepTask
from ..services.memory_inbox_triage_task import MemoryInboxTriageTask
from ..services.gmail_reconnect_flag import GmailReconnectFlag
from ..services.project_draft_event_task import ProjectDraftEventTask
from ..services.project_fold_task import ProjectFoldTask
from ..services.project_keepalive_task import ProjectKeepaliveTask
from ..services.owner_inbox_worker_tasks import OwnerInboxPrepareTask, OwnerInboxProcessTask, OwnerInboxTickTask
from ..services.provider_registry import ProviderRegistry
from ..services.start_daily_email_review_task import StartDailyEmailReviewTask
from ..services.task_dispatch_service import TaskDispatchService
from ..services.coaching.day_task import DayTask
from ..services.coaching.day_tick_task import DayTickTask
from ..services.coaching.plan_check_task import PlanChecker, PlanCheckTask
from ..services.coaching.kept_text_task import KeptTextTask
from ..services.coaching.plan_run_task import PlanRunTask
from ..services.coaching.talk_read_task import AskModel, TalkReadTask
from ..services.coaching_types.learning.call_bricks import AskBricks
from ..services.coaching_types.learning.call_read_task import AskMarks, CallReadTask
from ..services.coaching_types.learning.tutor_call_review_task import TutorCallReviewTask
from ..services.user_notification_service import UserNotificationService
from ..services.video_generation_delivery import deliver_video
from ..services.video_generation_polling_task import VideoGenerationPollingTask
from ..services.workspace_service import WorkspaceService
from ..domain.config_resolution import EffectiveFor
from .coaching_engine_setup import CoachingEngine
from .memory_inbox_setup import MemoryInbox
from .owner_inbox_setup import OwnerInbox
from .project_fold_setup import ProjectFold
from .project_keepalive_setup import ProjectKeepalive
from .talk_read_setup import build_talk_reads
from .tutor_call_setup import build_call_bricks, build_course_calls


def build_worker_tasks(*, notes_port: Optional[AgentNotePort], user_repo: UserRepository,
                       ensure_agents: Callable[[str], Awaitable[Any]],
                       notification_service: UserNotificationService,
                       alert_sink: Optional[AlertSinkPort], task_dispatch: Optional[TaskDispatchService],
                       video_registry: Optional[ProviderRegistry], quota_service: Optional[Any],
                       media_storage: Optional[Any], link_service: Optional[Any], short_link_service: Optional[Any],
                       email_review: Optional[EmailReviewService], daily_review_marks: Optional[DedupStore],
                       gmail_reconnect_flag: GmailReconnectFlag,
                       language_service: LanguageServicePort, system_default_language: LanguageCode,
                       account_repo: Optional[AccountRepository],
                       geo_mark_turn: Optional[Callable[[dict, dict], Awaitable[Tuple[dict, int]]]] = None,
                       external_tasks: Optional[ExternalTaskService] = None, workspace: Optional[WorkspaceService] = None,
                       memory_inbox: Optional[MemoryInbox] = None, effective_config: Optional[EffectiveFor] = None,
                       project_fold: Optional[ProjectFold] = None, project_store: Optional[ProjectStorePort] = None,
                       draft_event_marks: Optional[DedupStore] = None, project_keepalive: Optional[ProjectKeepalive] = None,
                       workspace_store: Optional[WorkspaceStorePort] = None, owner_inbox: Optional[OwnerInbox] = None, plan_checker: Optional[PlanChecker] = None,
                       geoip_download: Optional[Callable[[], Awaitable[bytes]]] = None, coaching: Optional[CoachingEngine] = None, talk_reader: Optional[AskModel] = None, call_reader: Optional[AskMarks] = None, call_bricks_reader: Optional[AskBricks] = None, policy_of: PolicyOf = default_policy) -> Mapping[str, WorkerTask]:
    """Task type -> runner for every task served outside `WorkerHandler` (what a None dependency means: module docstring)."""
    tasks: Dict[str, WorkerTask] = {}
    empty_answer_reporter = BackgroundEmptyAnswerReporter(alert_sink=alert_sink)
    if notes_port is None:
        tasks["execute_reminder"] = DisabledTask("execute_reminder: notes_port not configured", 501, {"error": "notes_port not configured"})
    else:
        tasks["execute_reminder"] = ExecuteReminderTask(
            notes_port=notes_port, user_repo=user_repo, ensure_agents=ensure_agents, notification_service=notification_service, effective_config=effective_config,
            reminder_fire=coaching.gate if coaching is not None else run_every_reminder)
    talks = build_talk_reads(coaching, project_store, project_fold, talk_reader)
    if coaching is None or task_dispatch is None or project_store is None or coaching.plan_runs is None or coaching.kept_texts is None:
        tasks["coaching_day_tick"] = DisabledTask("coaching_day_tick: not configured", 501, {"error": "not configured"})
        tasks["coaching_day"] = DisabledTask("coaching_day: not configured", 501, {"error": "not configured"})
        tasks["coaching_plan_run"] = DisabledTask("coaching_plan_run: not configured", 501, {"error": "not configured"})
        tasks["coaching_kept_text"] = DisabledTask("coaching_kept_text: not configured", 501, {"error": "not configured"})
    else:
        programme = (user_repo, project_store, coaching.store, coaching.registry)
        tasks["coaching_day_tick"] = DayTickTask(*programme, task_dispatch, coaching.deadline_seconds, kept_texts=coaching.kept_texts, talks=talks.keeper)
        tasks["coaching_day"] = DayTask(*programme, coaching.reader, coaching.settle, coaching.mirror, notification_service.notify, ensure_agents, plan_first=coaching.plan_runs.before_day)
        tasks["coaching_plan_run"] = PlanRunTask(*programme, coaching.plan_runs, notification_service.notify, ensure_agents)
        tasks["coaching_kept_text"] = KeptTextTask(*programme, coaching.kept_texts, notification_service.post_to_workroom)
    if coaching is None or plan_checker is None or project_store is None:
        tasks["coaching_plan_check"] = DisabledTask("coaching_plan_check: not configured", 501, {"error": "not configured"})
    else:
        tasks["coaching_plan_check"] = PlanCheckTask(user_repo, project_store, coaching.store, coaching.registry, coaching.reader, plan_checker, on_findings=coaching.plan_runs.start if coaching.plan_runs else None, policy_of=policy_of)
    if talks.calls is None:
        tasks["coaching_talk_read"] = DisabledTask("coaching_talk_read: not configured", 501, {"error": "not configured"})
    else:
        tasks["coaching_talk_read"] = TalkReadTask(user_repo, project_store, coaching.store, coaching.registry, coaching.programmes.read, coaching.folds, talks.calls, coaching.talk_reads, talks.keeper, talk_read_enabled)
    if video_registry is None or task_dispatch is None:
        tasks["video_generation_polling"] = DisabledTask("video_generation_polling: video_registry or task_dispatch not configured", 500, {"error": "video_generation not configured"})
    else:
        tasks["video_generation_polling"] = VideoGenerationPollingTask(
            video_registry=video_registry, task_dispatch=task_dispatch, ensure_agents=ensure_agents,
            notification_service=notification_service, media_storage=media_storage, quota_service=quota_service,
            link_service=link_service, short_link_service=short_link_service, deliver_video=deliver_video)
    notice_sender = DeepResearchNoticeSender(
        notification_service=notification_service, empty_answer_reporter=empty_answer_reporter)
    tasks["deep_research_failed"] = DeepResearchFailedTask(ensure_agents=ensure_agents, notice_sender=notice_sender)
    if email_review is None or task_dispatch is None:
        tasks["start_daily_email_review"] = DisabledTask(
            "start_daily_email_review: required services not configured", 501, {"error": "services not configured"})
    else:
        tasks["start_daily_email_review"] = StartDailyEmailReviewTask(
            email_review=email_review, task_dispatch=task_dispatch, user_repo=user_repo, marks=daily_review_marks,
            deadline_seconds=dispatch_deadline_s(NotificationKind.DAILY_DIGEST))
    if email_review is None:
        tasks["daily_email_review"] = DisabledTask(
            "daily_email_review: email_review_service not configured", 501,
            {"error": "email_review_service not configured"})
    else:
        tasks["daily_email_review"] = DailyEmailReviewTask(
            email_review=email_review, ensure_agents=ensure_agents, notification_service=notification_service,
            gmail_reconnect_flag=gmail_reconnect_flag, empty_answer_reporter=empty_answer_reporter,
            language_service=language_service, system_default_language=system_default_language)
    if alert_sink is None:
        tasks["billing_daily_summary"] = DisabledTask(
            "billing_daily_summary: billing_webhook not configured", 501, {"error": "billing_webhook not configured"})
    elif account_repo is None:
        tasks["billing_daily_summary"] = DisabledTask(
            "billing_daily_summary: account_repo not configured", 501, {"error": "account_repo not configured"})
    else:
        tasks["billing_daily_summary"] = BillingDailySummaryTask(
            billing_webhook=alert_sink, account_repo=account_repo, user_repo=user_repo)
    tasks["geo_mark_turn"] = GeoMarkTurnTask(run_turn=geo_mark_turn)
    if geoip_download is None or media_storage is None:
        tasks["geoip_refresh"] = DisabledTask("geoip_refresh: MaxMind or the media bucket not configured", 501, {"error": "geoip refresh not configured"})
    else:
        tasks["geoip_refresh"] = GeoDatabaseRefreshTask(download=geoip_download, storage=media_storage)
    if external_tasks is None:
        refusal = {"error": "external tasks not configured"}
        tasks["external_task_timer"] = DisabledTask("external_task_timer: external task queue not configured", 501, refusal)
        tasks["external_task_deliver"] = DisabledTask("external_task_deliver: external task queue not configured", 501, refusal)
        tasks["external_task_wake"] = DisabledTask("external_task_wake: external task queue not configured", 501, refusal)
    else:
        tasks["external_task_timer"] = ExternalTaskTimerTask(external_tasks=external_tasks)
        tasks["external_task_deliver"] = ExternalTaskDeliveryTask(
            external_tasks=external_tasks, workspace=workspace, notification_service=notification_service,
            ensure_agents=ensure_agents, empty_answer_reporter=empty_answer_reporter)
        tasks["external_task_wake"] = ExternalTaskWakeTask(
            external_tasks=external_tasks, notification_service=notification_service)
    if memory_inbox is None or account_repo is None:
        refusal = {"error": "memory inbox not configured"}
        tasks["memory_inbox_triage"] = DisabledTask("memory_inbox_triage: memory inbox not configured", 501, refusal)
        tasks["memory_inbox_final"] = DisabledTask("memory_inbox_final: memory inbox not configured", 501, refusal)
        tasks["memory_inbox_sweep"] = DisabledTask("memory_inbox_sweep: memory inbox not configured", 501, refusal)
    else:
        inbox: Dict[str, Any] = dict(store=memory_inbox.store, task_queue=memory_inbox.task_queue, user_repo=user_repo, owner_zones=memory_inbox.owner_zones)
        tasks["memory_inbox_triage"] = MemoryInboxTriageTask(
            **inbox, triage_pass=memory_inbox.triage_pass, lease=memory_inbox.lease, languages=memory_inbox.languages,
            notifications=notification_service, run_timeout_s=memory_inbox.run_timeout_s)
        tasks["memory_inbox_final"] = MemoryInboxFinalTask(
            **inbox, final_pass=memory_inbox.final_pass, lease=memory_inbox.lease, profile_step=memory_inbox.profile_step, run_timeout_s=memory_inbox.run_timeout_s)
        tasks["memory_inbox_sweep"] = MemoryInboxSweepTask(**inbox)
    if owner_inbox is None:
        refusal = {"error": "owner inbox not configured"}
        tasks["owner_inbox_prepare"] = DisabledTask("owner_inbox_prepare: not configured", 501, refusal)
        tasks["owner_inbox_process"] = DisabledTask("owner_inbox_process: not configured", 501, refusal)
        tasks["owner_inbox_tick"] = DisabledTask("owner_inbox_tick: not configured", 501, refusal)
    else:
        tasks["owner_inbox_prepare"] = OwnerInboxPrepareTask(service=owner_inbox.service)
        tasks["owner_inbox_process"] = OwnerInboxProcessTask(service=owner_inbox.service)
        tasks["owner_inbox_tick"] = OwnerInboxTickTask(service=owner_inbox.service)
    if project_fold is None:
        tasks["project_fold"] = DisabledTask(
            "project_fold: workspace not configured", 501, {"error": "workspace not configured"})
    else:
        tasks["project_fold"] = ProjectFoldTask(
            store=project_fold.store, files=project_fold.files, packages=project_fold.packages,
            run_fold=project_fold.run_fold, user_repo=user_repo, notifications=notification_service,
            agent_budget_s=project_fold.agent_budget_s, side=project_fold.side,
            alert_sink=alert_sink)
    if project_store is None or draft_event_marks is None:
        tasks["project_draft_event"] = DisabledTask(
            "project_draft_event: projects not configured", 501, {"error": "projects not configured"})
    else:
        tasks["project_draft_event"] = ProjectDraftEventTask(
            marks=draft_event_marks, users=user_repo, notification_service=notification_service,
            ensure_agents=ensure_agents, empty_answer_reporter=empty_answer_reporter)
    if project_keepalive is None:
        tasks["project_keepalive"] = DisabledTask("project_keepalive: projects not configured", 501, {"error": "projects not configured"})
    else:
        tasks["project_keepalive"] = ProjectKeepaliveTask(
            store=project_keepalive.store, users=user_repo, long_turns=project_keepalive.long_turns,
            scheduler=project_keepalive.scheduler, run_ping=project_keepalive.run_ping)
    if project_store is None or workspace_store is None:
        tasks["tutor_call_review"] = DisabledTask("tutor_call_review: projects or workspace not configured", 501, {"error": "projects not configured"})
        tasks["coaching_call_read"] = DisabledTask("coaching_call_read: projects or workspace not configured", 501, {"error": "projects not configured"})
    else:
        calls = build_course_calls(coaching, task_dispatch, call_reader, build_call_bricks(coaching, project_store, project_fold, call_bricks_reader))
        tasks["coaching_call_read"] = CallReadTask(users=user_repo, projects=project_store, workspace=workspace_store, reads=calls.reads, queue_review=calls.queue_review, queue_read=calls.queue_read, course_cutoff=calls.cutoff, call_record=calls.record)
        tasks["tutor_call_review"] = TutorCallReviewTask(users=user_repo, projects=project_store, workspace=workspace_store, notification_service=notification_service, ensure_agents=ensure_agents, course_cutoff=calls.cutoff, call_record=calls.record, again=calls.again, recount=calls.recount, policy_of=policy_of)
    return tasks
