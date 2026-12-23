"""The one definition of what P14 enumerates: every declared field of every tool a model can call to write something
(TEST_COVERAGE_SYSTEMIC_RFC §5 P14, card A).

A surface is a list of tool declarations, built by the production builder each time it is read:
- `consolidation`, `consolidation_review`, `consolidation_triage`: `ConsolidationAgent._get_tool_declarations` for the
  three pass kinds (the triage's writing tools, `record_candidate` and `discard_submissions`, write the memory inbox
  through the triage pass service, MCP_MEMORY_SUBMISSIONS_RFC §7.4);
- `notes`, `tasks`: the agents' `_TOOL_DECLARATIONS`;
- `smart_local`: Smart's four local writing tools (`propose_memory_facts`, `draft_skill`, `workspace`, and on a project
  owner's turn `propose_project_text`, built for the Brief heading);
- `external_tasks`: the task specialist's five external task tools (EXTERNAL_TASK_QUEUE_RFC §5.3), built for one
  registered worker; the writing ones are `create_external_task` and `cancel_external_task`, the three readers are in
  `READ_ONLY`
  (`list_external_workers` declares no field, so it appears in no key and no `READ_ONLY` line);
- `drive`: the drive specialist's fourteen tools and its terminal tool (`drive_tool_declarations`, DRIVE_SPECIALIST_RFC
  §8.1; the two passages tools of USER_DRIVE_INDEXING_RFC §28.3 A3);
- `drive_notes`: the drive specialist's eleven note tools on an owner turn, `get_note` and the ten writers
  (`drive_note_tool_declarations(writes=True)`, DRIVE_SPECIALIST_RFC §9.2);
- `projects`: the projects specialist's tools in an unbound channel plus the change tools of a project's own channel
  (alek-ops design project_conversational_management.md, slices S1-S5; `project_management_tools.declarations`, built
  over the shipped types and modules): the writing ones are `propose_new_project`, `propose_bind`,
  `propose_module_attach`, `propose_module_detach`, `propose_model`, `propose_unbind` and `propose_close` (each stores
  a project draft that the owner's click applies; `propose_close` as declared in a project's channel, without the
  main chat's `slug`), and, as a project's channel declares them, `send_to_project_inbox` and `withdraw_inbox_item`
  (PROJECT_INBOX_RFC §4.4: an item stored in another project's inbox, an item dropped), the reader `get_project` is in
  `READ_ONLY`
  (`list_projects` declares no field, so it appears in no key and no `READ_ONLY` line);
- `delegate`: the `context` schema Smart's `delegate_to_specialist` declares for one intent, built through the real
  `BaseAgent._build_delegate_tool_declaration`, for `work_with_drive_files` (its one field `file_contents`, the text a
  model writes into a file through the specialist), `manage_self_reminders`, `manage_user_tasks` and `manage_project`
  (its `quoted_owner_words`, stored on an inbox item when code finds them in the owner's message) (wrapped as
  `{"name": <intent>, "parameters": <that context schema>}`);
- `coaching`: the one `coaching` tool as each shipped coaching type declares it (`build_coaching_declaration` over the
  type's descriptor: its steps, its attributes' fields, its evidence kinds' and its plan lines'; COACHING_PLATFORM_RFC
  §5.3.1).

A field path is `<surface>:<tool>.<path>`: an object with `properties` recurses (`updates.expiry.kind`); an array of
objects has no path of its own, its items' properties become `name[].child` (`files[].path`); anything else is a leaf
(an object without properties such as `metadata`, an array of scalars such as `tags`).

`READ_ONLY` names whole reading tools and `READ_ONLY_FIELDS` the read-only fields of a writing tool: they need no
store test. A test file of the package ends with `unused(surface, tool, calls) == []` for each tool of its surface.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Mapping, Set

from src.agents import notes_agent, tasks_agent
from src.agents.base_agent import BaseAgent
from src.agents.consolidation_agent import ConsolidationAgent
from src.domain.external_worker import ExternalWorker
from src.domain.drive_note_tool_texts import drive_note_tool_declarations
from src.domain.drive_tool_texts import drive_tool_declarations
from src.infrastructure.agent_manifest import DRIVE_SPECIALIST, NOTES, PROJECTS, TASKS, AgentDescriptor, Intent
from src.infrastructure.coaching.coaching_tool import build_coaching_declaration
from src.infrastructure.memory_fact_tools import build_propose_memory_facts_tool_declaration
from src.infrastructure.project_text_tools import build_propose_project_text_declaration
from src.infrastructure.project_management_tools import declarations as project_management_declarations
from src.domain.project_proposal import ProjectPlaceKind
from src.domain.setting_registry import THINKING_EFFORTS
from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.infrastructure.external_task_tools import (
    build_cancel_external_task_declaration,
    build_create_external_task_declaration,
    build_get_external_task_declaration,
    build_list_external_tasks_declaration,
    build_list_external_workers_declaration,
)
from src.infrastructure.skill_tools import build_draft_skill_tool_declaration
from src.infrastructure.workspace_tools import build_workspace_tool_declaration
from tests.support.shipped_coaching_types import shipped_descriptors

# The intents whose `context` fields reach a store.
DELEGATE_INTENTS: Dict[str, AgentDescriptor] = {
    Intent.WORK_WITH_DRIVE_FILES: DRIVE_SPECIALIST,
    Intent.MANAGE_SELF_REMINDERS: NOTES,
    Intent.MANAGE_USER_TASKS: TASKS,
    Intent.MANAGE_PROJECT: PROJECTS,         # `quoted_owner_words`, stored on a project's inbox item (PROJECT_INBOX_RFC)
}


def _external_tasks() -> List[Dict[str, Any]]:
    moment = datetime(2026, 11, 23, tzinfo=timezone.utc)
    worker = ExternalWorker(worker_id="wrk-1", user_id="usr-1", account_id="acc-1", label="research",
                            created_at=moment, updated_at=moment)
    return [build_create_external_task_declaration([worker]), build_list_external_tasks_declaration(),
            build_get_external_task_declaration(), build_cancel_external_task_declaration(),
            build_list_external_workers_declaration()]


def _projects() -> List[Dict[str, Any]]:
    packages = load_project_packages(PROJECT_PACKAGES_ROOT)
    args = (sorted(t.value for t in packages.types), sorted(packages.modules), ["claude", "openai"], THINKING_EFFORTS)
    unbound = project_management_declarations(ProjectPlaceKind.UNBOUND, *args)
    names = {d["name"] for d in unbound}
    changes = [d for d in project_management_declarations(ProjectPlaceKind.PROJECT, *args) if d["name"] not in names]
    return unbound + changes


def _delegate() -> List[Dict[str, Any]]:
    out = []
    for intent, descriptor in DELEGATE_INTENTS.items():
        declaration = BaseAgent._build_delegate_tool_declaration(
            [{"name": intent, "description": "", "context_schema": descriptor.context_schemas[intent]}])
        out.append({"name": intent, "parameters": declaration["parameters"]["properties"]["context"]})
    return out


SURFACES: Dict[str, Callable[[], List[Dict[str, Any]]]] = {
    "consolidation": lambda: ConsolidationAgent._get_tool_declarations(None, "consolidation"),  # type: ignore[arg-type]
    "consolidation_review": lambda: ConsolidationAgent._get_tool_declarations(None, "review"),  # type: ignore[arg-type]
    "consolidation_triage": lambda: ConsolidationAgent._get_tool_declarations(None, "triage"),  # type: ignore[arg-type]
    "notes": lambda: copy.deepcopy(notes_agent._TOOL_DECLARATIONS),
    "tasks": lambda: copy.deepcopy(tasks_agent._TOOL_DECLARATIONS),
    "smart_local": lambda: [build_propose_memory_facts_tool_declaration(), build_draft_skill_tool_declaration(),
                            build_workspace_tool_declaration(), build_propose_project_text_declaration("Brief")],
    "external_tasks": _external_tasks,
    "drive": drive_tool_declarations,
    "drive_notes": lambda: drive_note_tool_declarations(writes=True),
    "projects": _projects,
    "delegate": _delegate,
    "coaching": lambda: [build_coaching_declaration(descriptor) for descriptor in shipped_descriptors()],
}
IN_SCOPE = tuple(SURFACES)

# The drive specialist's terminal tool (`drive:report_to_orchestrator`) is not here: it writes no store, but its fields
# become the answer the orchestrator's model reads, so each is a `prompt-input` line with a test.
READ_ONLY: FrozenSet[str] = frozenset({
    "consolidation:search_existing_facts", "consolidation:count_words", "consolidation_review:count_words",
    "consolidation_triage:search_existing_facts", "consolidation_triage:count_words",
    "tasks:list_tasks", "tasks:search_tasks",
    "drive:search_drive", "drive:search_deleted_recordings_and_notes", "drive:list_folder", "drive:open_drive_file",
    "drive:get_recording_link", "drive:find_passages", "drive:read_passages", "drive_notes:get_note",
    "external_tasks:list_external_tasks", "external_tasks:get_external_task",
    "projects:get_project",
})
READ_ONLY_FIELDS: FrozenSet[str] = frozenset({
    "smart_local:workspace.offset", "smart_local:workspace.limit",
    "smart_local:workspace.depth", "smart_local:workspace.pattern", "smart_local:workspace.context",
    "smart_local:workspace.ignore_case", "smart_local:workspace.files_only", "smart_local:workspace.regex",
})


def flatten(schema: Mapping[str, Any], prefix: str = "") -> List[str]:
    """The field paths a JSON schema declares (see the module docstring for the rules)."""
    out: List[str] = []
    for name, spec in (schema.get("properties") or {}).items():
        path = f"{prefix}{name}"
        if spec.get("type") == "object" and spec.get("properties"):
            out.extend(flatten(spec, f"{path}."))
        elif spec.get("type") == "array" and (spec.get("items") or {}).get("properties"):
            out.extend(flatten(spec["items"], f"{path}[]."))
        else:
            out.append(path)
    return out


def _tool(surface: str, tool: str) -> Dict[str, Any]:
    for declaration in SURFACES[surface]():
        if declaration["name"] == tool:
            return declaration
    raise KeyError(f"{surface} declares no tool {tool!r}")


def declared() -> List[str]:
    """Every declared field of every tool of every surface, as sorted `<surface>:<tool>.<path>` keys."""
    return sorted(f"{surface}:{d['name']}.{path}"
                  for surface, build in SURFACES.items() for d in build()
                  for path in flatten(d.get("parameters") or {}))


def tool_of(key: str) -> str:
    """`"<surface>:<tool>"` of a `declared()` key."""
    return key.split(".", 1)[0]


def used(args: Any, prefix: str = "") -> Set[str]:
    """Every key path of `args` at every depth, prefixes included. Lists are descended only when their elements are
    dicts (`files[].path`); a list of scalars contributes only its own key."""
    out: Set[str] = set()
    if not isinstance(args, Mapping):
        return out
    for key, value in args.items():
        path = f"{prefix}{key}"
        out.add(path)
        if isinstance(value, Mapping):
            out |= used(value, f"{path}.")
        elif isinstance(value, list) and value and all(isinstance(v, Mapping) for v in value):
            for item in value:
                out |= used(item, f"{path}[].")
    return out


def unused(surface: str, tool: str, calls: Iterable[Mapping[str, Any]]) -> List[str]:
    """The declared paths of that tool that no call's `used()` contains, sorted."""
    seen: Set[str] = set()
    for call in calls:
        seen |= used(call)
    return sorted(p for p in flatten(_tool(surface, tool).get("parameters") or {}) if p not in seen)
