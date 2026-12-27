"""Learning's fact provider (COACHING_PLATFORM_RFC §5.5.8, §5.6.1): what the kernel's day plan, summary and intake
progress ask of the course's own records, over one read of the words ledger. It reads neither the project's log nor the
pack, so a run's start costs the same in the first week and in the third year.

| Fact | What it says |
|---|---|
| `content_due` | words are due today, so there is something to practise |
| `words_due` | how many are due, all of them |
| `word_ids_due` | today's round, by id, most overdue first (`word_lists.words_today`) |
| `words_stuck` | the words that keep failing although reviewed |
| `intake_complete` | a meeting of the intake was held to its end (`steps.intake_complete`); left out when the facts do not tell |

`smaller` is the lighter round for a learner who has been quiet: one word (`word_lists.py`). The facts are the same for the same records and day.
A course with no words file yet has no words due. A failed read raises: the kernel then says the facts were not
computed, or keeps the day's message for a retry.

`rows` is the ledger a page reads (`words`): each line's fields with its `id`, in file order. The facts carry the same
rows, so a chat's strands read the file no second time.

Public interface:
    FACT_NAMES, WORDS_LEDGER
    LearningFacts(store, registry_template)         .fact_names, .ledger_names
        .facts(programme, kernel_facts, day) -> TypeFacts
        .rows(programme, limit) -> rows of the words ledger
"""
from datetime import date, timedelta
from typing import Any, Dict, Final, List, Mapping, Optional, Sequence, Tuple

from ....domain.coaching.api import Facts, ProgrammeRef, TypeFacts, silence
from ....domain.coaching_types.learning.steps import INTAKE_COMPLETE, intake_complete
from ....domain.coaching_types.learning.pages import WORDS_LEDGER
from ....domain.coaching_types.learning.word_lists import words_today
from ....domain.project_fold_inputs import project_file_path
from ....domain.project_registry import RegistryRecord, read_registry
from ....domain.project_template import RegistryRole, TemplateOf
from ....ports.workspace_store_port import WorkspaceStorePort

FACT_NAMES: Final[Tuple[str, ...]] = ("content_due", "words_due", "word_ids_due", "words_stuck", INTAKE_COMPLETE)


def _rows(records: Sequence[RegistryRecord]) -> Tuple[Mapping[str, Any], ...]:
    return tuple({"id": r.record_id, **(r.fields or {})} for r in records)


class LearningFacts:
    """See the module docstring."""

    fact_names: Tuple[str, ...] = FACT_NAMES
    ledger_names: Tuple[str, ...] = (WORDS_LEDGER,)

    def __init__(self, store: Optional[WorkspaceStorePort], registry_template: TemplateOf) -> None:
        self._store = store
        self._registry_template = registry_template

    async def facts(self, programme: ProgrammeRef, kernel_facts: Facts, day: date) -> TypeFacts:
        records = await self._records(programme)
        quiet = silence(day, kernel_facts.contact_days, kernel_facts.spans, date.min)
        words = words_today(records, day, day - timedelta(days=quiet.days) if quiet is not None else None)
        typed: Dict[str, Any] = {"content_due": words.due > 0, "words_due": words.due,
                                 "word_ids_due": words.round_ids, "words_stuck": words.stuck_ids}
        complete = intake_complete(kernel_facts)
        if complete is not None:
            typed[INTAKE_COMPLETE] = complete
        return TypeFacts(content_due=words.due > 0, smaller=words.smaller_ids, typed=typed,
                         ledgers={WORDS_LEDGER: _rows(records)})

    async def rows(self, programme: ProgrammeRef, limit: int) -> Tuple[Mapping[str, Any], ...]:
        """The words file's lines in file order; one that does not parse has its id alone, so that a page names it."""
        return _rows(await self._records(programme))[:limit]

    async def _records(self, programme: ProgrammeRef) -> List[RegistryRecord]:
        """The words ledger's lines, read once; none for a project without the ledger or whose file is not there,
        and in a deployment with no working files."""
        if self._store is None:
            return []
        template = await self._registry_template(programme.user_id, programme.slug)
        ledgers = template.ledgers_with_role(RegistryRole.WORDS) if template is not None else ()
        if not ledgers:
            return []
        try:
            blob = await self._store.read(programme.user_id, project_file_path(programme.slug, ledgers[0].path))
        except FileNotFoundError:
            return []
        return read_registry(blob.data.decode("utf-8", errors="replace"), ledgers[0])
