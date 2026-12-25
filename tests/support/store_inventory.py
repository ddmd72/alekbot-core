"""The inventory of stateful store adapters and the kit that covers each (TEST_COVERAGE_SYSTEMIC_RFC §3 H2, P11 card M).

One definition, read by `tests/unit/adapters/test_every_stateful_store_has_a_kit.py`:

* `stateful_store_classes()`: every public class of the store modules of `src/adapters/` that implements a port (AST
  only, the adapters are never imported).
* `KITS`: `module.Class` -> the test file(s) that run the real class over a fake with semantics (`EvalDb`, the GCS fake,
  the Cloud Tasks client fake).
* `CLIENT_FAKES` and `BUILDERS`: how the meta-test recognises such a construction in a kit's source.

A class in neither `KITS` nor `tests/unit/adapters/stateful_store_allowlist.txt` fails the meta-test; so does a class in both.
"""
import ast
import fnmatch
from pathlib import Path
from typing import Dict, List, Set, Tuple

REPO = Path(__file__).resolve().parents[2]
ADAPTERS = REPO / "src" / "adapters"

# A module under src/adapters/ is a store module when its file name matches one of these.
STORE_MODULE_GLOBS: Tuple[str, ...] = (
    "firestore_*.py", "gcs_*.py", "gcp_task_queue.py", "fact_management_adapter.py", "*_queue.py",
)
# A public class of a store module without a port base is still a store when its `__init__` takes one of these.
CLIENT_PARAMS: frozenset = frozenset({"db", "client", "firestore_client", "storage_client"})

# Names that stand for a fake with semantics. A kit constructs a store "over" one when an argument of the construction
# derives from a call of one of these (or of a local subclass), directly or through a name or attribute assigned from it,
# a fixture that returns it, or a parameter annotated with it. `EvalDb` is `tests/support/firestore_eval.py` (and the
# drive suites' own copy in `tests/unit/adapters/firestore_drive_eval_fakes.py`); `NameAwareDb` is that copy with
# document-name awareness; `NoteDb` is that copy with the drive notes' versions subcollection
# (`tests/unit/adapters/firestore_drive_note_fakes.py`); `FactStore` wraps an `EvalDb`; `FakeGcs` is `tests/support/gcs_fake.py`;
# `FailingTasksClient` is the Cloud Tasks client of `tests/support/redelivery_world.py`; `kit_db` is the kits' backend fixture
# (`tests/support/kit_backend.py`: `EvalDb` in the unit suite, the test database in the cloud gate); `kit_gcs` is the GCS kits'
# (`tests/support/gcs_kit_backend.py`: `FakeGcs` in the unit suite, the test bucket in the cloud gate).
CLIENT_FAKES: frozenset = frozenset({"EvalDb", "NameAwareDb", "NoteDb", "FactStore", "FakeGcs", "FailingTasksClient", "kit_db",
                                     "kit_gcs"})

# Names that stand for a mock. A construction whose arguments derive from one of these and from no fake is refused, and so is a
# helper that assigns one to an attribute of the store (`adapter._client = MagicMock()`); `patch(target)` and `patch.object(o, n)`
# with no replacement count too (the replacement is a `MagicMock`). A mock for a configuration argument next to a fake client is fine.
MOCKS: frozenset = frozenset({"MagicMock", "Mock", "AsyncMock", "NonCallableMagicMock", "NonCallableMock", "create_autospec"})

# Second discovery rule: a module of `src/adapters/` that imports one of these `google.cloud` client libraries is a store module
# (its file name matches `STORE_MODULE_GLOBS`) or is listed here with the reason it is not one. A stale line fails.
CLOUD_CLIENT_LIBRARIES: Tuple[str, ...] = ("firestore", "storage", "tasks_v2", "bigquery")
NOT_STORE_MODULES: Dict[str, str] = {
    "src.adapters.bigquery_prompt_content_adapter":
        "the BigQuery prompt-content write sink, outside the RFC's H2 list (an append-only log, no store port to read back)",
}

_STORE = "src.adapters."

# A named builder: a callable that constructs the listed classes over a fake, so a kit that calls it need not import the class.
# `name -> (file that defines it, the classes it builds)`; the meta-test checks the definition constructs each class and that
# some kit calls the builder.
BUILDERS: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "FactStore": ("tests/support/fact_store.py", (
        _STORE + "firestore_repo.FirestoreFactRepository", _STORE + "fact_management_adapter.FactManagementAdapter")),
    "ReviewWorld": ("tests/support/fact_review_world.py", (
        _STORE + "firestore_fact_review_store.FirestoreFactReviewStore",
        _STORE + "firestore_fact_lifecycle_counters.FirestoreFactLifecycleCounters",
        _STORE + "firestore_memory_write_lease.FirestoreMemoryWriteLease")),
    "make_eval_repo": ("tests/unit/adapters/firestore_drive_eval_fakes.py", (
        _STORE + "firestore_drive_index_repo.FirestoreDriveIndexRepository",)),
    "inbox_store": ("tests/support/memory_inbox_store.py", (
        _STORE + "firestore_memory_inbox_repository.FirestoreMemoryInboxRepository",)),
    "owner_inbox_store": ("tests/support/owner_inbox_store.py", (
        _STORE + "firestore_owner_inbox_repository.FirestoreOwnerInboxRepository",)),
    "owner_inbox_delivery_store": ("tests/support/owner_inbox_delivery_store.py", (
        _STORE + "firestore_owner_inbox_delivery_ledger.FirestoreInboxDeliveryLedger",)),
    "CoachingStoreKit": ("tests/support/coaching_store_kit.py", (
        _STORE + "firestore_coaching_store.FirestoreCoachingStore",)),
}

_A = "tests/unit/adapters/"
KITS: Dict[str, Tuple[str, ...]] = {
    # P4 fact kits
    _STORE + "firestore_repo.FirestoreFactRepository": (
        _A + "test_fact_repository_kit.py", _A + "test_fact_repository_versions_kit.py",
        _A + "test_fact_repository_directive_kit.py"),
    _STORE + "fact_management_adapter.FactManagementAdapter": (_A + "test_fact_management_kit.py",),
    # P6 access kits
    _STORE + "firestore_whitelist_repo.FirestoreWhitelistRepository": (_A + "test_whitelist_store_kit.py",),
    _STORE + "firestore_mcp_client_repository.FirestoreMCPClientRepository": (
        _A + "test_mcp_client_store_kit.py", _A + "test_mcp_client_store_cipher_kit.py"),
    _STORE + "firestore_credential_store.FirestoreCredentialStore": (_A + "test_credential_store_kit.py", _A + "test_credential_store_by_credential_kit.py"),
    _STORE + "firestore_invite_code_repo.FirestoreInviteCodeRepository": (
        _A + "test_invite_code_store_kit.py", _A + "test_invite_code_digest_kit.py",
        _A + "test_invite_accept_resume_kit.py"),
    # P11 Firestore kits
    _STORE + "firestore_account_repo.FirestoreAccountRepository": (
        _A + "test_account_store_kit.py", _A + "test_account_member_role_kit.py"),
    _STORE + "firestore_system_config_store.FirestoreSystemConfigStore": (_A + "test_system_config_store_kit.py",),
    _STORE + "firestore_quota_service.FirestoreQuotaService": (_A + "test_quota_service_kit.py",),
    _STORE + "firestore_user_repo.FirestoreUserRepository": (_A + "test_user_store_kit.py",),
    _STORE + "firestore_agent_note_adapter.FirestoreAgentNoteAdapter": (_A + "test_agent_note_store_kit.py",),
    _STORE + "firestore_channel_binding_adapter.FirestoreChannelBindingAdapter": (
        _A + "test_channel_binding_store_kit.py",),
    _STORE + "firestore_consolidation_queue.FirestoreConsolidationQueue": (_A + "test_consolidation_queue_store_kit.py",),
    _STORE + "firestore_dedup_store.FirestoreDedupStore": (_A + "test_dedup_store_kit.py",),
    _STORE + "firestore_task_claim_store.FirestoreTaskClaimStore": (_A + "test_task_claim_store_kit.py",),
    _STORE + "firestore_email_exclusions_adapter.FirestoreEmailExclusionsAdapter": (
        _A + "test_email_exclusions_store_kit.py",),
    _STORE + "firestore_email_job_repo.FirestoreEmailJobRepository": (_A + "test_email_job_store_kit.py",),
    _STORE + "firestore_mailbox_purge.FirestoreMailboxPurge": (_A + "test_mailbox_purge_store_kit.py",),
    _STORE + "firestore_indexed_email_repo.FirestoreIndexedEmailRepository": (
        _A + "test_indexed_email_store_kit.py", _A + "test_email_memory_batches_kit.py"),
    _STORE + "firestore_ephemeral_store.FirestoreEphemeralStore": (_A + "test_ephemeral_store_kit.py",),
    _STORE + "firestore_long_turn_registry.FirestoreLongTurnRegistry": (_A + "test_long_turn_store_kit.py",),
    _STORE + "firestore_memory_fact_draft_repository.FirestoreMemoryFactDraftRepository": (
        _A + "test_memory_fact_draft_store_kit.py",),
    _STORE + "firestore_project_draft_repository.FirestoreProjectDraftRepository": (
        _A + "test_project_draft_store_kit.py",),
    # MCP memory submissions RFC §6: the memory inbox
    _STORE + "firestore_memory_inbox_repository.FirestoreMemoryInboxRepository": (_A + "test_memory_inbox_store_kit.py",),
    # VOICE_NOTES_RFC §9: the owner inbox (items, id tombstones, schedule states)
    _STORE + "firestore_owner_inbox_repository.FirestoreOwnerInboxRepository": (_A + "test_owner_inbox_store_kit.py",),
    # VOICE_NOTES_RFC §9.6: the owner inbox's delivery ledger (one record per posted digest or picker)
    _STORE + "firestore_owner_inbox_delivery_ledger.FirestoreInboxDeliveryLedger": (
        _A + "test_owner_inbox_delivery_ledger_kit.py",),
    _STORE + "firestore_notification_state_adapter.FirestoreNotificationStateAdapter": (
        _A + "test_notification_state_store_kit.py",),
    _STORE + "firestore_session_store.FirestoreSessionStore": (_A + "test_session_store_kit.py",),
    _STORE + "firestore_short_link_repository.FirestoreShortLinkRepository": (_A + "test_short_link_store_kit.py",),
    _STORE + "firestore_skill_repository.FirestoreSkillRepository": (_A + "test_skill_store_kit.py",),
    _STORE + "firestore_task_config_repository.FirestoreTaskConfigRepository": (_A + "test_task_config_store_kit.py",),
    _STORE + "firestore_task_search_index.FirestoreTaskSearchIndex": (_A + "test_task_search_index_store_kit.py",),
    _STORE + "firestore_transcript_cache.FirestoreTranscriptCache": (_A + "test_firestore_transcript_cache.py",),
    # P11 GCS kits (tests/support/gcs_fake.py) and the Cloud Tasks kit (FailingTasksClient)
    _STORE + "gcs_file_storage_adapter.GcsFileStorageAdapter": (_A + "test_file_storage_store_kit.py",),
    # GDPR data export: the per-user reads
    _STORE + "firestore_user_data_export_source.FirestoreUserDataExportSource": (
        _A + "test_user_data_export_source_kit.py",),
    # the index restore from a data export: create-only mail documents
    _STORE + "firestore_mail_index_restore.FirestoreMailIndexRestore": (_A + "test_mail_index_restore_store_kit.py",),
    _STORE + "gcs_media_adapter.GcsMediaAdapter": (_A + "test_media_store_kit.py",),
    _STORE + "gcs_workspace_adapter.GcsWorkspaceAdapter": (_A + "test_workspace_store_kit.py",),
    _STORE + "gcp_task_queue.GcpTaskQueue": (_A + "test_task_queue_store_kit.py",),
    # Facts S2-S4 stores: their own suites run them over `EvalDb`; the review store only through the review world
    _STORE + "firestore_fact_lifecycle_counters.FirestoreFactLifecycleCounters": (
        _A + "test_fact_lifecycle_counters.py", _A + "test_fact_lifecycle_counters_typed.py"),
    _STORE + "firestore_memory_write_lease.FirestoreMemoryWriteLease": (_A + "test_firestore_memory_write_lease.py",),
    _STORE + "firestore_fact_review_store.FirestoreFactReviewStore": (_A + "test_firestore_fact_review_store.py",),
    # P10 prompt stores
    _STORE + "prompt_v3.firestore_token_repository.FirestoreTokenRepository": (_A + "test_prompt_token_store_kit.py",),
    _STORE + "prompt_v3.firestore_blueprint_repository.FirestoreBlueprintRepository": (
        _A + "test_prompt_blueprint_store_kit.py",),
    _STORE + "prompt_v3.firestore_agent_profile_repository.FirestoreAgentProfileRepository": (
        _A + "test_prompt_profile_store_kit.py",),
    # Drive repositories: the evaluating-fake suites (the mirror's contract suite runs one case list against the in-memory
    # reference and the adapter; the index repository's parity suite does the same for the v2 methods)
    _STORE + "firestore_drive_mirror_repo.FirestoreDriveMirrorRepository": (_A + "test_drive_mirror_repo_contract.py",),
    _STORE + "firestore_drive_index_repo.FirestoreDriveIndexRepository": (_A + "test_drive_index_v2_parity.py",),
    _STORE + "firestore_drive_note_repo.FirestoreDriveNoteRepository": (_A + "test_drive_note_repo_contract.py",),
    _STORE + "firestore_drive_connection_repo.FirestoreDriveConnectionRepository": (
        _A + "test_drive_connection_store_kit.py",),
    _STORE + "firestore_drive_link_store.FirestoreDriveLinkStore": (_A + "test_drive_link_store_kit.py",),
    # External task queue RFC §5.1
    _STORE + "firestore_external_task_store.FirestoreExternalTaskStore": (_A + "test_external_task_store_kit.py",),
    _STORE + "firestore_external_worker_store.FirestoreExternalWorkerStore": (_A + "test_external_worker_store_kit.py",),
    # The owner inbox intake's keys (`domain/inbox_key.py`)
    _STORE + "firestore_inbox_key_store.FirestoreInboxKeyStore": (_A + "test_inbox_key_store_kit.py",),
    _STORE + "firestore_window_counter.FirestoreWindowCounter": (_A + "test_firestore_window_counter.py",),
    # Cabinet device sessions RFC §7.1
    _STORE + "firestore_device_session_repo.FirestoreDeviceSessionRepository": (_A + "test_device_session_store_kit.py",),
    # Cabinet device sessions RFC §7.7: the facts PIN and its account-lock transaction
    _STORE + "firestore_facts_pin_repo.FirestoreFactsPinRepository": (_A + "test_facts_pin_store_kit.py",),
    # Email index v2 slice 6: the card fields on the v1 facts document
    _STORE + "firestore_email_card_store.FirestoreEmailCardStore": (
        _A + "test_email_card_store_kit.py", _A + "test_firestore_email_card_store.py"),
    _STORE + "firestore_email_reader_budget.FirestoreEmailReaderBudget": (_A + "test_email_reader_budget_store_kit.py",),
    # Email index v2 slice 8: the search reads of the cards
    _STORE + "firestore_email_card_index.FirestoreEmailCardIndex": (_A + "test_email_card_index_kit.py",),
    # Fact profile RFC §7: the people cards
    _STORE + "firestore_person_card_repo.FirestorePersonCardRepository": (_A + "test_person_card_store_kit.py",),
    # Fact profile RFC §4.5: the owner-confirmed people list
    _STORE + "firestore_confirmed_people_repo.FirestoreConfirmedPeopleRepository": (
        _A + "test_confirmed_people_store_kit.py", _A + "test_confirmed_people_entry_ids_kit.py"),
    # Fact profile RFC §4.7: the owner's answers to profile questions
    _STORE + "firestore_profile_answer_repo.FirestoreProfileAnswerRepository": (
        _A + "test_profile_answer_store_kit.py",),
    # Project channels RFC §5.2: the project record, its turns and the last owner turn's request frame
    _STORE + "firestore_project_store.FirestoreProjectStore": (_A + "test_project_store_kit.py",),
    # Project inbox RFC §4.3: what other places hand to a project, under its record
    _STORE + "firestore_project_inbox.FirestoreProjectInbox": (_A + "test_project_inbox_store_kit.py",),
    # The project's awaiting-answers list (what the bot asked and awaits), under its record
    _STORE + "firestore_project_awaiting_answers.FirestoreProjectAwaitingAnswers": (_A + "test_project_awaiting_answers_store_kit.py",),
    # The coaching kernel's store (COACHING_PLATFORM_RFC §5.2): the programme's log, projection and claims
    _STORE + "firestore_coaching_store.FirestoreCoachingStore": (_A + "test_coaching_store_kit.py",),
    # The packs coaching types teach from (decisions/coaching_packs_in_firestore.md): versions, parts and the pointer
    _STORE + "firestore_coaching_pack_store.FirestoreCoachingPackStore": (_A + "test_coaching_pack_store_kit.py",),
}

ALLOWLIST_FILE = REPO / "tests" / "unit" / "adapters" / "stateful_store_allowlist.txt"


def _dotted(path: Path) -> str:
    return ".".join(path.relative_to(REPO).with_suffix("").parts)


def _port_names(tree: ast.Module) -> Set[str]:
    """Names this module imports from `src.ports` (absolute or relative)."""
    names: Set[str] = set()
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom) or not node.module:
            continue
        absolute = node.level == 0 and (node.module == "src.ports" or node.module.startswith("src.ports."))
        relative = node.level > 0 and (node.module == "ports" or node.module.startswith("ports."))
        if absolute or relative:
            names |= {alias.asname or alias.name for alias in node.names}
    return names


def _base_root(base: ast.expr) -> str:
    while isinstance(base, ast.Attribute):
        base = base.value
    return base.id if isinstance(base, ast.Name) else ""


def _takes_client(cls: ast.ClassDef) -> bool:
    for item in cls.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == "__init__":
            return any(a.arg in CLIENT_PARAMS for a in item.args.args + item.args.kwonlyargs)
    return False


def _imports_cloud_client(tree: ast.Module) -> bool:
    def library(dotted: str) -> bool:
        return any(dotted == f"google.cloud.{lib}" or dotted.startswith((f"google.cloud.{lib}.", f"google.cloud.{lib}_"))
                   for lib in CLOUD_CLIENT_LIBRARIES)

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if library(node.module) or (node.module == "google.cloud" and any(library(f"google.cloud.{a.name}")
                                                                              for a in node.names)):
                return True
        elif isinstance(node, ast.Import) and any(library(a.name) for a in node.names):
            return True
    return False


def matches_store_globs(path: Path) -> bool:
    return any(fnmatch.fnmatch(path.name, pattern) for pattern in STORE_MODULE_GLOBS)


def cloud_client_modules() -> List[str]:
    """Dotted module of every file under `src/adapters/` that imports one of `CLOUD_CLIENT_LIBRARIES` (a lazy import inside a
    function counts), whatever its name."""
    return [_dotted(path) for path in sorted(ADAPTERS.rglob("*.py"))
            if _imports_cloud_client(ast.parse(path.read_text(encoding="utf-8")))]


def store_classes_in_source(source: str) -> List[str]:
    """Class names of one store module's source that are stores: public, with a direct base imported from `src.ports`, or with
    no base at all and an `__init__` that takes a client (`CLIENT_PARAMS`). Private classes (the retry forwarder, the JSON encoder)
    and classes with another base are not stores."""
    tree = ast.parse(source)
    ports = _port_names(tree)
    return [node.name for node in tree.body
            if isinstance(node, ast.ClassDef) and not node.name.startswith("_") and (
                any(_base_root(b) in ports for b in node.bases)
                or (not any(_base_root(b) for b in node.bases) and _takes_client(node)))]


def stateful_store_classes() -> List[str]:
    """`module.Class` of every store class (`store_classes_in_source`) defined in a store module of `src/adapters/`
    (`STORE_MODULE_GLOBS`). A store adapter with no port is still a store when its `__init__` takes a client. AST only: the
    adapters are never imported."""
    found: List[str] = []
    for path in sorted(ADAPTERS.rglob("*.py")):
        if matches_store_globs(path):
            found += [f"{_dotted(path)}.{name}" for name in store_classes_in_source(path.read_text(encoding="utf-8"))]
    return found


def read_allowlist() -> List[Tuple[str, str]]:
    """`(module.Class, reason)` per line of `stateful_store_allowlist.txt` (`module.Class  # reason`; `#` lines and blanks skipped)."""
    entries: List[Tuple[str, str]] = []
    for raw in ALLOWLIST_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, _, reason = line.partition("#")
        entries.append((name.strip(), reason.strip()))
    return entries
