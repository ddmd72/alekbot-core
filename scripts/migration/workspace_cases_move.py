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
  preflight runs first and one hard hit aborts every user). Then M3 (the moves, `projects/cases/` first, then the other
  non-project folders, then top-level files), M4 (reference rewrites in `references/`, `scratch/`, `cases/`, the
  owner's skills and the reminders) and M5 (waiting inbox items' workspace files copied into their project's folder).
  A destination holding a live file not stamped `fire == "cases-move"` is skipped and reported (F1.3).
- `--reverse MANIFEST`: M7 over that manifest's entries only: each moved file's CURRENT bytes go back to the old path,
  each reference is reverted only where its current value is still the manifest's "after", and the report lists live
  `cases/` files the manifest does not name and reminders created after the cut-over that name `cases/`.

Resume (F2): the manifest records each move's source generation at the put. A destination stamped by this script whose
source is still live means the put happened: with the source unchanged only the delete runs; with it changed, the
destination is put again from the current source (precondition: the destination's generation) and then the source is
deleted. A delete conflict is skipped and reported; a re-run then moves the current bytes by the same rule. The manifest
is rewritten after every step, so a crash keeps what was done.

Exit codes: 0 done, 1 done with files skipped or reported for a re-run, 2 a hard hit (nothing written).

A one-off script: its small classes (`InboxFileRefs`, `Deps`, `Manifest`, `Plan`) stay in this one file on purpose.
Skills are rewritten through the repository port, which has no change-note field: the note naming the moved paths is
kept in the manifest (`change_note`), and the draft a file change needs stays until its 30-day expiry (owner drafts of
the skill are never consumed).
"""
from __future__ import annotations

import argparse
import asyncio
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
    WORKSPACE_REF_PREFIX,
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

class Manifest:
    """One user's record of what was done, JSON, rewritten whole (temp file + rename) after every step."""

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
                          "moves": {}, "files": [], "skills": [], "reminders": [], "inbox": [],
                          "reverse_moves": {}})

    @classmethod
    def load(cls, path: Path) -> "Manifest":
        return cls(path, json.loads(path.read_text(encoding="utf-8")))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    @property
    def moves(self) -> Dict[str, Dict[str, Any]]:
        return self.data["moves"]

    def moved_map(self) -> Dict[str, str]:
        return {src: rec["dst"] for src, rec in self.moves.items() if rec.get("state") == "moved"}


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
    moved: Dict[str, str]                        # every source -> destination this run and earlier runs move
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
                  report: Dict[str, Any]) -> Dict[str, str]:
    """F9: a top-level `projects/<name>` that only one project y's reminders use goes to `projects/<y>/<name>`."""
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
        f9.append({"path": src, "project": slug, "to": home, "reminders": [n.note_id for n in users],
                   "note": None if home else "a path the project's fold or owner keeps: goes to cases/"})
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
    overrides = _f9_overrides(sources, notes, projects, report)
    moves = [(src, map_old_path(src, projects, workspace_kind(src), overrides) or "") for src in sources]

    by_destination: Dict[str, List[str]] = {}
    for src, dst in moves:
        by_destination.setdefault(dst, []).append(src)
        problem = destination_problem(dst)
        if problem:
            hard.append(f"{src} -> {dst}: the destination is {problem}")
    for dst, srcs in sorted(by_destination.items()):
        if len(srcs) > 1:
            hard.append(f"{', '.join(srcs)} all map to {dst}")

    taken = [{"source": src, "destination": dst} for src, dst in moves
             if dst in live and live[dst].fire != MOVE_FIRE]
    resumed = [src for src, dst in moves if dst in live and live[dst].fire == MOVE_FIRE]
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


async def move_one(store: Any, user_id: str, src: str, dst: str, rec: Dict[str, Any], save: Callable[[], None],
                   *, deleted_by: str, rewrite: Optional[Callable[[WorkspaceEntry, bytes], Tuple[bytes, list]]]
                   ) -> str:
    """Move `src` to `dst` (put, then delete the source with the move's note), resumable by F2. Returns the state:
    moved, taken, put_conflict, delete_conflict, source_gone, too_large."""
    def done(state: str) -> str:
        rec["state"] = state
        save()
        return state

    rec.setdefault("dst", dst)
    dst_live = await _live(store, user_id, dst)
    if dst_live is not None and dst_live.fire != MOVE_FIRE:
        logger.warning("[CasesMove] %s: %s is taken by a file not written by the move; skipped", user_id[:8], dst)
        return done("taken")
    try:
        blob = await store.read(user_id, src)
    except FileNotFoundError:
        return done("source_gone")
    except WorkspaceRefused:
        return done("too_large")
    generation = blob.entry.generation
    if dst_live is None or rec.get("src_generation") != generation:
        data, changes = rewrite(blob.entry, blob.data) if rewrite else (blob.data, [])
        rec.update(src_generation=generation, changes=changes)
        done("putting")
        meta = WorkspaceWriteMeta(origin=blob.entry.origin, fire=MOVE_FIRE, read_only=blob.entry.read_only)
        try:
            put = await store.put(user_id, dst, data, meta, dst_live.generation if dst_live else 0)
        except WorkspaceConflict:
            logger.warning("[CasesMove] %s: %s changed under the put; re-run", user_id[:8], dst)
            return done("put_conflict")
        rec["dst_generation"] = put.generation
        done("put")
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


def _content_rewriter(plan: Plan) -> Callable[[WorkspaceEntry, bytes], Tuple[bytes, list]]:
    def rewrite(entry: WorkspaceEntry, data: bytes) -> Tuple[bytes, list]:
        if not _rewritable(entry):
            return data, []
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return data, []
        result = rewrite_references(text, plan.projects, plan.moved)
        return result.text.encode("utf-8"), [list(c) for c in result.changes]
    return rewrite


async def apply_moves(deps: Deps, plan: Plan, manifest: Manifest) -> Dict[str, List[str]]:
    outcomes: Dict[str, List[str]] = {}
    rewrite = _content_rewriter(plan)
    for src, dst in plan.moves:
        rec = manifest.moves.setdefault(src, {"dst": dst})
        state = await move_one(deps.store, plan.user_id, src, dst, rec, manifest.save,
                               deleted_by=MOVE_ORIGIN, rewrite=rewrite)
        outcomes.setdefault(state, []).append(src)
    return outcomes


# ------------------------------------------------------------------------------------------------ M4: references

async def rewrite_files(deps: Deps, plan: Plan, manifest: Optional[Manifest]) -> Dict[str, Any]:
    """Live text files in references/, scratch/, cases/: rewritten under a generation precondition, origin kept,
    `fire` stamped. Skipped: read-only, outside content, code-owned, any background write."""
    changed: List[Dict[str, Any]] = []
    conflicts: List[str] = []
    unknown: List[Dict[str, str]] = []
    entries = [e for e in await deps.store.list(plan.user_id, "") if e.live and e.path.startswith(REWRITE_ROOTS)]
    for entry in sorted(entries, key=lambda e: e.path):
        if not _rewritable(entry):
            continue
        read = await _read_text(deps, plan.user_id, entry.path)
        if read is None:
            continue
        text, current = read
        result = rewrite_references(text, plan.projects, plan.moved)
        unknown.extend({"where": current.path, "token": t} for t in result.unknown)
        if not result.changed:
            continue
        changed.append({"path": current.path, "changes": [list(c) for c in result.changes]})
        if manifest is None:
            continue
        meta = WorkspaceWriteMeta(origin=current.origin, fire=MOVE_FIRE, read_only=current.read_only)
        try:
            put = await deps.store.put(plan.user_id, current.path, result.text.encode("utf-8"), meta,
                                       current.generation)
        except WorkspaceConflict:
            conflicts.append(current.path)
            changed.pop()
            continue
        manifest.data["files"].append({"path": current.path, "before_generation": current.generation,
                                       "after_generation": put.generation,
                                       "changes": [list(c) for c in result.changes]})
        manifest.save()
    return {"files": changed, "conflicts": conflicts, "unknown": unknown}


def _draft_code() -> str:
    return f"cm{secrets.token_hex(3)}"


async def _save_skill(deps: Deps, user_id: str, account_id: str, skill: Skill, body: str,
                      changed_files: Dict[str, str]) -> int:
    """A new current version of `skill` with `body` and `changed_files` (path -> content): SKILL.md alone through
    `save_version`; any other file through `create_draft(staged=…)` then `save_version(draft_code=…)`."""
    if not changed_files:
        return int(await deps.skills.save_version(user_id, account_id, skill.model_copy(update={"body": body}),
                                                  cap=MAX_CUSTOM_SKILLS_PER_USER))
    manifest = merge_manifest(skill.files, sorted(changed_files.items()))
    full = Skill(name=skill.name, description=skill.description, body=body, files=manifest,
                 project_types=skill.project_types)
    staged = {sha256_text(content): content for content in changed_files.values()}
    for _ in range(10):
        code = _draft_code()
        if await deps.skills.create_draft(user_id, code, full, staged=staged):
            return int(await deps.skills.save_version(user_id, account_id, full, cap=MAX_CUSTOM_SKILLS_PER_USER,
                                                      draft_code=code))
    raise RuntimeError(f"no free draft code for skill {skill.name}")


async def rewrite_skills(deps: Deps, plan: Plan, manifest: Optional[Manifest]) -> Dict[str, Any]:
    """The owner's personal skills at their current version (no drafts): body and files."""
    changed: List[Dict[str, Any]] = []
    unknown: List[Dict[str, str]] = []
    for skill in await deps.skills.list_current(plan.user_id):
        body = rewrite_references(skill.body, plan.projects, plan.moved)
        unknown.extend({"where": f"skill:{skill.name}", "token": t} for t in body.unknown)
        before_files: Dict[str, str] = {}
        after_files: Dict[str, str] = {}
        changes = [list(c) for c in body.changes]
        for f in skill.files:
            content = await deps.skills.get_file(plan.user_id, skill.name, f.sha256)
            if content is None:
                continue
            result = rewrite_references(content, plan.projects, plan.moved)
            unknown.extend({"where": f"skill:{skill.name}/{f.path}", "token": t} for t in result.unknown)
            if result.changed:
                before_files[f.path], after_files[f.path] = content, result.text
                changes.extend(list(c) for c in result.changes)
        if not changes:
            continue
        changed.append({"name": skill.name, "changes": changes})
        if manifest is None:
            continue
        version = await _save_skill(deps, plan.user_id, plan.account_id, skill, body.text, after_files)
        manifest.data["skills"].append({
            "name": skill.name, "before_version": skill.version, "after_version": version,
            "before": {"body": skill.body, "files": before_files},
            "after": {"body": body.text, "files": after_files},
            "change_note": "workspace paths moved to cases/: " + ", ".join(sorted({c[0] for c in changes}))})
        manifest.save()
        logger.info("[CasesMove] %s: skill %s v%s -> v%s", plan.user_id[:8], skill.name, skill.version, version)
    return {"skills": changed, "unknown": unknown}


async def rewrite_reminders(deps: Deps, plan: Plan, manifest: Optional[Manifest]) -> Dict[str, Any]:
    """Every reminder (active and paused): `workspace_file`, `text`, `instruction`."""
    changed: List[Dict[str, Any]] = []
    unknown: List[Dict[str, str]] = []
    for n in plan.notes:
        before: Dict[str, str] = {}
        after: Dict[str, str] = {}
        if n.workspace_file:
            new = rewrite_path_value(n.workspace_file, plan.projects, plan.moved)
            if new is not None:
                before["workspace_file"], after["workspace_file"] = n.workspace_file, new
        for name in ("text", "instruction"):
            value = getattr(n, name) or ""
            result = rewrite_references(value, plan.projects, plan.moved)
            unknown.extend({"where": f"reminder:{n.note_id}.{name}", "token": t} for t in result.unknown)
            if result.changed:
                before[name], after[name] = value, result.text
        if not after:
            continue
        changed.append({"note_id": n.note_id, "after": after})
        if manifest is None:
            continue
        await deps.notes.update_note(NoteUpdate(note_id=n.note_id, user_id=plan.user_id, **after))
        manifest.data["reminders"].append({"note_id": n.note_id, "before": before, "after": after})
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
        origin = HANDOVER_ORIGIN.format(item_id=item.item_id)
        existing = await _live(deps.store, plan.user_id, target)
        if target == source:
            if existing is None:
                skipped.append({**entry, "why": "the source does not exist"})
                continue
        elif existing is not None and existing.origin != origin:
            skipped.append({**entry, "why": "the copy path holds a file of another origin"})
            continue
        if existing is None:
            try:
                blob = await deps.store.read(plan.user_id, source)
            except (FileNotFoundError, WorkspaceRefused):
                skipped.append({**entry, "why": "the source does not exist"})
                continue
            try:
                existing = await deps.store.put(plan.user_id, target, blob.data, WorkspaceWriteMeta(origin=origin), 0)
            except WorkspaceConflict:
                skipped.append({**entry, "why": "the copy path changed meanwhile; re-run"})
                continue
        new_ref = WORKSPACE_REF_PREFIX + target
        if not await deps.inbox_refs.set_file_ref(plan.user_id, slug, item.item_id, item.file_ref, new_ref):
            skipped.append({**entry, "why": "the item changed or left the inbox meanwhile"})
            continue
        manifest.data["inbox"].append({"project": slug, "item_id": item.item_id, "before": item.file_ref,
                                       "after": new_ref, "copy_generation": existing.generation})
        manifest.save()
        done.append(entry)
    return {"items": done, "skipped": skipped}


# ------------------------------------------------------------------------------------------------ one user

async def run_user(deps: Deps, plan: Plan, apply: bool, manifest: Optional[Manifest]) -> Dict[str, Any]:
    """M3-M5 for one user whose preflight has no hard hit (a dry run computes the same, writing nothing)."""
    report = plan.report
    if apply:
        assert manifest is not None and not plan.hard
        outcomes = await apply_moves(deps, plan, manifest)
        report["move_outcomes"] = outcomes
        plan.moved = {**manifest.moved_map(), **{s: d for s, d in plan.moves if s in outcomes.get("moved", [])}}
    target = manifest if apply else None
    report["m4_files"] = await rewrite_files(deps, plan, target)
    report["m4_skills"] = await rewrite_skills(deps, plan, target)
    report["m4_reminders"] = await rewrite_reminders(deps, plan, target)
    report["m5_inbox"] = await copy_inbox_files(deps, plan, target)
    return report


def _skips(report: Dict[str, Any]) -> int:
    outcomes = report.get("move_outcomes", {})
    return (sum(len(v) for k, v in outcomes.items() if k != "moved") + len(report["m4_files"]["conflicts"])
            + len(report["m5_inbox"]["skipped"]) + len(report["taken_destinations"]))


# ------------------------------------------------------------------------------------------------ M7: reverse

async def reverse(deps: Deps, manifest: Manifest) -> Dict[str, Any]:
    """Undo the manifest's entries only, references first, then the moves (each file's CURRENT bytes go back)."""
    user_id, account_id = manifest.data["user_id"], manifest.data["account_id"]
    report: Dict[str, Any] = {"user_id": user_id, "reverted": {}, "not_reverted": []}
    reverted: Dict[str, int] = report["reverted"]

    def kept(kind: str, what: str, why: str) -> None:
        report["not_reverted"].append({"kind": kind, "what": what, "why": why})

    for rec in reversed(manifest.data["inbox"]):
        if await deps.inbox_refs.set_file_ref(user_id, rec["project"], rec["item_id"], rec["after"], rec["before"]):
            reverted["inbox"] = reverted.get("inbox", 0) + 1
        else:
            kept("inbox", rec["item_id"], "the item changed or left the inbox")

    for rec in reversed(manifest.data["reminders"]):
        note = await deps.notes.get_note(user_id, rec["note_id"])
        if note is None:
            kept("reminder", rec["note_id"], "the reminder is gone")
            continue
        back = {k: rec["before"][k] for k, v in rec["after"].items() if getattr(note, k) == v}
        for k in set(rec["after"]) - set(back):
            kept("reminder", f"{rec['note_id']}.{k}", "changed since the move")
        if back:
            await deps.notes.update_note(NoteUpdate(note_id=rec["note_id"], user_id=user_id, **back))
            reverted["reminder_fields"] = reverted.get("reminder_fields", 0) + len(back)

    for rec in reversed(manifest.data["skills"]):
        current = await deps.skills.get_current(user_id, rec["name"])
        if current is None or current.version != rec["after_version"]:
            kept("skill", rec["name"], "a newer version was saved since the move")
            continue
        await _save_skill(deps, user_id, account_id, current, rec["before"]["body"], rec["before"]["files"])
        reverted["skills"] = reverted.get("skills", 0) + 1

    for rec in reversed(manifest.data["files"]):
        live = await _live(deps.store, user_id, rec["path"])
        if live is None or live.generation != rec["after_generation"]:
            kept("file", rec["path"], "changed since the move")
            continue
        before = await deps.store.read(user_id, rec["path"], generation=rec["before_generation"])
        meta = WorkspaceWriteMeta(origin=live.origin, fire=MOVE_FIRE, read_only=live.read_only)
        try:
            await deps.store.put(user_id, rec["path"], before.data, meta, live.generation)
        except WorkspaceConflict:
            kept("file", rec["path"], "changed during the reverse")
            continue
        reverted["files"] = reverted.get("files", 0) + 1

    back_moves: Dict[str, Dict[str, Any]] = manifest.data.setdefault("reverse_moves", {})
    for src, rec in reversed(list(manifest.moves.items())):
        if rec.get("state") != "moved":
            kept("move", src, f"the move did not finish ({rec.get('state')})")
            continue
        back = back_moves.setdefault(rec["dst"], {"dst": src})
        state = await move_one(deps.store, user_id, rec["dst"], src, back, manifest.save,
                               deleted_by=MOVE_BACK_ORIGIN, rewrite=None)
        if state == "moved":
            reverted["moves"] = reverted.get("moves", 0) + 1
        else:
            kept("move", src, state)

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
