"""An in-memory project record that holds one Learning session, with the conditional-write semantics of
`ProjectStorePort.open_learning_session`, `update_learning_session` and `close_learning_session`: open only when none is
open, update and close only while the stored session still equals `expected`. For the tests of the services that read
and write the session (`LearningSignalReader`, `WorkspaceService`); the store itself is checked by its kit
(`tests/unit/adapters/test_project_store_kit.py`)."""
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from src.domain.learning_session import LearningSession, LearningSessionChange
from src.domain.project import Project, ProjectExecutionSetting
from src.domain.user import PerformanceTier

_SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")


class FakeSessionRecords:
    def __init__(self, session: Optional[LearningSession] = None, *, exists: bool = True) -> None:
        self.session = session
        self.exists = exists
        self.fail_reads = False
        self.writes: List[Tuple[str, Optional[LearningSession]]] = []

    def move_under_the_run(self, session: Optional[LearningSession]) -> None:
        """Another write lands: the stored session becomes `session` (a learner turn's mark, a tutor's write)."""
        self.session = session

    async def get_project(self, user_id: str, slug: str) -> Optional[Project]:
        if self.fail_reads:
            raise OSError("the record is down")
        if not self.exists:
            return None
        return Project(user_id=user_id, slug=slug, created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
                       template="learning", execution=_SETTING, provenance_key="amber-falcon-river",
                       learning_session=self.session)

    async def open_learning_session(self, user_id: str, slug: str, session: LearningSession) -> LearningSessionChange:
        if self.session is not None:
            return LearningSessionChange.CHANGED
        self.session = session
        self.writes.append(("open", session))
        return LearningSessionChange.APPLIED

    async def update_learning_session(self, user_id: str, slug: str, session: LearningSession, *,
                                      expected: LearningSession) -> LearningSessionChange:
        if self.session is None or self.session != expected:
            return LearningSessionChange.CHANGED
        self.session = session
        self.writes.append(("update", session))
        return LearningSessionChange.APPLIED

    async def close_learning_session(self, user_id: str, slug: str, *,
                                     expected: LearningSession) -> LearningSessionChange:
        if self.session is None or self.session != expected:
            return LearningSessionChange.CHANGED
        self.session = None
        self.writes.append(("close", None))
        return LearningSessionChange.APPLIED
