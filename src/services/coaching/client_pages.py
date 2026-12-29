"""The `client/` root's pages (COACHING_PLATFORM_RFC §5.3.3): the run's programme's pages rendered from its records on
every read, its folders listed, and `history <page>`; served by `WorkspaceService` through the root hook 3 gives
(`coaching_hooks.ClientPages`).

Every answer is for the run's own project (the workspace passes the run's project, `current_run_project()`): a project
with no programme root has no `client/` pages and every command is refused with a `Tool note:` (`WorkspaceRefused`). A
path that is no page is refused naming the index. A store failure raises, and the workspace answers it as any store
failure. Pages are computed on the client day of now in the run's zone (`run_project.current_run_zone`, the owner's
profile zone Smart sets for its tool loop; UTC when no run set one), cut at the type's hour, so `now.md` dates as the
run's summary does (§5.4.1).

- `read(user_id, slug, path)`: a page's text (`index.md`, `now.md`, `for-client.md`, `about.md`, `programme.md`,
  `notes.md`, `open-points.md` of a type that declares open points, `sittings/<yyyy-mm>.md`, `evidence/<yyyy-mm>.md`, a gate window `evidence/unit-<u>-a<n>/<value>-<k>.md`,
  a plan version `plans/<kind>-<for>-v<n>.md` (its kind's value in force, and the findings naming it with the answer
  in force to each), a type page, with what it declares it reads beside the facts (`page_reads.py`), read only here);
- `texts(user_id, slug, path)`: every page a path names, for one search: the page, or the pages of a folder (`""`: the
  root; a folder inside it is not opened). The root, the facts, the copy in force, the values and the saved plans the
  pages share are read once for the whole call (`page_reads.Once`);
- `listing(user_id, slug, folder)`: the pages of `""` (the root), `plans/` (every saved version), `sittings/`,
  `evidence/` (the months and the unit attempts' folders) or one attempt's folder (its windows);
- `history(user_id, slug, path, pattern)`: for a page, every value of the attributes it shows (`Attribute.page`), each
  attribute and key a group, newest first, only the lines holding `pattern` (case folded), cut at `VIEW_MAX_BYTES`.

Public interface:
    ClientPagesService(reader, store, clock)
    read, texts, listing, history
"""
from dataclasses import replace
from datetime import date, datetime, timezone
from functools import partial
from typing import Callable, Dict, List, Optional, Tuple

from ...domain.coaching import summary_texts as texts
from ...domain.coaching.client_day import client_day
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.extension.views import PAGE_READ_LIMIT, Page
from ...domain.coaching.facts import Facts
from ...domain.coaching.kernel_vocabulary import OPEN_POINTS_PAGE
from ...domain.coaching.names import FINDING, RecordKind, UNIT, UNIT_RESULT
from ...domain.coaching.open_points import open_points
from ...domain.coaching.pages import (UnitAttempt, about_page, evidence_page, for_client_page, gate_windows,
                                      index_page, months, notes_page, open_points_page, plan_page, plan_page_name,
                                      programme_page,
                                      record_lines, sittings_page, unit_attempts)
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import PlanFinding, PlanRecord, ProgrammeRoot, ReturnMark
from ...domain.coaching.run_kind import RunKind
from ...domain.coaching.summary import render_summary
from ...domain.exceptions import WorkspaceRefused
from ...domain.run_project import current_run_zone
from ...domain.workspace import VIEW_MAX_BYTES
from ...ports.coaching_store_port import CoachingStorePort
from .page_reads import Once, read_page_extra
from .programme_reader import ProgrammeReader

_TOP = ("index.md", "now.md", "for-client.md", "about.md", "programme.md", "notes.md")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ClientPagesService:
    def __init__(self, reader: ProgrammeReader, store: CoachingStorePort,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._reader = reader
        self._store = store
        self._clock = clock

    async def read(self, user_id: str, slug: str, path: str) -> str:
        return await self._read(user_id, slug, path, Once())

    async def texts(self, user_id: str, slug: str, path: str) -> Tuple[Tuple[str, str], ...]:
        once = Once()
        names = await self._listing(user_id, slug, path, once) if path == "" or path.endswith("/") else (path,)
        return tuple([(name, await self._read(user_id, slug, name, once)) for name in names if not name.endswith("/")])

    async def listing(self, user_id: str, slug: str, folder: str) -> Tuple[str, ...]:
        return await self._listing(user_id, slug, folder, Once())

    async def _read(self, user_id: str, slug: str, path: str, once: Once) -> str:
        root, day = await self._root(user_id, slug, once)
        d = self._reader.descriptor(root.package)
        type_pages = {p.name: p for p in d.views.pages}
        points = path == OPEN_POINTS_PAGE and d.open_points is not None
        if points or path in ("now.md", "for-client.md", "about.md", "programme.md") or path in type_pages:
            state = points or path == "now.md"           # a chat's, with its longer read
            inp = await once(("programme", "state") if state else ("programme",), partial(
                self._reader.read, user_id, slug, root.package, day, root.start_on, state=state, line_state=state))
            if path == "now.md":
                return render_summary(replace(inp, zone=self._zone()), RunKind.CHAT, uncut=True).text + "\n"
            if points:
                return open_points_page(open_points(d, inp.facts, inp.next_line[0] if inp.next_line else None), d)
            if path == "for-client.md":
                return for_client_page(inp.facts.values, d)
            if path == "about.md":
                return about_page(inp.facts.values, d)
            if path == "programme.md":
                marks = (await self._store.records_on(user_id, slug, RecordKind.RETURN_MARK, root.start_on)).records
                return programme_page(inp.facts.values, d, [m for m in marks if isinstance(m, ReturnMark)])
            return await self._type_page(ProgrammeRef(user_id, slug), root, type_pages[path], inp.facts,
                                         once)
        if path == "index.md":
            return index_page(d, tuple(type_pages))
        if path == "notes.md":
            return notes_page((await self._store.notes_since(user_id, slug, root.start_on)).records, d)
        month = self._month(path, root, day)
        if month is not None and path.startswith("sittings/"):
            first = date.fromisoformat(f"{month}-01")
            return sittings_page(month, (await self._store.sittings_since(user_id, slug, first)).records, d,
                                 self._zone())
        if month is not None:
            first = date.fromisoformat(f"{month}-01")
            return evidence_page(month, (await self._store.evidence_since(user_id, slug, first)).records, d)
        if path.startswith("plans/") and path.count("/") == 1:
            plan = next((p for p in await self._plans(user_id, slug, once)
                         if f"plans/{plan_page_name(p)}" == path), None)
            if plan is not None:
                return await self._plan_page(user_id, slug, root, plan, once)
        if path.startswith("evidence/unit-") and path.count("/") == 2:
            folder, name = path.split("/")[1:]
            pages = await self._windows(user_id, slug, root, folder, once)
            if pages is not None and f"{folder}/{name}" in pages:
                return pages[f"{folder}/{name}"]
        raise WorkspaceRefused(texts.not_a_page(f"client/{path}"), reason="not_found")

    async def _listing(self, user_id: str, slug: str, folder: str, once: Once) -> Tuple[str, ...]:
        root, day = await self._root(user_id, slug, once)
        d = self._reader.descriptor(root.package)
        if folder == "":
            named = dict.fromkeys(p.name[:p.name.find("/") + 1] or p.name for p in d.views.pages)
            return (*_TOP, *((OPEN_POINTS_PAGE,) if d.open_points is not None else ()), *named, "plans/", "sittings/", "evidence/")
        if folder == "plans/":
            return tuple(f"plans/{plan_page_name(p)}" for p in await self._plans(user_id, slug, once))
        if folder == "sittings/":
            return tuple(f"sittings/{m}.md" for m in months(root.start_on, day))
        if folder == "evidence/":
            attempts = await self._attempts(user_id, slug)
            return (*(f"evidence/{m}.md" for m in months(root.start_on, day)),
                    *(f"evidence/{a.folder}/" for a in attempts))
        if folder.startswith("evidence/unit-") and folder.count("/") == 2:
            pages = await self._windows(user_id, slug, root, folder.split("/")[1], once)
            if pages is not None:
                return tuple(f"evidence/{p}" for p in sorted(pages))
        held = tuple(p.name for p in d.views.pages if p.name.startswith(folder))
        if held and folder.endswith("/"):
            return held
        raise WorkspaceRefused(texts.not_a_page(f"client/{folder}"), reason="not_found")

    async def history(self, user_id: str, slug: str, path: str, pattern: str) -> str:
        root, _ = await self._root(user_id, slug, Once())
        d = self._reader.descriptor(root.package)
        names = [a.key for a in d.attributes if a.page == path]
        if not names:
            raise WorkspaceRefused(texts.not_a_page(f"client/{path}"), reason="not_found")
        folded = pattern.casefold()
        out: List[str] = []
        size = 0
        for name in names:
            groups: Dict[str, List[str]] = {}
            for record in (await self._store.history(user_id, slug, name)).records:
                lines = record_lines(record, d)
                if folded and not any(folded in line.casefold() for line in lines):
                    continue
                groups.setdefault(record.key or "", []).extend(lines)
            for key, lines in groups.items():
                for line in [texts.history_group(name, key), *lines]:
                    size += len(line.encode("utf-8")) + 1
                    if size > VIEW_MAX_BYTES:
                        return "\n".join([*out, texts.history_cut(VIEW_MAX_BYTES)]) + "\n"
                    out.append(line)
        return "\n".join(out) + "\n"

    # ------------------------------------------------------------------------- the parts

    async def _root(self, user_id: str, slug: str, once: Once) -> Tuple[ProgrammeRoot, date]:
        root = await once(("root",), partial(self._store.read_root, user_id, slug))
        if root is None:
            raise WorkspaceRefused(texts.NO_CLIENT_ROOT, reason="not_found")
        cutoff = self._reader.switches(root.package).day_cutoff_hour
        return root, client_day(self._clock(), self._zone(), cutoff)

    @staticmethod
    def _zone() -> str:
        return current_run_zone() or "UTC"

    @staticmethod
    def _month(path: str, root: ProgrammeRoot, day: date) -> Optional[str]:
        for folder in ("sittings/", "evidence/"):
            if path.startswith(folder) and path.endswith(".md") and path.count("/") == 1:
                month = path[len(folder):-3]
                return month if month in months(root.start_on, day) else None
        return None

    async def _attempts(self, user_id: str, slug: str) -> Tuple[UnitAttempt, ...]:
        units = (await self._store.history(user_id, slug, UNIT)).records
        results = (await self._store.history(user_id, slug, UNIT_RESULT)).records
        return unit_attempts(units, results)

    async def _plans(self, user_id: str, slug: str, once: Once) -> Tuple[PlanRecord, ...]:
        return (await once(("plans",), partial(self._store.plan_versions, user_id, slug))).records

    async def _type_page(self, programme: ProgrammeRef, root: ProgrammeRoot, page: Page, facts: Facts,
                         once: Once) -> str:
        """The type's render over the facts and its declared reads, with the kernel's line under a page cut short."""
        extra = await read_page_extra(self._store, self._reader.services(root.package), programme, page.reads, facts,
                                      root.start_on, once)
        text = page.render(facts, extra)
        return f"{text}\n{texts.page_cut(extra.cut, PAGE_READ_LIMIT)}\n" if extra.cut else text

    async def _plan_page(self, user_id: str, slug: str, root: ProgrammeRoot, plan: PlanRecord,
                         once: Once) -> str:
        d = self._reader.descriptor(root.package)
        found = (await once(("findings",), partial(
            self._store.records_on, user_id, slug, RecordKind.PLAN_FINDING, root.start_on))).records
        findings = tuple(f for f in found if isinstance(f, PlanFinding) and f.plan == plan.envelope.id)
        ids = tuple(f.envelope.id for f in findings)
        read = await self._store.read_projection(user_id, slug, (plan.plan_kind, FINDING),
                                                 {FINDING: ids} if ids else None)
        kind_doc = read.docs.get(DocName(plan.plan_kind))
        answers = {}
        for i in ids:
            doc = read.docs.get(DocName(FINDING, i))
            value = doc.value(i) if doc is not None else None
            if value is not None:
                answers[i] = value
        return plan_page(plan, kind_doc.value() if kind_doc is not None else None, findings, answers, d)

    async def _windows(self, user_id: str, slug: str, root: ProgrammeRoot, folder: str,
                       once: Once) -> Optional[Dict[str, str]]:
        return await once(("windows", folder), partial(self._read_windows, user_id, slug, root, folder))

    async def _read_windows(self, user_id: str, slug: str, root: ProgrammeRoot,
                            folder: str) -> Optional[Dict[str, str]]:
        attempt = next((a for a in await self._attempts(user_id, slug) if a.folder == folder), None)
        if attempt is None:
            return None
        d = self._reader.descriptor(root.package)
        evidence = (await self._store.evidence_since(user_id, slug, attempt.since[0])).records
        return gate_windows(attempt, evidence, d.views.page_by, d)
