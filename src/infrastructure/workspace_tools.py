"""Smart's `workspace` tool — served locally by the DelegationEngine (docs/10_rfcs/AGENT_WORKSPACE_RFC.md §7).

Built per execution attempt (provider rotation re-enters Smart's `_run` with a fresh transcript, §10 row 11). The
handler holds the execution's session: the generations it has seen; one asyncio.Lock that every command takes as its
first await — `_execute_tool_calls` creates a batch's tasks in emission order and asyncio.Lock wakes waiters FIFO, so
a batch applies in the order the model wrote it; and the shielded mutations still finishing after their caller was
cancelled (turn-budget cut or message timeout, §10 row 3). A mutation's task records its generation, logs (through
WorkspaceService) and releases the lock itself. Nothing from the workspace enters session history: no
history_context is set (§11.5).

A project run's record tools (`infrastructure/project_catalogue_tools.py`) share the session: its lock orders a record
call among the workspace commands of one batch, and `record_tools` (set by Smart once the generation's tool list is
known) makes the workspace refuse a text write to a registry such a tool writes.
"""

import asyncio
from typing import TYPE_CHECKING, Any, Dict, FrozenSet, Mapping, Optional, Set

from ..domain.llm import ToolCall
from ..domain.playbook import WORKSPACE_PLAYBOOK_SENTENCE, Playbook
from ..domain.workspace import (
    COMMANDS,
    MAX_PATH_CHARS,
    MUTATING_COMMANDS,
    WORKSPACE_TOOL,
    WorkspaceCall,
    WorkspaceReferences,
    WorkspaceResult,
)
from ..utils.logger import logger
from .delegation_engine import LocalToolHandler, ToolResult

if TYPE_CHECKING:
    from ..services.workspace_service import WorkspaceService

_DESCRIPTION = (
    "Your workspace: the files you keep between conversations and runs, and the folders of the owner's projects. It is "
    "opened by the user's request, by an instruction you work under (a skill, a project's skill, a reminder) that "
    "names a workspace file, asks you to keep state or asks for files to be kept, or by a firing reminder that carries "
    "a workspace file; without one of these it stays closed. "
    "How to use a file is up to that instruction; when it says nothing, use your judgement. "
    '"Keep state in the workspace" means: keep one file for it, view it at the start, update it before you finish. '
    "Folders. cases/ holds your own long-running work, carried from one conversation or run to the next, one file or "
    "one folder per case: a matter you follow for the owner, a plan, a running record, the working file of a "
    "recurring job or of a reminder; its structure is yours. Something the owner calls a project that is not one of "
    "his projects (view projects/ or the projects specialist lists them) is your own work and lives in cases/. "
    "projects/ holds only the owner's projects, each with or without a channel, one folder each: projects/<project>/ "
    "keeps that project's state, log, notes, materials and files/. Outside a project's run, reading these folders is "
    "part of your work: they are where you learn where each project stands and what it already holds. Writing them is "
    "not, because each project's own conversation keeps its folder and folds into it: a project's folder is written "
    "only by that project's own runs, and from anywhere else a project receives things as an item in its inbox, sent "
    "through the projects specialist (manage_project); the item waits for the owner in the project's channel. A run "
    "of a project works only in that project's folder: it keeps the project's work there and reads nothing in cases/, "
    "references/, scratch/, binary_files/ or another project's folder, because the project's conversation should "
    "carry only the project's own work and people other than the owner may read its channel; what it needs from "
    "elsewhere comes through its inbox or from the owner. references/ holds where things live and how to find them; "
    "scratch/ holds drafts, deleted 7 days after the last write; binary_files/ holds binary files (PDF, images, "
    "scans) that belong to no project, and projects/<project>/files/ holds a project's binary files. Binary files "
    "live only in those two: copy puts them there byte for byte; you cannot create or edit them and grep does not "
    "search them; look at one with open_file and the ref workspace:binary_files/<name> or "
    "workspace:projects/<project>/files/<name>. Text files go to the other folders; copy puts a text file into any "
    "folder this run may write. Files may grow: add new entries with insert at insert_line -1 (the end; no view "
    "needed), newest last, and read the latest with a negative offset (-50 = the last 50 lines); change existing text "
    "with str_replace. Write a long document by creating it with the first part and adding the rest with insert -1. "
    "Facts of the user's life beyond what a case or a project needs never go here: what the user says reaches memory "
    "by itself, and a case's or a project's files keep only what that work needs of where the user stands in it; facts "
    "you read in a file or other source go through propose_memory_facts, only when the user asks. Something to do at "
    "a given time is a reminder. A file marked read-only in a listing or view header is kept by code, which adds to it "
    "or rebuilds it, so a change of yours would be lost: view, grep and copy read it; any change, move or delete is "
    "refused. Every change keeps the previous version: history shows who wrote each one, restore brings one back. If "
    "a view header says an earlier attempt of this same reminder fire wrote the file, its result may not have reached "
    "the user: view the generation it names and work from that. If a file a skill or reminder names is missing, view "
    "shows whether it was deleted, renamed or moved: use a renamed or moved file at its new path and tell the user "
    "the skill or reminder names the old one; for a deleted file tell the user and offer to restore it; never "
    "recreate it silently. A file that never existed may be created. To see the structure, view with path \"\" shows "
    "the tree of what this run can see and view <folder>/ just that folder (depth opens collapsed levels). To find "
    "text, grep (literal by default; regex: true for a regular expression), narrowed by path; the result says where "
    "it searched; start with files_only on a big workspace, then view the file with offset near the hit."
)


def build_workspace_tool_declaration(playbook: bool = False) -> Dict[str, Any]:
    """Flat, liberal input (§7.2): only `command` is required, no unions, limits stated in prose and enforced in code
    (decisions/mcp_tool_schema_liberal_input.md). `playbook`: the project pilot's turns, whose handler serves the
    read-only `playbook/` root; the description then names it (one sentence)."""
    return {
        "name": WORKSPACE_TOOL,
        "description": f"{_DESCRIPTION} {WORKSPACE_PLAYBOOK_SENTENCE}" if playbook else _DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "enum": list(COMMANDS),
                    "description": (
                        "view, create, str_replace, insert, delete, rename, copy, history, restore or grep. Parameters a command "
                        "does not use are ignored."
                    ),
                },
                "path": {
                    "type": "string",
                    "description": (
                        "Workspace path: lowercase letters, digits, - _ . and /, starting "
                        + ("with cases/, projects/, references/, scratch/, binary_files/ or (view and grep only) "
                           "playbook/ (in a project's run, only with projects/<that project>/ or playbook/), "
                           if playbook else "with cases/, projects/, references/, scratch/ or binary_files/ (in a "
                           "project's run, only with projects/<that project>/), ")
                        + "with a file extension, "
                        f"at most {MAX_PATH_CHARS} characters. For view, history and grep also a folder (cases/) or "
                        "\"\" for everything this run can see. For copy: the destination."
                    ),
                },
                "offset": {
                    "type": "integer",
                    "description": "view: first line to show, 1-based; negative counts from the end (-50 = the last 50 lines). Empty or 0 means 1.",
                },
                "limit": {
                    "type": "integer",
                    "description": "view: number of lines to show. Empty, 0 or negative means 2000.",
                },
                "depth": {
                    "type": "integer",
                    "description": "view of a folder or \"\": how many folder levels to open. Empty, 0 or negative means 3.",
                },
                "pattern": {
                    "type": "string",
                    "description": (
                        "grep: the text to search for, matched literally unless regex is true. With regex true, ^ and $ "
                        "match the start and end of a LINE, and list markers, indentation and markup before the text "
                        "count as part of the line."
                    ),
                },
                "context": {
                    "type": "integer",
                    "description": "grep: lines shown before and after each match; 0 shows only the matching lines. Empty means 1; at most 5.",
                },
                "ignore_case": {"type": "boolean", "description": "grep: ignore upper/lower case."},
                "files_only": {
                    "type": "boolean",
                    "description": "grep: list the files with their match counts instead of the matching lines.",
                },
                "regex": {
                    "type": "boolean",
                    "description": "grep: read pattern as a regular expression (RE2: no backreferences or lookaround).",
                },
                "generation": {
                    "type": "string",
                    "description": (
                        "view: read that earlier version (read-only). restore: the version to bring back. Take it "
                        "from history or a view header."
                    ),
                },
                "content": {
                    "type": "string",
                    "description": (
                        "create: the full text of the file — text files only (.md .txt .csv .tsv .json .yaml .yml) "
                        "— under cases/, references/ or scratch/, or in a project's run under that project's folder, "
                        "at most 3 MB."
                    ),
                },
                "old_str": {
                    "type": "string",
                    "description": (
                        "str_replace: the exact text to replace; it must occur exactly once in the file. Include "
                        "enough surrounding text to make it unique."
                    ),
                },
                "new_str": {"type": "string", "description": "str_replace: the replacement text (may be empty)."},
                "insert_line": {
                    "type": "integer",
                    "description": (
                        "insert: insert after this line; 0 = at the top, -1 = at the end. A line number from a view "
                        "or grep in this run."
                    ),
                },
                "insert_text": {"type": "string", "description": "insert: the lines to insert."},
                "new_path": {
                    "type": "string",
                    "description": (
                        "rename: the new path; it must not exist. A file in binary_files/ stays in binary_files/ and a file in "
                        "a project's files/ folder stays among binary files; nothing else can move into either."
                    ),
                },
                "source": {
                    "type": "string",
                    "description": (
                        "copy: a chat file name from a [File: …] label, a delivered-document key, a drive file ref "
                        "exactly as the drive tool returned it, or a workspace path this run may read. A text file "
                        "may be copied into cases/, references/ or scratch/ (into cases/ to keep it as your own and "
                        "edit it later: a copy of a project's file made there is yours, the project's own file stays "
                        "as it was and the project never sees your copy; what the project should get goes to its "
                        "inbox), or in a project's run into that project's folder; a binary file only into "
                        "binary_files/, which holds binary files only, or in a project's run into its files/ folder "
                        "(projects/<project>/files/)."
                    ),
                },
            },
            "required": ["command"],
        },
    }


_TRUNCATED = (
    "Tool note: your arguments were cut off at the output limit; nothing was written. Create the file with the first part, "
    "then add the rest with insert at insert_line -1."
)


def _log_refusal(command: str, user_id: str, origin: str, fire_key: Optional[str], reason: str) -> None:
    """The handler's own refusals, in the WorkspaceService line format (§16); `fire=` is `<note_id>@<due_at>`."""
    loud = reason == "truncated" or command in MUTATING_COMMANDS
    (logger.warning if loud else logger.info)(
        "[Workspace] op=%s user=%s path=- origin=%s fire=%s had_history=- bytes=0 gen=- result=refused:%s ms=0",
        "_".join(command.split())[:40] or "-", user_id[:8], origin,
        (fire_key or "-").removeprefix("reminder:"), reason,
    )


class WorkspaceSession:
    """One execution attempt's state: generations seen, the command lock, shielded mutations still in flight and the
    record tools the run declares (`WorkspaceCall.record_tools`)."""

    def __init__(self) -> None:
        self.record_tools: FrozenSet[str] = frozenset()
        self.generations: Dict[str, int] = {}
        self.line_generations: Dict[str, int] = {}   # line numbers seen by grep; not "viewed" (D18)
        self.lock = asyncio.Lock()
        self.pending: Set["asyncio.Task[WorkspaceResult]"] = set()

    def apply_result(self, result: WorkspaceResult) -> None:
        self.apply(result.generations)
        self.line_generations.update(result.line_generations)

    def apply(self, updates: Mapping[str, Optional[int]]) -> None:
        for path, generation in updates.items():
            if generation is None:
                self.generations.pop(path, None)
                self.line_generations.pop(path, None)
            else:
                self.generations[path] = generation


def make_workspace_handler(
    service: "WorkspaceService",
    user_id: str,
    origin: str,
    fire_key: Optional[str],
    references: WorkspaceReferences,
    session: Optional[WorkspaceSession] = None,
    playbook: bool = False,
    playbook_tree: Optional[Playbook] = None,
) -> LocalToolHandler:
    """Build per execution attempt; `session` is the run's (shared with its record tools) or, in a test, injected; None
    makes one. `playbook`: the run may read the read-only
    `playbook/` root (the project pilot's project turns, `WorkspaceCall.playbook`); `playbook_tree` is the project's slice, served instead of the service's tree."""
    state = session if session is not None else WorkspaceSession()

    async def mutate(call: WorkspaceCall, command: str, args: Mapping[str, Any]) -> WorkspaceResult:
        try:
            result = await service.run(call, command, args)  # logs its own [Workspace] line
            state.apply_result(result)
            return result
        finally:
            state.lock.release()

    async def handle(tool_call: ToolCall) -> ToolResult:
        await state.lock.acquire()  # the first await of every command, reads included (§7.6)
        handed_over = False
        try:
            args: Dict[str, Any] = dict(tool_call.args or {})
            command = str(args.get("command") or "").strip()
            if args.get("_parse_error") == "truncated_json":
                # The OpenAI / Grok adapters replace arguments cut off at the output limit with this marker.
                _log_refusal("-", user_id, origin, fire_key, "truncated")
                return ToolResult(name=tool_call.name, result_str=_TRUNCATED, failed=True)
            if command not in COMMANDS:
                _log_refusal(command, user_id, origin, fire_key, "command")
                return ToolResult(
                    name=tool_call.name,
                    result_str=f"Tool note: unknown workspace command '{command}'; use one of: {', '.join(COMMANDS)}.",
                    failed=True,
                )
            call = WorkspaceCall(
                user_id=user_id, origin=origin, fire_key=fire_key, known=dict(state.generations),
                line_known=dict(state.line_generations),
                references=references, playbook=playbook, playbook_tree=playbook_tree,
                record_tools=state.record_tools,
            )
            if command in MUTATING_COMMANDS:
                task = asyncio.ensure_future(mutate(call, command, args))
                handed_over = True  # `mutate` releases the lock when the mutation has landed
                state.pending.add(task)
                task.add_done_callback(state.pending.discard)
                result = await asyncio.shield(task)
            else:
                result = await service.run(call, command, args)
                state.apply_result(result)
            return ToolResult(name=tool_call.name, result_str=result.text, failed=result.failed)
        finally:
            if not handed_over:
                state.lock.release()

    return handle
