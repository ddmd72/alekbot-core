"""A project type's policy: the rules of what runs how in its projects, declared once in the type's `template.yaml`
(`policy:`) and asked for by the code that needs them (decisions/project_type_policy.md). Pure: no I/O.

Why: a rule such as "this work is tried on another model first" is the type's, so it stands in the type's file, and no
task holds a setting or an exception of its own. A type that writes no `policy:` has the default everywhere.

**What a piece of background work runs on.** The project's own execution setting, unless the type names another one for
the work's first try (`first_try`). Every later try runs on the project's own: a provider that fails would fail them
all, so the way back is a rule of this code and cannot be configured away.

Chat turns and the fold are not works here: they read the project's one cached prefix, which another model could not
read, so they are always on the project's own setting.

**What the fold does beside its own answer** (`gardener`). `passes`: what else the session is read for before it is cut, by name and
in this order (`project_fold_pass.py`); a name the program has no pass for stops the start. `writes_records`: whether the
fold writes to the type's own records (hook 9 of `coaching_hooks.py`), which needs a half of the type's own in code; which of them
it may set is the type's vocabulary and stays with it (`TypeDescriptor.fold_sets`). A type that names neither has its files
folded and nothing else.

Never policy, whatever a type writes here: the files are saved before the cut, a pass that fails never holds the cut, and all of
it runs on the project's own model over the cached prefix.

Shape (unknown keys refused)::

    policy:
      first_try:                       # optional
        <work>:                        # a `BackgroundWork` value; a work not named runs on the project's own setting
          provider: <name>
          tier: <PerformanceTier>
          thinking_effort: <effort>    # optional, one of `THINKING_EFFORTS`; absent: the default of whatever runs it
      gardener:                        # optional
        passes: [<name>, ...]          # optional; absent: none
        writes_records: <bool>         # optional; absent: false

Public interface:
    BackgroundWork, Gardener, ProjectPolicy, parse_project_policy
    PolicyOf                            (a project's type) -> its policy; `ProjectPackages.policy` is the one that is wired
    default_policy(project_type)        the default for any type, for code that is given no lookup
"""
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, Mapping, Tuple

from .project import ProjectExecutionSetting
from .project_template import TemplateError
from .setting_registry import THINKING_EFFORTS
from .user import PerformanceTier

_PROVIDER = re.compile(r"[a-z][a-z0-9_-]*")


class BackgroundWork(str, Enum):
    """The background works a type may have a rule for."""

    CALL_REVIEW = "call_review"         # the review run of a call the learner sent
    CALL_READING = "call_reading"       # a sent call read whole before its review, for its marks and its bricks
    PLAN_CHECK = "plan_check"           # the independent check of a programme's plan


@dataclass(frozen=True)
class Gardener:
    """What a type's fold does beside its own answer (module docstring)."""

    passes: Tuple[str, ...] = ()
    writes_records: bool = False


@dataclass(frozen=True)
class ProjectPolicy:
    """The rules of one type (module docstring); without arguments, the default."""

    first_try: Mapping[BackgroundWork, ProjectExecutionSetting] = field(default_factory=dict)
    gardener: Gardener = Gardener()

    def execution(self, work: BackgroundWork, first_try: bool, own: ProjectExecutionSetting) -> ProjectExecutionSetting:
        """What this try of `work` runs on in a project whose own setting is `own`."""
        return self.first_try.get(work, own) if first_try else own


PolicyOf = Callable[[str], ProjectPolicy]


def default_policy(_project_type: str) -> ProjectPolicy:
    return ProjectPolicy()


def parse_project_policy(raw: Any, where: str) -> ProjectPolicy:
    """The `policy:` section (already loaded) at `where`; raises TemplateError naming the first bad field."""
    section = _fields(raw, where, optional=("first_try", "gardener"))
    first_try: Dict[BackgroundWork, ProjectExecutionSetting] = {}
    if "first_try" in section:
        for name, setting in _mapping(section["first_try"], f"{where}.first_try").items():
            try:
                work = BackgroundWork(name)
            except ValueError:
                raise TemplateError(f"{where}.first_try.{name}: must be one of {[w.value for w in BackgroundWork]}") from None
            first_try[work] = _setting(setting, f"{where}.first_try.{name}")
    return ProjectPolicy(first_try, _gardener(section.get("gardener", {}), f"{where}.gardener"))


def _gardener(raw: Any, where: str) -> Gardener:
    given = _fields(raw, where, optional=("passes", "writes_records"))
    passes, writes = given.get("passes", []), given.get("writes_records", False)
    if not isinstance(passes, list) or not all(isinstance(name, str) and name for name in passes) or len(set(passes)) != len(passes):
        raise TemplateError(f"{where}.passes: must be a list of names, each once")
    if not isinstance(writes, bool):
        raise TemplateError(f"{where}.writes_records: must be true or false")
    return Gardener(tuple(passes), writes)


def _setting(raw: Any, where: str) -> ProjectExecutionSetting:
    given = _fields(raw, where, required=("provider", "tier"), optional=("thinking_effort",))
    provider = given["provider"]
    if not isinstance(provider, str) or not _PROVIDER.fullmatch(provider):
        raise TemplateError(f"{where}.provider: must be a provider's name in lower-case letters, digits, '-' and '_'")
    try:
        tier = PerformanceTier(given["tier"])
    except ValueError:
        raise TemplateError(f"{where}.tier: must be one of {[t.value for t in PerformanceTier]}") from None
    if "thinking_effort" in given and given["thinking_effort"] not in THINKING_EFFORTS:
        raise TemplateError(f"{where}.thinking_effort: must be one of {list(THINKING_EFFORTS)}")
    return ProjectExecutionSetting(provider=provider, tier=tier, thinking_effort=given.get("thinking_effort"))


def _mapping(value: Any, where: str) -> Mapping[Any, Any]:
    if not isinstance(value, Mapping):
        raise TemplateError(f"{where}: must be a mapping")
    return value


def _fields(value: Any, where: str, required: Tuple[str, ...] = (), optional: Tuple[str, ...] = ()) -> Mapping[Any, Any]:
    given = _mapping(value, where)
    for key in required:
        if key not in given:
            raise TemplateError(f"{where}.{key}: required")
    for key in given:
        if key not in required and key not in optional:
            raise TemplateError(f"{where}.{key}: unknown field")
    return given
