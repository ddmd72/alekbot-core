"""
The drive indexer's model wiring (docs/10_rfcs/USER_DRIVE_INDEXING_RFC.md §24.2, §24.9; D7, D12).

Builds, for `indexer_main.py` only: a ProviderRegistry with Claude and OpenAI (the primaries a user's configuration may
pick) and Gemini (the drive agents' fallback, D7 rev 3.17), an AgentContextBuilder over it with a process-local breaker, the
Firestore prompt builder, the quota service that bills each call to the user's account, and the runners: the reader
and the triage, and Search v2's profiler and passage hints (§25.4.4), all over one context builder (one breaker per
provider), one prompt builder and one quota service (`build_drive_models`). The extractor registry is
`{PARSER: parser, READER: reader runner}` (EXTRACTOR_CHAINS ids); the reader cuts PDFs with the same sandboxed
parser. `indexer_main.py` wires all four into DriveIndexingService (Search v2 P5); `build_drive_model_extractors`
keeps the v1 shape (extractors, triage) for the callers that need only those. `build_drive_transcription` builds the
transcript stage and `build_drive_mirror` the transcript mirror's step with its localization (both only with the kill
switch on; the mirror's ledger is the caller's, built whatever the switch).

Deliberately absent: prompt caching (the prompts are below the providers' minimum cacheable size), the alerting
proxy (a scan the provider refuses is a per-file outcome, not a Slack alert), the prompt-content store (verbatim
scans stay out of BigQuery, §24.2), and Logfire. A provider without a key is not registered: a user whose
configuration names it gets a model outage (logged ERROR), parsing goes on; without GEMINI_API_KEY the agents run with
no fallback (a primary outage defers model work, §24.8).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Mapping, Optional, Tuple

from ..adapters.claude_adapter import ClaudeAdapter
from ..adapters.file_localization_adapter import FileLocalizationAdapter
from ..adapters.firestore_quota_service import FirestoreQuotaService
from ..adapters.gemini_adapter import GeminiAdapter
from ..adapters.gemini_batch_adapter import GeminiBatchAdapter
from ..adapters.in_memory_provider_resilience import InMemoryProviderResilience
from ..adapters.openai_adapter import OpenAIAdapter
from ..domain.config_resolution import EffectiveConfig, EffectiveFor
from ..domain.document_extraction import PARSER, READER
from ..domain.user import PerformanceTier
from ..ports.account_repository import AccountRepository
from ..ports.alert_sink import AlertSinkPort
from ..ports.content_extractor_port import ContentExtractorPort
from ..ports.document_profiler_port import DocumentProfilerPort
from ..ports.drive_index_repository import DriveIndexRepository
from ..ports.drive_mirror_repository import DriveMirrorRepository
from ..ports.image_triage_port import ImageTriagePort
from ..ports.language_service_port import LanguageServicePort
from ..ports.media_audio_port import MediaAudioPort
from ..ports.passage_hint_port import PassageHintPort
from ..ports.pdf_splitter_port import PdfSplitterPort
from ..ports.quota_service import QuotaService
from ..ports.user_drive_port import UserDrivePort
from ..ports.user_repository import UserRepository
from ..services.agent_context_builder import AgentContextBuilder
from ..services.prompt_builder import PromptBuilder
from ..services.drive_transcript_mirror import DriveTranscriptMirror
from ..services.drive_transcript_stage import DriveTranscriptStage
from ..services.language_resolver import LanguageResolver
from ..services.localization_service import LocalizationService
from ..services.provider_registry import ProviderRegistry
from ..utils.logger import logger
from .drive_passage_runner import DrivePassageRunner
from .drive_profiler_runner import DriveProfilerRunner
from .drive_reader_runner import DriveReaderRunner
from .drive_transcript_runner import DriveTranscriptRunner
from .drive_triage_runner import DriveTriageRunner


class _DrivePromptBuilder(PromptBuilder):
    """The drive agents' prompt builder. Invalidating its whole cache also clears the assembled-prompt cache of its
    assembly service (24 h TTL), which on the indexer serves only the drive agents: build_drive_prompt invalidates
    an assembly it rejects, so it is rebuilt once the missing token or profile is uploaded."""

    def invalidate_cache(self, component_key: Optional[str] = None) -> None:
        super().invalidate_cache(component_key)
        if component_key is None and self.assembly_service is not None:
            self.assembly_service.invalidate_cache()


def build_drive_model_registry(keys: Mapping[str, Optional[str]]) -> ProviderRegistry:
    """Claude, OpenAI and Gemini, each only when its key is set. Gemini serves only the drive agents' fallback (Gemini
    Flash, `fallback_tier` in their strategy). Keys are stripped: a secret stored with a trailing newline becomes an
    illegal header that looks like a network error."""
    registry: ProviderRegistry = ProviderRegistry()
    anthropic_key = (keys.get("ANTHROPIC_API_KEY") or "").strip()
    openai_key = (keys.get("OPENAI_API_KEY") or "").strip()
    gemini_key = (keys.get("GEMINI_API_KEY") or "").strip()
    if anthropic_key:
        registry.register("claude", ClaudeAdapter(api_key=anthropic_key))
    if openai_key:
        registry.register("openai", OpenAIAdapter(api_key=openai_key))
    if gemini_key:
        registry.register("gemini", GeminiAdapter(api_key=gemini_key))
    if not gemini_key:
        logger.warning("[Indexer] GEMINI_API_KEY not set: the drive models run without their Gemini fallback")
    missing = [name for name, key in (("ANTHROPIC_API_KEY", anthropic_key), ("OPENAI_API_KEY", openai_key))
               if not key]
    if missing:
        logger.warning(f"[Indexer] {', '.join(missing)} not set: the drive models on that provider are unavailable")
    return registry


def build_drive_context_builder(keys: Mapping[str, Optional[str]]) -> AgentContextBuilder:
    """The indexer's context builder: the drive model registry with a process-local breaker, nothing else. The drive
    eval builds its runners on it too, so it measures the models the indexer calls."""
    return AgentContextBuilder(build_drive_model_registry(keys), resilience_port=InMemoryProviderResilience())


@dataclass(frozen=True)
class DriveModels:
    """Every drive model runner of the indexer, over one context builder, prompt builder and quota service."""
    extractors: Dict[str, ContentExtractorPort]
    triage: ImageTriagePort
    profiler: DocumentProfilerPort
    passages: PassageHintPort
    prompt_builder: Optional[PromptBuilder] = None   # the transcriber's runner is built over the same ones
    quota: Optional[QuotaService] = None


def build_drive_models(*, parser: Any, users: UserRepository, account_repo: AccountRepository,
                       assembly_service: Any, keys: Mapping[str, Optional[str]], effective_config: EffectiveFor,
                       alert_sink: Optional[AlertSinkPort] = None,
                       system_config: Optional[Callable[[], Awaitable[EffectiveConfig]]] = None) -> DriveModels:
    """The indexer's model runners. `parser` is the parse adapter (a ContentExtractorPort and a PdfSplitterPort):
    the sandbox's in the indexer. `effective_config` resolves each user's model settings per call (the indexer's
    `ConfigurationService`, its SYSTEM level re-read after the bounded maximum age); `system_config` the SYSTEM level the
    quota service takes the budget alert's inherited threshold from (None: the built-in)."""
    context_builder = build_drive_context_builder(keys)
    prompt_builder = _DrivePromptBuilder(repo=None, assembly_service=assembly_service)
    quota = FirestoreQuotaService(account_repo, alert_sink=alert_sink, system_config=system_config)
    splitter: PdfSplitterPort = parser
    reader = DriveReaderRunner(context_builder, users, prompt_builder, splitter, quota_service=quota,
                               effective_config=effective_config)
    return DriveModels(
        extractors={PARSER: parser, READER: reader},
        triage=DriveTriageRunner(context_builder, users, prompt_builder, quota_service=quota,
                                 effective_config=effective_config),
        profiler=DriveProfilerRunner(context_builder, users, prompt_builder, quota_service=quota,
                                     effective_config=effective_config),
        passages=DrivePassageRunner(context_builder, users, prompt_builder, quota_service=quota,
                                    effective_config=effective_config),
        prompt_builder=prompt_builder, quota=quota)


def build_drive_transcription(*, enabled: bool, repo: DriveIndexRepository, drive: UserDrivePort, models: DriveModels,
                              keys: Mapping[str, Optional[str]], media: MediaAudioPort,
                              monthly_cap_usd: float,
                              mirror: Optional[DriveMirrorRepository] = None) -> Optional[DriveTranscriptStage]:
    """The transcript stage (USER_DRIVE_INDEXING_RFC §27; plan Task 14B). Built ONLY while the kill switch
    (`DRIVE_TRANSCRIBE_ENABLED`) is on, so a deploy with it off leaves the indexer's object graph as it was; without
    GEMINI_API_KEY it is not built either (logged ERROR: the switch is on and nothing can transcribe). The batch adapter
    runs the BALANCED Gemini model (G26, never flash-lite, D44). `media` is the recordings' decoder: the sandbox light
    service's media tunnel (`build_sandbox_media`, UNTRUSTED_CONTENT_SANDBOX_RFC §7 S5), so no recording is decoded in
    the indexer and no drive URL or token leaves it; there is no in-process alternative. `monthly_cap_usd` is `effective_monthly_cap(DRIVE_TRANSCRIBE_USD_CAP)`, decided once by
    the caller and shared with DriveIndexingService. `mirror` is the transcript mirror's ledger, whose pins the stage's
    orphan sweep keeps (§27.9.6, Δ186)."""
    if not enabled:
        return None
    gemini_key = (keys.get("GEMINI_API_KEY") or "").strip()
    if not gemini_key:
        logger.error("[Indexer] DRIVE_TRANSCRIBE_ENABLED is on but GEMINI_API_KEY is not set: the transcript stage is not built")
        return None
    if models.prompt_builder is None or models.quota is None:
        logger.error("[Indexer] the drive models carry no prompt builder or quota service: the transcript stage is not built")
        return None
    batch = GeminiBatchAdapter(api_key=gemini_key, model=GeminiAdapter.MODEL_TIERS[PerformanceTier.BALANCED])
    runner = DriveTranscriptRunner(batch, models.prompt_builder, quota_service=models.quota)
    return DriveTranscriptStage(repo, drive, media, batch, runner, monthly_cap_usd=monthly_cap_usd, mirror=mirror)


@dataclass(frozen=True)
class DriveMirrorWiring:
    """The transcript mirror's parts for DriveIndexingService (USER_DRIVE_INDEXING_RFC §27.9; plan Task 21C): the step,
    and what its files are written in — the strings and the user's UI language. All None while the step is not built."""
    mirror: Optional[DriveTranscriptMirror] = None
    localization: Optional[LocalizationService] = None
    language: Optional[LanguageServicePort] = None


def build_drive_mirror(*, enabled: bool, repo: DriveIndexRepository, mirror_repo: DriveMirrorRepository,
                       drive: UserDrivePort, users: UserRepository,
                       account_repo: AccountRepository) -> DriveMirrorWiring:
    """The mirror step (§27.9.5), built ONLY while transcription runs (`enabled`: the kill switch on and the stage
    built), so a deploy with the switch off keeps the object graph it had: the ledger (`mirror_repo`) is built by the
    caller whatever the switch, because classification, the deletion marks and the pins need it (§27.9.2, §27.9.4,
    §27.9.12). The step writes through `UserDrivePort`, never `UserDriveService` (whose guard refuses the mirror,
    §27.9.8). Its read-me and file headers are localized: the file strings (`LocalizationService`, no I/O) and the UI
    language USER -> ACCOUNT -> SYSTEM (`LanguageResolver.resolve_ui_language`, the deep-research copy's
    precedent; the indexer reads only that method)."""
    if not enabled:
        return DriveMirrorWiring()
    language = LanguageResolver(user_repo=users, account_repo=account_repo)
    return DriveMirrorWiring(mirror=DriveTranscriptMirror(repo, mirror_repo, drive),
                             localization=LocalizationService(FileLocalizationAdapter()), language=language)


def build_drive_model_extractors(*, parser: Any, users: UserRepository, account_repo: AccountRepository,
                                 assembly_service: Any, keys: Mapping[str, Optional[str]],
                                 effective_config: EffectiveFor, alert_sink: Optional[AlertSinkPort] = None,
                                 ) -> Tuple[Dict[str, ContentExtractorPort], ImageTriagePort]:
    """The extractor registry and the triage port for DriveIndexingService (the v1 shape of `build_drive_models`)."""
    models = build_drive_models(parser=parser, users=users, account_repo=account_repo,
                                assembly_service=assembly_service, keys=keys, effective_config=effective_config,
                                alert_sink=alert_sink)
    return models.extractors, models.triage
