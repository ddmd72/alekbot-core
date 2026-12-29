"""A pass of the project fold: something more that a folded session is read for while the provider's cache still holds it
(docs/04_solution_strategy/decisions/project_fold_passes.md). Pure: stdlib and domain.

The fold's own answer comes first and is no pass: it says which turns leave, and without it nothing is cut. Once it is stored
and written, `ProjectFoldTask` runs the passes in order (`services/project_fold_passes.py`), then archives and cuts. A pass says
what to ask, how an answer is read and where it goes; the runner knows nothing else of it, so one more pass is one more entry
of the list composition hands over.

What a pass can rely on: each of its requests goes out as the session's cached prefix and one message with the request's text,
all requests of a pass side by side, on the project's own model. A request is asked once a fold, whatever Cloud Tasks delivers
again, for the requests and the answers are stored with the pending fold. `write` may be called again with the same answers after
a crash, as hook 9 is, so what stands on record already is not to be written twice. Whatever a pass fails at is logged and the
cut follows.

Several small shapes of one concept, waived on purpose from the one-public-class rule.

Public interface:
    PassRequest(text, name, given)            one request
    AskedRequest(request, settled, answer)    the same as stored with the pending fold
    Answered                                  (the request, its answer)
    PassCall(text, read, spend, budget_s)     what the fold's agent is told of one request
    FoldPass                                  the protocol
    PassedFold(...)                           the fold the passes run for
    FoldOvertaken                             raised when it is no longer the pending one
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Protocol, Tuple

from .coaching_hooks import FoldMoment, FoldWritten
from .project import Project
from .project_spend import ProjectSpendKind

# Raises ValueError, in words the model can act on, for an answer that has no shape of one: it is then asked for again.
ReadAnswer = Callable[[Mapping[str, Any]], None]


@dataclass(frozen=True)
class PassRequest:
    """`text`: what the model is asked, whole, but for how an answer travels (`project_fold_request.render_pass_message`).
    `name`: for the log ("1 of 2"). `given`: what the pass needs to read the answer by, plain JSON; the model does not see it."""

    text: str
    name: str = ""
    given: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AskedRequest:
    """`settled`: it is not asked again; `answer` None then: no answer could be had."""

    request: PassRequest
    settled: bool = False
    answer: Optional[Mapping[str, Any]] = None


Answered = Tuple[PassRequest, Mapping[str, Any]]


@dataclass(frozen=True)
class PassCall:
    """`budget_s`: the time the call and its corrected retries have."""

    text: str
    read: ReadAnswer
    spend: ProjectSpendKind
    budget_s: float


class FoldPass(Protocol):
    @property
    def name(self) -> str:
        """One word, stored with the pending fold and named in the log."""

    @property
    def spend(self) -> ProjectSpendKind:
        """The kind of work its cost is told as."""

    async def requests(self, user_id: str, project: Project, moment: FoldMoment) -> Tuple[PassRequest, ...]:
        """What to ask of the folded talk, once the fold's own writes landed; none: nothing, and `write` is not called.
        `project` is the record before the cut; `moment.turns` are all the folded turns."""

    def read(self, project: Project, answer: Mapping[str, Any]) -> None:
        """`ReadAnswer`, for this project."""

    async def write(self, user_id: str, project: Project, moment: FoldMoment, answered: Tuple[Answered, ...]) -> FoldWritten:
        """The answers written. A request that had no answer is left out; without a single one it is not called."""


class FoldOvertaken(Exception):
    """The fold is no longer the pending one."""


@dataclass(frozen=True)
class PassedFold:
    """`project`: the record before the cut; `seqs`: all the folded turns; `left`: the seconds the model still has."""

    user_id: str
    account_id: Optional[str]
    project: Project
    fold_id: str
    seqs: Tuple[int, ...]
    moment: FoldMoment
    left: Callable[[], float]
