"""Move the bot's own workspace files out of `projects/` into `cases/` (design `workspace_cases_root`, migration M1-M5,
M7; the map is `src/domain/workspace_move_map.py`).

    python scripts/with_secrets.py -- python scripts/migration/workspace_cases_move.py \
        (--user-id U --account-id A | --all-active) [--dry-run | --apply | --reverse MANIFEST]

Ids, the project and the bucket come from `.env` and the deployed secrets (`scripts/_firestore.py`, `EnvironmentConfig`,
`GCS_WORKSPACE_BUCKET`); nothing is hardcoded. Every manifest and report goes to `scripts/memory/` (gitignored); the
console gets counts only, never a file's text.

Modes:
- `--dry-run` (the default): reads the store and the records, writes nothing but the report. Hard hits (two sources on
  one destination, a project named `cases`, a destination the path rule would refuse) are printed and exit 2.
- `--apply`: the same preflight; any hard hit aborts before anything is written (with `--all-active`, every user's
  preflight runs first and one hard hit aborts every user). Then M3 (the moves, byte for byte, `projects/cases/`
  first, then the other non-project folders, then top-level files), M4 (link rewrites in `references/`, `scratch/`,
  `cases/` and the moved files themselves, the owner's skills and the reminders, each following only the moves that
  landed) and M5 (waiting inbox items' workspace files copied into their project's folder). A destination holding a
  live file this run did not put there is skipped and reported (F1.3). An F9 target the project already holds sends
  the file to `cases/` instead.
- `--reverse MANIFEST`: M7 over that manifest's entries only, the moves first. A moved file goes back with its
  CURRENT bytes (F10) while its new path descends from this script's write there with no delete in between (a
  destination missing, or deleted and created again, is reported and stays); its links to files that went back go
  back with it. Then every reference the run rewrote gets its links to files that went back put back, any later change
  kept. The report lists live `cases/` files the manifest does not name and reminders created after the cut-over that
  name `cases/`. A second reverse skips what already went back.

Resume (F2): the manifest records each move's source generation before the put. A destination stamped `MOVE_FIRE`
whose manifest record is a move to it still in flight means the put happened: with the source unchanged only the delete
runs; with it changed, the destination is put again from the current source (precondition: the destination's
generation) and then the source is deleted. A delete conflict is skipped and reported; a re-run then moves the current
bytes by the same rule. Any other live destination is taken: M4 stamps its own `MOVE_REFS_FIRE`, so a file it
rewrote never passes for a move's put. Every reference write is recorded (before and after) before it is made, and the
manifest is rewritten after every step, so a crash keeps what was done.

Exit codes: 0 done, 1 done with files skipped or reported for a re-run, 2 a hard hit (nothing written).

A one-off script: its small classes (`InboxFileRefs`, `Deps`, `Manifest`, `Plan`) stay in this one file on purpose.
Skills are rewritten through the repository port, which has no change-note field: the note naming the moved paths is
kept in the manifest (`change_note`), and the draft a file change needs stays until its 30-day expiry (owner drafts of
the skill are never consumed).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import secrets
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from src.domain.agent_note import AgentNote, NoteUpdate  # noqa: E402
from src.domain.exceptions import WorkspaceConflict, WorkspaceRefused  # noqa: E402
from src.domain.skill import MAX_CUSTOM_SKILLS_PER_USER, Skill, merge_manifest, sha256_text  # noqa: E402
from src.domain.workspace import (  # noqa: E402
    MOVE_BACK_ORIGIN,
    MOVE_FIRE,
    MOVE_ORIGIN,
    MOVE_REFS_FIRE,
    WORKSPACE_REF_PREFIX,
    WorkspaceBlob,
    WorkspaceDeleteMeta,
    WorkspaceEntry,
    WorkspaceWriteMeta,
    is_code_owned_path,
    is_outside_content,
    path_project,
    workspace_kind,
)
from src.domain.workspace_move_map import (  # noqa: E402
    PROJECTS_ROOT,
    destination_problem,
    map_old_path,
    referenced_paths,
    reminder_home,
    revert_path_value,
    revert_references,
    rewrite_path_value,
    rewrite_references,
)
from src.utils.logger import logger  # noqa: E402

DEFAULT_OUT_DIR = Path(__file__).resolve().parent.parent / "memory" / "workspace_cases_move"
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
REWRITE_ROOTS = ("references/", "scratch/", "cases/")
HANDOVER_ORIGIN = "background:inbox-handover:{item_id}"
_WORKSPACE_TOKEN = re.compile(r"workspace:([a-z0-9._/-]+)")
_CASES_TOKEN = re.compile(r"(?<![A-Za-z0-9_./-])(?:workspace:)?cases/")

EXIT_OK, EXIT_SKIPPED, EXIT_HARD = 0, 1, 2


# ------------------------------------------------------------------------------------------------ collaborators

class InboxFileRefs:
    """The one inbox write the port has no method for: an item's `file_ref`, set only while the item is still waiting
    (`new`) and still holds `expect` (M5 and its reverse). Firestore, the layout of `FirestoreProjectInbox`."""

    def __init__(self, db: Any, projects_collection: str) -> None:
        self._db = db
        self._collection = projects_collection

    async def set_file_ref(self, user_id: str, slug: str, item_id: str, expect: str, new: str) -> bool:
        from google.cloud import firestore

        from src.adapters.firestore_project_inbox import INBOX_SUBCOLLECTION
        from src.domain.project import project_record_id

        ref = (self._db.collection(self._collection).document(project_record_id(user_id, slug))
               .collection(INBOX_SUBCOLLECTION).document(item_id))

        @firestore.async_transactional
        async def body(transaction: Any) -> bool:
            snap = await ref.get(transaction=transaction)
            stored = snap.to_dict() or {}
            if not snap.exists or stored.get("state") != "new" or stored.get("file_ref") != expect:
                return False
            transaction.update(ref, {"file_ref": new})
            return True

        return bool(await body(self._db.transaction()))


@dataclass
class Deps:
    """What the script works through: the workspace store, the project list (`list_projects`), the reminders
    (`AgentNotePort`), the owner's skills (`SkillRepository`), the inbox (`ProjectInboxPort.list_open`) and the inbox
    `file_ref` write."""

    store: Any
    projects: Any
    notes: Any
    skills: Any
    inbox: Any
    inbox_refs: Any
    now: Callable[[], datetime] = field(default=lambda: datetime.now(timezone.utc))


# ------------------------------------------------------------------------------------------------ manifest

# A move whose put may have landed: its record names the source generation it put from (F2).
IN_FLIGHT = ("putting", "put", "delete_conflict")


def in_flight(rec: Optional[Dict[str, Any]], dst: Optional[str] = None) -> bool:
    """True when `rec` is a move this script started and has not finished (to `dst`, when given): only then does a
    stamped destination count as this script's own put."""
    return (rec is not None and rec.get("state") in IN_FLIGHT and rec.get("src_generation") is not None
            and (dst is None or rec.get("dst") == dst))


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Manifest:
    """One user's record of what was done, JSON, rewritten whole (temp file + rename) after every step. Every
    reference write is recorded as an intent (before and after) before it is made."""

    def __init__(self, path: Path, data: Dict[str, Any]) -> None:
        self.path = path
        self.data = data

    @classmethod
    def load_or_new(cls, path: Path, user_id: str, account_id: str, now: datetime) -> "Manifest":
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("user_id") != user_id:
                raise SystemExit(f"{path} belongs to another user")
            return cls(path, data)
        return cls(path, {"user_id": user_id, "account_id": account_id, "started_at": now.isoformat(),
                          "moves": {}, "superseded_moves": [], "files": [], "skills": [], "reminders": [],
                          "inbox": [], "reverse_moves": {}})

    @classmethod
    def load(cls, path: Path) -> "Manifest":
        return cls(path, json.loads(path.read_text(encoding="utf-8")))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def record(self, kind: str, rec: Dict[str, Any]) -> Dict[str, Any]:
        """Append an intent record to `kind` and save it, before the write it describes."""
        self.data.setdefault(kind, []).append(rec)
        self.save()
        return rec

    @property
    def moves(self) -> Dict[str, Dict[str, Any]]:
        return self.data["moves"]

    def moved_map(self) -> Dict[str, str]:
        """The moves that landed: old path -> new path."""
        return {src: rec["dst"] for src, rec in self.moves.items() if rec.get("state") == "moved"}

    def inverse_map(self) -> Dict[str, str]:
        """The moves that landed, new path -> old path (the reverse's link rewrite)."""
        return {dst: src for src, dst in self.moved_map().items()}


def manifest_path(out_dir: Path, user_id: str) -> Path:
    return out_dir / f"manifest-{user_id[:12]}.json"


# ------------------------------------------------------------------------------------------------ the plan (M1, M2)

@dataclass
class Plan:
    user_id: str
    account_id: str
    projects: FrozenSet[str]
    live: Dict[str, WorkspaceEntry]
    notes: List[AgentNote]
    moves: List[Tuple[str, str]]                 # (source, destination), in M3 order
    # The links follow these moves: in a dry run every planned move not skipped; in an apply the moves that landed.
    moved: Dict[str, str]
    hard: List[str] = field(default_factory=list)
    report: Dict[str, Any] = field(default_factory=dict)


def _order(path: str) -> Tuple[int, str]:
    """M3 order: `projects/cases/` first, then the other non-project folders, then top-level files."""
    rest = path[len(PROJECTS_ROOT):]
    if rest.startswith("cases/"):
        return 0, path
    return (1 if "/" in rest else 2), path


def _bare(value: Optional[str]) -> str:
    value = value or ""
    return value[len(WORKSPACE_REF_PREFIX):] if value.startswith(WORKSPACE_REF_PREFIX) else value


def _note_refs(note: AgentNote) -> set:
    refs = referenced_paths(f"{note.text}\n{note.instruction}")
    if note.workspace_file:
        refs.add(_bare(note.workspace_file))
    return refs


def _f9_overrides(sources: Sequence[str], notes: Sequence[AgentNote], projects: FrozenSet[str],
                  live: Dict[str, WorkspaceEntry], report: Dict[str, Any]) -> Dict[str, str]:
    """F9: a top-level `projects/<name>` that only one project y's reminders use goes to `projects/<y>/<name>`. When
    the project already holds a file at that path, or it is a path the fold or the owner keeps, the file goes to
    `cases/` as any other (reported)."""
    overrides: Dict[str, str] = {}
    f9: List[Dict[str, Any]] = []
    for src in sources:
        if "/" in src[len(PROJECTS_ROOT):]:
            continue
        users = [n for n in notes if src in _note_refs(n)]
        slugs = {n.project_slug for n in users}
        if not users or len(slugs) != 1:
            continue
        slug = next(iter(slugs))
        if slug is None or slug not in projects:
            continue
        home = reminder_home(src, slug)
        note = None
        if home is None:
            note = "a path the project's fold or owner keeps: goes to cases/"
        elif home in live:
            note, home = f"the project already holds {home}: goes to cases/", None
        f9.append({"path": src, "project": slug, "to": home, "reminders": [n.note_id for n in users], "note": note})
        if home:
            overrides[src] = home
    report["f9"] = f9
    return overrides


async def preflight(deps: Deps, user_id: str, account_id: str, manifest: Optional[Manifest]) -> Plan:
    """M1: read everything once, compute the M2 plan, the hard hits and the M1.3 lists. Writes nothing."""
    projects = frozenset(p.slug for p in await deps.projects.list_projects(user_id))
    live = {e.path: e for e in await deps.store.list(user_id, "") if e.live}
    notes = list(await deps.notes.list_active_notes(user_id, EPOCH))
    report: Dict[str, Any] = {"user_id": user_id, "account_id": account_id, "projects": sorted(projects)}
    hard: List[str] = []
    if "cases" in projects:
        hard.append("a project named cases exists: its folder would collide with cases/")

    sources = sorted((p for p in live if map_old_path(p, projects, workspace_kind(p)) is not None), key=_order)
    overrides = _f9_overrides(sources, notes, projects, live, report)
    moves = [(src, map_old_path(src, projects, workspace_kind(src), overrides) or "") for src in sources]
    records = manifest.moves if manifest else {}

    by_destination: Dict[str, List[str]] = {}
    for src, dst in moves:
        by_destination.setdefault(dst, []).append(src)
        problem = destination_problem(dst)
        if problem:
            hard.append(f"{src} -> {dst}: the destination is {problem}")
        rec = records.get(src)
        if in_flight(rec) and rec is not None and rec.get("dst") != dst:
            hard.append(f"{src}: a move to {rec.get('dst')} is in flight, the plan now says {dst}")
    for dst, srcs in sorted(by_destination.items()):
        if len(srcs) > 1:
            hard.append(f"{', '.join(srcs)} all map to {dst}")

    def ours(src: str, dst: str) -> bool:
        return live[dst].fire == MOVE_FIRE and in_flight(records.get(src), dst)

    taken = [{"source": src, "destination": dst} for src, dst in moves if dst in live and not ours(src, dst)]
    resumed = [src for src, dst in moves if dst in live and ours(src, dst)]
    skipped = {t["source"] for t in taken}
    moved = {**(manifest.moved_map() if manifest else {}), **{s: d for s, d in moves if s not in skipped}}

    report["hard"] = hard
    report["moves"] = [{"source": s, "destination": d} for s, d in moves]
    report["taken_destinations"] = taken
    report["resumed"] = resumed
    report["e_counts"] = {
        "sources": len(moves),
        "top_level": sum(1 for s, _ in moves if "/" not in s[len(PROJECTS_ROOT):]),
        "non_project_folders": sum(1 for s, _ in moves if "/" in s[len(PROJECTS_ROOT):]),
        "binaries": sum(1 for s, _ in moves if workspace_kind(s) == "binary"),
        "f9_into_project": len(overrides),
        "taken_destinations": len(taken),
    }
    plan = Plan(user_id=user_id, account_id=account_id, projects=projects, live=live, notes=notes, moves=moves,
                moved=moved, hard=hard, report=report)
    _reminder_lists(plan)
    await _project_file_links(deps, plan)
    await _inbox_list(deps, plan)
    return plan


def _reminder_lists(plan: Plan) -> None:
    """M1.3 (a) and (b)."""
    a: List[Dict[str, Any]] = []
    b: List[Dict[str, Any]] = []
    for n in plan.notes:
        path = _bare(n.workspace_file)
        folder = path_project(path) if path else None
        if folder in plan.projects and n.project_slug != folder:
            a.append({"note_id": n.note_id, "text": n.text, "workspace_file": n.workspace_file,
                      "project_slug": n.project_slug})
        if n.project_slug is None:
            continue
        own = f"{PROJECTS_ROOT}{n.project_slug}/"
        after = _bare(rewrite_path_value(path, plan.projects, plan.moved) or path) if path else ""
        outside_refs = sorted({
            m.group(1).rstrip(".") for m in _WORKSPACE_TOKEN.finditer(
                rewrite_references(f"{n.text}\n{n.instruction}", plan.projects, plan.moved).text)
            if not m.group(1).startswith(own)})
        if (after and not after.startswith(own)) or outside_refs:
            b.append({"note_id": n.note_id, "project_slug": n.project_slug, "text": n.text,
                      "workspace_file_after_move": after or None, "workspace_refs_outside": outside_refs})
    plan.report["a_reminders_on_project_files"] = a
    plan.report["b_project_reminders_outside_folder"] = b


async def _read_text(deps: Deps, user_id: str, path: str) -> Optional[Tuple[str, WorkspaceEntry]]:
    try:
        blob = await deps.store.read(user_id, path)
        return blob.data.decode("utf-8"), blob.entry
    except (FileNotFoundError, UnicodeDecodeError, WorkspaceRefused):
        return None


async def _project_file_links(deps: Deps, plan: Plan) -> None:
    """M1.3 (c): links to moved paths inside live project files (counted, never rewritten)."""
    files: List[Dict[str, Any]] = []
    for path, entry in sorted(plan.live.items()):
        if path_project(path) not in plan.projects or workspace_kind(path) != "text":
            continue
        read = await _read_text(deps, plan.user_id, path)
        if read is None:
            continue
        rewrite = rewrite_references(read[0], plan.projects, plan.moved)
        if rewrite.changed:
            files.append({"path": path, "links": len(rewrite.changes)})
    plan.report["c_project_file_links"] = {"total": sum(f["links"] for f in files), "files": files}


def _handover_destination(slug: str, item_id: str, source: str) -> str:
    """Where T8c keeps an inbox item's copy: text under `inbox/`, outside content under `inbox/outside/`, a binary
    under `files/`, named `<id8>-<name>`. A source the move put inside the project's own folder (F9) needs no copy:
    the item names it where it is."""
    if source.startswith(f"{PROJECTS_ROOT}{slug}/"):
        return source
    name = f"{item_id[:8]}-{source.rsplit('/', 1)[-1]}"
    if workspace_kind(source) == "binary":
        return f"{PROJECTS_ROOT}{slug}/files/{name}"
    if is_outside_content(source):
        return f"{PROJECTS_ROOT}{slug}/inbox/outside/{name}"
    return f"{PROJECTS_ROOT}{slug}/inbox/{name}"


async def _waiting_items(deps: Deps, plan: Plan) -> List[Tuple[str, Any, str]]:
    """(slug, item, source path) of every waiting item whose workspace file is outside its project's folder."""
    found: List[Tuple[str, Any, str]] = []
    for slug in sorted(plan.projects):
        for item in await deps.inbox.list_open(plan.user_id, slug):
            ref = item.file_ref or ""
            if not ref.startswith(WORKSPACE_REF_PREFIX):
                continue
            path = ref[len(WORKSPACE_REF_PREFIX):]
            if not path.startswith(f"{PROJECTS_ROOT}{slug}/"):
                found.append((slug, item, path))
    return found


async def _inbox_list(deps: Deps, plan: Plan) -> None:
    """M1.3 (d)."""
    plan.report["d_inbox_items_outside_target"] = [
        {"project": slug, "item_id": item.item_id, "file_ref": item.file_ref,
         "copy_to": _handover_destination(slug, item.item_id, plan.moved.get(path, path))}
        for slug, item, path in await _waiting_items(deps, plan)]


# ------------------------------------------------------------------------------------------------ M3: one move

def _rewritable(entry: WorkspaceEntry) -> bool:
    """A file whose links may be rewritten: text, not kept by code, not outside content, not a background write."""
    return (workspace_kind(entry.path) == "text" and not entry.read_only and not is_outside_content(entry.path)
            and not is_code_owned_path(entry.path) and not entry.origin.startswith("background:"))


async def _live(store: Any, user_id: str, path: str) -> Optional[WorkspaceEntry]:
    return next((e for e in await store.list(user_id, path) if e.live), None)


Rewriter = Callable[[WorkspaceEntry, bytes], Tuple[bytes, list]]


async def move_one(store: Any, user_id: str, src: str, dst: str, rec: Dict[str, Any], save: Callable[[], None],
                   *, deleted_by: str, accept: Optional[Callable[[WorkspaceBlob], bool]] = None,
                   rewrite: Optional[Rewriter] = None) -> str:
    """Move `src` to `dst` (put, then delete the source with the move's note), resumable by F2. A live destination is
    this script's own put only when it is stamped `MOVE_FIRE` AND `rec` is a move to `dst` in flight; any other live
    destination is "taken". `accept` may refuse the source as read (the reverse: changed since the move). Returns the
    state: moved, taken, destination_changed, changed_since, put_conflict, delete_conflict, source_gone, too_large."""
    def done(state: str) -> str:
        rec["state"] = state
        save()
        return state

    if rec.get("dst") != dst:
        if in_flight(rec):
            return "destination_changed"
        rec["dst"] = dst
    dst_live = await _live(store, user_id, dst)
    if dst_live is not None and not (dst_live.fire == MOVE_FIRE and in_flight(rec, dst)):
        logger.warning("[CasesMove] %s: %s holds a file this move did not write; skipped", user_id[:8], dst)
        return done("taken")
    try:
        blob = await store.read(user_id, src)
    except FileNotFoundError:
        return done("source_gone")
    except WorkspaceRefused:
        return done("too_large")
    if accept is not None and not accept(blob):
        return done("changed_since")
    generation = blob.entry.generation
    if dst_live is None or rec.get("src_generation") != generation:
        data, changes = rewrite(blob.entry, blob.data) if rewrite else (blob.data, [])
        rec.update(src_generation=generation, changes=changes, dst_sha=sha(data))
        done("putting")
        meta = WorkspaceWriteMeta(origin=blob.entry.origin, fire=MOVE_FIRE, read_only=blob.entry.read_only)
        try:
            put = await store.put(user_id, dst, data, meta, dst_live.generation if dst_live else 0)
        except WorkspaceConflict:
            logger.warning("[CasesMove] %s: %s changed under the put; re-run", user_id[:8], dst)
            return done("put_conflict")
        rec["dst_generation"] = put.generation
        done("put")
    elif rec.get("dst_generation") is None:
        rec["dst_generation"] = dst_live.generation       # the put landed before the crash that lost its answer
    try:
        await store.delete(user_id, src, generation, WorkspaceDeleteMeta(deleted_by=deleted_by, renamed_to=dst))
    except WorkspaceConflict:
        logger.warning("[CasesMove] %s: %s changed before its delete; skipped, re-run moves its current bytes",
                       user_id[:8], src)
        return done("delete_conflict")
    except FileNotFoundError:
        return done("source_gone")
    logger.info("[CasesMove] %s: %s -> %s", user_id[:8], src, dst)
    return done("moved")


async def apply_moves(deps: Deps, plan: Plan, manifest: Manifest) -> Dict[str, List[str]]:
    """M3, byte for byte: the links inside the moved files are rewritten by M4 once every move has landed, so that
    a file's links follow only moves that happened, whatever the order."""
    outcomes: Dict[str, List[str]] = {}
    for src, dst in plan.moves:
        rec = manifest.moves.get(src)
        if rec is not None and rec.get("state") == "moved":
            # A file at the old path again, after a finished move: a new move; the old record is kept aside.
            manifest.data.setdefault("superseded_moves", []).append({"src": src, **rec})
            rec = None
        if rec is None or not in_flight(rec):
            rec = {"dst": dst}
            manifest.moves[src] = rec
        state = await move_one(deps.store, plan.user_id, src, dst, rec, manifest.save, deleted_by=MOVE_ORIGIN)
        outcomes.setdefault(state, []).append(src)
    return outcomes


# ------------------------------------------------------------------------------------------------ M4: references

async def rewrite_files(deps: Deps, plan: Plan, manifest: Optional[Manifest]) -> Dict[str, Any]:
    """Live text files in references/, scratch/, cases/ and the moves' destinations (a moved file's own links):
    rewritten under a generation precondition, origin kept, `fire` stamped `MOVE_REFS_FIRE`. Skipped: read-only,
    outside content, code-owned, any background write. A dry run reads the planned sources in place of their
    destinations."""
    changed: List[Dict[str, Any]] = []
    conflicts: List[str] = []
    unknown: List[Dict[str, str]] = []
    moved_into = {dst: src for src, dst in manifest.moved_map().items()} if manifest else {}
    extra = set(moved_into) if manifest else {src for src, _ in plan.moves if src in plan.moved}
    # A move still in flight (a delete conflict) finishes on a re-run only while its destination is its own put.
    pending = {r["dst"] for r in manifest.moves.values() if in_flight(r)} if manifest else set()
    entries = [e for e in await deps.store.list(plan.user_id, "")
               if e.live and (e.path.startswith(REWRITE_ROOTS) or e.path in extra)]
    for entry in sorted(entries, key=lambda e: e.path):
        if not _rewritable(entry) or entry.path in pending:
            continue
        read = await _read_text(deps, plan.user_id, entry.path)
        if read is None:
            continue
        text, current = read
        result = rewrite_references(text, plan.projects, plan.moved)
        unknown.extend({"where": current.path, "token": t} for t in result.unknown)
        if not result.changed:
            continue
        changes = [list(c) for c in result.changes]
        changed.append({"path": current.path, "changes": changes})
        if manifest is None:
            continue
        after = result.text.encode("utf-8")
        move_src = moved_into.get(current.path)
        rec = {"path": current.path, "move_src": move_src, "before_generation": current.generation,
               "before_sha": sha(text.encode("utf-8")), "after_sha": sha(after), "changes": changes,
               "state": "intent"}
        if move_src is not None:
            manifest.moves[move_src]["dst_sha"] = rec["after_sha"]
        manifest.record("files", rec)
        meta = WorkspaceWriteMeta(origin=current.origin, fire=MOVE_REFS_FIRE, read_only=current.read_only)
        try:
            put = await deps.store.put(plan.user_id, current.path, after, meta, current.generation)
        except WorkspaceConflict:
            rec["state"] = "conflict"
            manifest.save()
            conflicts.append(current.path)
            changed.pop()
            continue
        rec.update(state="done", after_generation=put.generation)
        if move_src is not None:
            manifest.moves[move_src]["dst_generation"] = put.generation
        manifest.save()
    return {"files": changed, "conflicts": conflicts, "unknown": unknown}


def _draft_code() -> str:
    return f"cm{secrets.token_hex(3)}"


async def _save_skill(deps: Deps, user_id: str, account_id: str, skill: Skill, body: str,
                      changed_files: Dict[str, str]) -> Optional[int]:
    """A new current version of `skill` (read at `skill.version`) with `body` and `changed_files` (path -> content):
    SKILL.md alone through `save_version`; any other file through `create_draft(staged=…)` then
    `save_version(draft_code=…)`. The current version is read again right before the save: None, nothing saved, when
    it moved on since `skill` was read."""
    async def unchanged() -> bool:
        current = await deps.skills.get_current(user_id, skill.name)
        return current is not None and current.version == skill.version

    if not changed_files:
        if not await unchanged():
            return None
        return int(await deps.skills.save_version(user_id, account_id, skill.model_copy(update={"body": body}),
                                                  cap=MAX_CUSTOM_SKILLS_PER_USER))
    manifest = merge_manifest(skill.files, sorted(changed_files.items()))
    full = Skill(name=skill.name, description=skill.description, body=body, files=manifest,
                 project_types=skill.project_types)
    staged = {sha256_text(content): content for content in changed_files.values()}
    for _ in range(10):
        code = _draft_code()
        if await deps.skills.create_draft(user_id, code, full, staged=staged):
            if not await unchanged():
                return None
            return int(await deps.skills.save_version(user_id, account_id, full, cap=MAX_CUSTOM_SKILLS_PER_USER,
                                                      draft_code=code))
    raise RuntimeError(f"no free draft code for skill {skill.name}")


async def _skill_files(deps: Deps, user_id: str, skill: Skill) -> Dict[str, str]:
    files: Dict[str, str] = {}
    for f in skill.files:
        content = await deps.skills.get_file(user_id, skill.name, f.sha256)
        if content is not None:
            files[f.path] = content
    return files


async def rewrite_skills(deps: Deps, plan: Plan, manifest: Optional[Manifest]) -> Dict[str, Any]:
    """The owner's personal skills at their current version (no drafts): body and files."""
    changed: List[Dict[str, Any]] = []
    skipped: List[str] = []
    unknown: List[Dict[str, str]] = []
    for skill in await deps.skills.list_current(plan.user_id):
        body = rewrite_references(skill.body, plan.projects, plan.moved)
        unknown.extend({"where": f"skill:{skill.name}", "token": t} for t in body.unknown)
        before_files: Dict[str, str] = {}
        after_files: Dict[str, str] = {}
        changes = [list(c) for c in body.changes]
        for path, content in (await _skill_files(deps, plan.user_id, skill)).items():
            result = rewrite_references(content, plan.projects, plan.moved)
            unknown.extend({"where": f"skill:{skill.name}/{path}", "token": t} for t in result.unknown)
            if result.changed:
                before_files[path], after_files[path] = content, result.text
                changes.extend(list(c) for c in result.changes)
        if not changes:
            continue
        changed.append({"name": skill.name, "changes": changes})
        if manifest is None:
            continue
        rec = manifest.record("skills", {
            "name": skill.name, "before_version": skill.version, "state": "intent",
            "before": {"body": skill.body, "files": before_files},
            "after": {"body": body.text, "files": after_files},
            "change_note": "workspace paths moved to cases/: " + ", ".join(sorted({c[0] for c in changes}))})
        version = await _save_skill(deps, plan.user_id, plan.account_id, skill, body.text, after_files)
        if version is None:
            rec["state"] = "skipped_changed"
            manifest.save()
            changed.pop()
            skipped.append(skill.name)
            continue
        rec.update(state="done", after_version=version)
        manifest.save()
        logger.info("[CasesMove] %s: skill %s v%s -> v%s", plan.user_id[:8], skill.name, skill.version, version)
    return {"skills": changed, "skipped": skipped, "unknown": unknown}


def _note_rewrite(note: AgentNote, plan: Plan, unknown: List[Dict[str, str]]) -> Tuple[Dict[str, str],
                                                                                        Dict[str, str]]:
    before: Dict[str, str] = {}
    after: Dict[str, str] = {}
    if note.workspace_file:
        new = rewrite_path_value(note.workspace_file, plan.projects, plan.moved)
        if new is not None:
            before["workspace_file"], after["workspace_file"] = note.workspace_file, new
    for name in ("text", "instruction"):
        value = getattr(note, name) or ""
        result = rewrite_references(value, plan.projects, plan.moved)
        unknown.extend({"where": f"reminder:{note.note_id}.{name}", "token": t} for t in result.unknown)
        if result.changed:
            before[name], after[name] = value, result.text
    return before, after


async def rewrite_reminders(deps: Deps, plan: Plan, manifest: Optional[Manifest]) -> Dict[str, Any]:
    """Every reminder (active and paused): `workspace_file`, `text`, `instruction`. In an apply each reminder is read
    again right before its write and rewritten from that value (the port has no compare-and-set)."""
    changed: List[Dict[str, Any]] = []
    unknown: List[Dict[str, str]] = []
    for listed in plan.notes:
        note = listed if manifest is None else await deps.notes.get_note(plan.user_id, listed.note_id)
        if note is None:
            continue
        before, after = _note_rewrite(note, plan, unknown)
        if not after:
            continue
        changed.append({"note_id": note.note_id, "after": after})
        if manifest is None:
            continue
        rec = manifest.record("reminders", {"note_id": note.note_id, "before": before, "after": after,
                                            "state": "intent"})
        await deps.notes.update_note(NoteUpdate(note_id=note.note_id, user_id=plan.user_id, **after))
        rec["state"] = "done"
        manifest.save()
    return {"reminders": changed, "unknown": unknown}


# ------------------------------------------------------------------------------------------------ M5: inbox items

async def copy_inbox_files(deps: Deps, plan: Plan, manifest: Optional[Manifest]) -> Dict[str, Any]:
    """Each waiting item whose workspace file is outside its project's folder gets T8c's copy (origin
    `background:inbox-handover:{item_id}`, a file of that origin reused) and its `file_ref` names the copy."""
    done: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    for slug, item, path in await _waiting_items(deps, plan):
        source = plan.moved.get(path, path)
        target = _handover_destination(slug, item.item_id, source)
        entry = {"project": slug, "item_id": item.item_id, "source": source, "copy": target}
        problem = destination_problem(target)
        if problem:
            skipped.append({**entry, "why": f"copy path {problem}"})
            continue
        if manifest is None:
            done.append(entry)
            continue
        new_ref = WORKSPACE_REF_PREFIX + target
        rec = manifest.record("inbox", {"project": slug, "item_id": item.item_id, "before": item.file_ref,
                                        "after": new_ref, "copy": target, "state": "intent"})

        def skip(why: str) -> None:
            rec["state"] = "skipped"
            manifest.save()
            skipped.append({**entry, "why": why})

        origin = HANDOVER_ORIGIN.format(item_id=item.item_id)
        existing = await _live(deps.store, plan.user_id, target)
        if target == source:
            if existing is None:
                skip("the source does not exist")
                continue
        elif existing is not None and existing.origin != origin:
            skip("the copy path holds a file of another origin")
            continue
        if existing is None:
            try:
                blob = await deps.store.read(plan.user_id, source)
            except (FileNotFoundError, WorkspaceRefused):
                skip("the source does not exist")
                continue
            try:
                existing = await deps.store.put(plan.user_id, target, blob.data, WorkspaceWriteMeta(origin=origin), 0)
            except WorkspaceConflict:
                skip("the copy path changed meanwhile; re-run")
                continue
        if not await deps.inbox_refs.set_file_ref(plan.user_id, slug, item.item_id, item.file_ref, new_ref):
            skip("the item changed or left the inbox meanwhile")
            continue
        rec.update(state="done", copy_generation=existing.generation)
        manifest.save()
        done.append(entry)
    return {"items": done, "skipped": skipped}


# ------------------------------------------------------------------------------------------------ one user

async def run_user(deps: Deps, plan: Plan, apply: bool, manifest: Optional[Manifest]) -> Dict[str, Any]:
    """M3-M5 for one user whose preflight has no hard hit (a dry run computes the same, writing nothing)."""
    report = plan.report
    if apply:
        assert manifest is not None and not plan.hard
        report["move_outcomes"] = await apply_moves(deps, plan, manifest)
        plan.moved = manifest.moved_map()           # links follow only the moves that landed
    target = manifest if apply else None
    report["m4_files"] = await rewrite_files(deps, plan, target)
    report["m4_skills"] = await rewrite_skills(deps, plan, target)
    report["m4_reminders"] = await rewrite_reminders(deps, plan, target)
    report["m5_inbox"] = await copy_inbox_files(deps, plan, target)
    return report


def _skips(report: Dict[str, Any]) -> int:
    outcomes = report.get("move_outcomes", {})
    return (sum(len(v) for k, v in outcomes.items() if k != "moved") + len(report["m4_files"]["conflicts"])
            + len(report["m4_skills"]["skipped"]) + len(report["m5_inbox"]["skipped"])
            + len(report["taken_destinations"]))


# ------------------------------------------------------------------------------------------------ M7: reverse

def _inverse_rewriter(inverse: Dict[str, str]) -> Rewriter:
    def rewrite(entry: WorkspaceEntry, data: bytes) -> Tuple[bytes, list]:
        if not _rewritable(entry):
            return data, []
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return data, []
        result = revert_references(text, inverse)
        return result.text.encode("utf-8"), [list(c) for c in result.changes]
    return rewrite


class _Tally:
    def __init__(self, report: Dict[str, Any]) -> None:
        self.report = report

    def reverted(self, kind: str, n: int = 1) -> None:
        counts = self.report["reverted"]
        counts[kind] = counts.get(kind, 0) + n

    def links(self, kind: str, what: str, why: str = "changed since the move") -> None:
        self.report["links_reverted"].append({"kind": kind, "what": what, "why": why})

    def kept(self, kind: str, what: str, why: str) -> None:
        self.report["not_reverted"].append({"kind": kind, "what": what, "why": why})


PARTLY = "not every file it names went back"


async def _lineage_generation(store: Any, user_id: str, rec: Dict[str, Any]) -> Optional[int]:
    """The live generation at a landed move's destination when it descends from this script's write there with no
    delete in between (later edits are the file's own: F10); None when the destination is missing or was deleted
    and created again (another file under the same name)."""
    put_generation = rec.get("dst_generation")
    if put_generation is None:
        return None
    versions = sorted((v for v in await store.list(user_id, rec["dst"], include_versions=True)
                       if v.generation >= put_generation), key=lambda v: v.generation)
    if not versions or not versions[-1].live or any(v.deleted_by for v in versions[:-1]):
        return None
    if versions[0].generation == put_generation and versions[0].fire not in (MOVE_FIRE, MOVE_REFS_FIRE):
        return None
    return versions[-1].generation


async def _move_files_back(deps: Deps, user_id: str, manifest: Manifest, tally: _Tally) -> None:
    """Each landed move goes back, byte for byte, while its new path descends from this script's write there; its
    later edits go with it (F10). A second reverse skips what already went back."""
    back_moves: Dict[str, Dict[str, Any]] = manifest.data.setdefault("reverse_moves", {})
    for src, rec in reversed(list(manifest.moves.items())):
        if rec.get("state") != "moved":
            tally.kept("move", src, f"the move did not finish ({rec.get('state')})")
            continue
        if rec.get("reversed"):
            continue
        generation = await _lineage_generation(deps.store, user_id, rec)
        if generation is None:
            tally.kept("move", src, "its new path is missing, or was deleted and created again since the move")
            continue

        def ours(blob: WorkspaceBlob, generation: int = generation) -> bool:
            return blob.entry.generation == generation

        back = manifest.data["reverse_moves"].get(rec["dst"])
        if back is None or not in_flight(back):
            back = back_moves[rec["dst"]] = {"dst": src}
        state = await move_one(deps.store, user_id, rec["dst"], src, back, manifest.save,
                               deleted_by=MOVE_BACK_ORIGIN, accept=ours)
        if state == "moved":
            rec["reversed"] = True
            manifest.save()
            tally.reverted("moves")
        else:
            tally.kept("move", src, "changed during the reverse: left at its new path" if state == "changed_since"
                       else state)
    for rec in manifest.data.get("superseded_moves", []):
        tally.kept("move", rec["src"], f"superseded by a later move; still at {rec['dst']}")


async def _put_back_links(deps: Deps, user_id: str, path: str, inverse: Dict[str, str]) -> None:
    """The links inside a file that went back, through the moves that went back."""
    live = await _live(deps.store, user_id, path)
    if live is None:
        return
    try:
        blob = await deps.store.read(user_id, path)
    except (FileNotFoundError, WorkspaceRefused):
        return
    data, changes = _inverse_rewriter(inverse)(blob.entry, blob.data)
    if not changes:
        return
    meta = WorkspaceWriteMeta(origin=blob.entry.origin, fire=blob.entry.fire, read_only=blob.entry.read_only)
    try:
        await deps.store.put(user_id, path, data, meta, blob.entry.generation)
    except WorkspaceConflict:
        logger.warning("[CasesMove] %s: %s changed while its links were put back", user_id[:8], path)


async def _reverse_inbox(deps: Deps, user_id: str, manifest: Manifest, tally: _Tally) -> None:
    landed, gone_back = manifest.moved_map(), set(manifest.inverse_map().values())
    for rec in reversed(manifest.data["inbox"]):
        if rec.get("reversed"):
            continue
        before = _bare(rec["before"])
        if before in landed and before not in gone_back:
            tally.kept("inbox", rec["item_id"], "its file did not go back")
            continue
        if await deps.inbox_refs.set_file_ref(user_id, rec["project"], rec["item_id"], rec["after"], rec["before"]):
            tally.reverted("inbox")
        elif rec.get("state") == "done":
            tally.kept("inbox", rec["item_id"], "the item changed or left the inbox")
        rec["reversed"] = True
        manifest.save()


async def _reverse_reminders(deps: Deps, user_id: str, manifest: Manifest, inverse: Dict[str, str],
                             tally: _Tally) -> None:
    """Each field's links to files that went back go back; a field changed since the move keeps its change."""
    for rec in reversed(manifest.data["reminders"]):
        note = await deps.notes.get_note(user_id, rec["note_id"])
        if note is None:
            tally.kept("reminder", rec["note_id"], "the reminder is gone")
            continue
        back: Dict[str, str] = {}
        for name, after in rec["after"].items():
            current = getattr(note, name) or ""
            undone = (revert_path_value(current, inverse) if name == "workspace_file"
                      else revert_references(current, inverse).text)
            result = undone if undone is not None else current
            if result != current:
                back[name] = result
            what = f"{rec['note_id']}.{name}"
            if current != after:
                if result != current:
                    tally.links("reminder", what)
                elif current != rec["before"][name]:
                    tally.kept("reminder", what, "changed since the move")
            elif result != rec["before"][name]:
                tally.kept("reminder", what, PARTLY)
        if back:
            await deps.notes.update_note(NoteUpdate(note_id=rec["note_id"], user_id=user_id, **back))
            tally.reverted("reminder_fields", len(back))


async def _reverse_skills(deps: Deps, user_id: str, account_id: str, manifest: Manifest, inverse: Dict[str, str],
                          tally: _Tally) -> None:
    for rec in reversed(manifest.data["skills"]):
        if rec.get("state") == "skipped_changed" or rec.get("reversed"):
            continue
        current = await deps.skills.get_current(user_id, rec["name"])
        if current is None:
            tally.kept("skill", rec["name"], "the skill is gone")
            continue
        files = await _skill_files(deps, user_id, current)
        after = rec["after"]
        as_written = current.body == after["body"] and all(files.get(p) == c for p, c in after["files"].items())
        body = revert_references(current.body, inverse).text
        changed = {p: revert_references(c, inverse).text for p, c in files.items()}
        changed = {p: c for p, c in changed.items() if c != files[p]}
        if body == current.body and not changed:
            tally.kept("skill", rec["name"], PARTLY if as_written else "changed since the move")
            continue
        if await _save_skill(deps, user_id, account_id, current, body, changed) is None:
            tally.kept("skill", rec["name"], "changed during the reverse")
            continue
        rec["reversed"] = True
        manifest.save()
        whole = as_written and body == rec["before"]["body"] and all(
            changed.get(p, files.get(p)) == c for p, c in rec["before"]["files"].items())
        if whole:
            tally.reverted("skills")
        else:
            tally.links("skill", rec["name"], "changed since the move" if not as_written else PARTLY)


async def _reverse_files(deps: Deps, user_id: str, manifest: Manifest, inverse: Dict[str, str],
                         tally: _Tally) -> None:
    """M4 records of files that did not move (a moved file's links go back with the file)."""
    for rec in reversed(manifest.data["files"]):
        if rec.get("move_src") or rec.get("state") not in ("intent", "done") or rec.get("reversed"):
            continue
        try:
            blob = await deps.store.read(user_id, rec["path"])
        except (FileNotFoundError, WorkspaceRefused):
            tally.kept("file", rec["path"], "the file is gone")
            continue
        undone, changes = _inverse_rewriter(inverse)(blob.entry, blob.data)
        data, how, why = undone, "links", "changed since the move"
        if sha(blob.data) == rec["after_sha"]:
            why = PARTLY
            if sha(undone) == rec["before_sha"]:
                try:
                    data = (await deps.store.read(user_id, rec["path"], generation=rec["before_generation"])).data
                    how = "reverted"
                except FileNotFoundError:
                    why = "the old version is gone"
        if how == "links" and not changes:
            tally.kept("file", rec["path"], why)
            continue
        meta = WorkspaceWriteMeta(origin=blob.entry.origin, fire=MOVE_REFS_FIRE, read_only=blob.entry.read_only)
        try:
            await deps.store.put(user_id, rec["path"], data, meta, blob.entry.generation)
        except WorkspaceConflict:
            tally.kept("file", rec["path"], "changed during the reverse")
            continue
        rec["reversed"] = True
        manifest.save()
        if how == "reverted":
            tally.reverted("files")
        else:
            tally.links("file", rec["path"], why)


async def reverse(deps: Deps, manifest: Manifest) -> Dict[str, Any]:
    """Undo the manifest's entries only: the moves first, then the references, through the moves that went back. A
    file goes back while its new path descends from this script's write there (its later edits go with it, F10), and
    its links to files that went back go back with it. A reference changed since the move keeps the change, with its
    links to files that went back put back."""
    user_id, account_id = manifest.data["user_id"], manifest.data["account_id"]
    report: Dict[str, Any] = {"user_id": user_id, "reverted": {}, "links_reverted": [], "not_reverted": []}
    tally = _Tally(report)

    await _move_files_back(deps, user_id, manifest, tally)
    inverse = {rec["dst"]: src for src, rec in manifest.moves.items() if rec.get("reversed")}
    for src in inverse.values():
        await _put_back_links(deps, user_id, src, inverse)
    await _reverse_inbox(deps, user_id, manifest, tally)
    await _reverse_reminders(deps, user_id, manifest, inverse, tally)
    await _reverse_skills(deps, user_id, account_id, manifest, inverse, tally)
    await _reverse_files(deps, user_id, manifest, inverse, tally)

    destinations = {rec["dst"] for rec in manifest.moves.values()}
    report["cases_files_not_in_manifest"] = sorted(
        e.path for e in await deps.store.list(user_id, "cases/") if e.live and e.path not in destinations)
    cutover = datetime.fromisoformat(manifest.data["started_at"])
    report["reminders_after_cutover_naming_cases"] = [
        {"note_id": n.note_id, "text": n.text, "workspace_file": n.workspace_file}
        for n in await deps.notes.list_active_notes(user_id, EPOCH)
        if n.created_at > cutover and any(_CASES_TOKEN.search(v or "")
                                          for v in (n.workspace_file, n.instruction, n.text))]
    return report


# ------------------------------------------------------------------------------------------------ driver

def _write_report(out_dir: Path, user_id: str, mode: str, report: Dict[str, Any], now: datetime) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"report-{user_id[:12]}-{mode}-{now.strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return path


def _summary(user_id: str, report: Dict[str, Any]) -> str:
    counts = report.get("e_counts", {})
    parts = [f"user {user_id[:8]}:", *(f"{k}={v}" for k, v in counts.items()),
             f"hard={len(report.get('hard', []))}",
             f"a={len(report.get('a_reminders_on_project_files', []))}",
             f"b={len(report.get('b_project_reminders_outside_folder', []))}",
             f"c={report.get('c_project_file_links', {}).get('total', 0)}",
             f"d={len(report.get('d_inbox_items_outside_target', []))}"]
    if "m4_files" in report:
        parts += [f"m4_files={len(report['m4_files']['files'])}", f"m4_skills={len(report['m4_skills']['skills'])}",
                  f"m4_reminders={len(report['m4_reminders']['reminders'])}",
                  f"m5_items={len(report['m5_inbox']['items'])}",
                  f"unknown_tokens={sum(len(report[k]['unknown']) for k in ('m4_files', 'm4_skills', 'm4_reminders'))}"]
    if "move_outcomes" in report:
        parts.append("moves:" + ",".join(f"{k}={len(v)}" for k, v in sorted(report["move_outcomes"].items())))
    return " ".join(parts)


async def run(deps: Deps, users: Sequence[Tuple[str, str]], mode: str, out_dir: Path,
              emit: Callable[[str], None] = print, reverse_manifest: Optional[Path] = None) -> int:
    """The whole run; returns the exit code."""
    now = deps.now()
    if mode == "reverse":
        assert reverse_manifest is not None
        manifest = Manifest.load(reverse_manifest)
        report = await reverse(deps, manifest)
        emit(f"reverse {manifest.data['user_id'][:8]}: reverted {report['reverted']} "
             f"not_reverted={len(report['not_reverted'])} "
             f"cases_files_not_in_manifest={len(report['cases_files_not_in_manifest'])} "
             f"reminders_naming_cases={len(report['reminders_after_cutover_naming_cases'])} "
             f"report: {_write_report(out_dir, manifest.data['user_id'], 'reverse', report, now)}")
        return EXIT_SKIPPED if report["not_reverted"] else EXIT_OK

    apply = mode == "apply"
    plans: List[Tuple[Plan, Optional[Manifest]]] = []
    for user_id, account_id in users:
        path = manifest_path(out_dir, user_id)
        manifest = Manifest.load_or_new(path, user_id, account_id, now) if (apply or path.exists()) else None
        plans.append((await preflight(deps, user_id, account_id, manifest), manifest))
    hard = [p for p, _ in plans if p.hard]
    for plan in hard:
        emit(f"HARD HIT user {plan.user_id[:8]}: " + "; ".join(plan.hard))
    if apply and hard:
        for plan, _ in plans:
            _write_report(out_dir, plan.user_id, "preflight", plan.report, now)
        emit("nothing written: fix the hard hits and run again")
        return EXIT_HARD

    code = EXIT_OK
    for plan, manifest in plans:
        if plan.hard:
            report = plan.report
        else:
            report = await run_user(deps, plan, apply, manifest if apply else None)
            if _skips(report):
                code = max(code, EXIT_SKIPPED)
        written = _write_report(out_dir, plan.user_id, mode, report, now)
        emit(f"{_summary(plan.user_id, report)} report: {written}")
    return EXIT_HARD if hard else code


# ------------------------------------------------------------------------------------------------ the real wiring

def _build_live() -> Tuple[Deps, Any, Any]:
    from scripts._firestore import async_client
    from src.adapters.firestore_agent_note_adapter import FirestoreAgentNoteAdapter
    from src.adapters.firestore_project_inbox import FirestoreProjectInbox
    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.adapters.firestore_skill_repository import FirestoreSkillRepository
    from src.adapters.gcs_workspace_adapter import GcsWorkspaceAdapter
    from src.config.environment import EnvironmentConfig

    bucket = os.getenv("GCS_WORKSPACE_BUCKET", "")
    if not bucket:
        raise SystemExit("GCS_WORKSPACE_BUCKET is not set: run under scripts/with_secrets.py")
    env = EnvironmentConfig()
    db = async_client()
    deps = Deps(store=GcsWorkspaceAdapter(bucket), projects=FirestoreProjectStore(db, env.projects_collection),
                notes=FirestoreAgentNoteAdapter(db, env), skills=FirestoreSkillRepository(db, env),
                inbox=FirestoreProjectInbox(db, env.projects_collection),
                inbox_refs=InboxFileRefs(db, env.projects_collection))
    return deps, db, env


async def active_users(db: Any, users_collection: str) -> List[Tuple[str, str]]:
    """(user_id, account_id) of every stored user not marked inactive and holding an account."""
    found: List[Tuple[str, str]] = []
    async for snap in db.collection(users_collection).stream():
        data = snap.to_dict() or {}
        if data.get("is_active") is False or not data.get("account_id"):
            continue
        found.append((str(data.get("user_id") or snap.id), str(data["account_id"])))
    return sorted(found)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    who = parser.add_mutually_exclusive_group()
    who.add_argument("--all-active", action="store_true", help="every active user")
    who.add_argument("--user-id", help="one user (with --account-id)")
    parser.add_argument("--account-id", help="the user's account")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="read only (the default)")
    mode.add_argument("--apply", action="store_true", help="move and rewrite")
    mode.add_argument("--reverse", metavar="MANIFEST", type=Path, help="undo one user's manifest (M7)")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="manifests and reports (gitignored)")
    args = parser.parse_args()

    async def go() -> int:
        deps, db, env = _build_live()
        if args.reverse:
            return await run(deps, [], "reverse", args.out_dir, reverse_manifest=args.reverse)
        if args.all_active:
            users = await active_users(db, env.domain_users_collection)
        elif args.user_id and args.account_id:
            users = [(args.user_id, args.account_id)]
        else:
            parser.error("give --user-id and --account-id, or --all-active")
        return await run(deps, users, "apply" if args.apply else "dry-run", args.out_dir)

    sys.exit(asyncio.run(go()))


if __name__ == "__main__":
    main()
