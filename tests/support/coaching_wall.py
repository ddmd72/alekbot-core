"""Where the coaching kernel and the type packages live, and the Learning list: the one definition the coaching wall
(`tests/unit/architecture/test_arch_coaching_wall.py`) and the literal test
(`tests/unit/architecture/test_arch_coaching_no_type_literal.py`) share. Source: COACHING_PLATFORM_RFC §4.1 (where
every piece lives), §6.1 (the measurement), §7.1 and §7.2.

Paths are root-relative POSIX paths and modules are dotted names, so the same functions work on the repository and on
the synthetic trees the checkers' own tests build.
"""
import re
from typing import Optional, Tuple

# ----------------------------------------------------------------------------- the kernel (RFC §4.1, §7.1 rule 1)

# Directories whose every module is the kernel's.
KERNEL_DIRS: Tuple[str, ...] = (
    "src/domain/coaching/",
    "src/services/coaching/",
    "src/infrastructure/coaching/",
)
# Single kernel files outside those directories. Rule 1 names the first three; the plan checker agent is the kernel's
# too (RFC §4.1: "The plan checker (tool-less, built per call)"), so the wall holds it to the kernel's rules.
KERNEL_FILES: Tuple[str, ...] = (
    "src/ports/coaching_store_port.py",
    "src/adapters/firestore_coaching_store.py",
    "src/domain/coaching_hooks.py",
    "src/agents/coaching_plan_checker_agent.py",
)
# The one kernel module a host file may import (rule 6), and the one a type package may import (rule 2).
HOOKS_MODULE = "src.domain.coaching_hooks"
API_MODULE = "src.domain.coaching.api"
API_FILE = "src/domain/coaching/api.py"

# A type package's three mirrored folders, and an adapter folder if a type needs one (RFC §4.1).
TYPE_DIR = re.compile(r"^src/(?:domain|services|infrastructure|adapters)/coaching_types/([a-z_][a-z0-9_]*)/")
TYPE_MODULE = re.compile(r"^src\.[a-z_]+\.coaching_types\.([a-z_][a-z0-9_]*)(?:\.|$)")
# The files whose literal `importlib.import_module` / `__import__` calls count as imports (RFC §7.1: `src/*/coaching*`).
DYNAMIC_SCAN = re.compile(r"^src/[^/]+/coaching")

# Learning is the first type (decision D1). It is a type package by decision before any of its folders exist, so the
# literal test bans its names from the kernel from P1 on; every other package id comes from its folders.
SEED_TYPE_PACKAGES: Tuple[str, ...] = ("learning",)


def _module_of_path(path: str) -> str:
    return path[:-3].replace("/", ".") if path.endswith(".py") else path.rstrip("/").replace("/", ".")


KERNEL_MODULE_PREFIXES: Tuple[str, ...] = tuple(_module_of_path(p) for p in KERNEL_DIRS + KERNEL_FILES)


def _under(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(prefix + ".")


def is_kernel_file(rel: str) -> bool:
    return rel in KERNEL_FILES or rel.startswith(KERNEL_DIRS)


def is_kernel_module(module: str) -> bool:
    return any(_under(module, p) for p in KERNEL_MODULE_PREFIXES)


def type_package_of_file(rel: str) -> Optional[str]:
    m = TYPE_DIR.match(rel)
    return m.group(1) if m else None


def type_package_of_module(module: str) -> Optional[str]:
    m = TYPE_MODULE.match(module)
    return m.group(1) if m else None


def is_coaching_types_module(module: str) -> bool:
    """Any module under a layer's `coaching_types` package, the package itself included."""
    return re.match(r"^src\.[a-z_]+\.coaching_types(?:\.|$)", module) is not None


# ----------------------------------------------------------------------------- the Learning list (RFC §6.1)

# Learning's own modules as RFC §6.1 measures them at `0483c37`: 39 modules, 30 in `src/domain/`, 9 in
# `src/services/`, 6,191 lines. The 15 deleted ones are named in §6.1 and §6.3; the 24 kept ones are what is left of
# the Learning modules in those two folders (19 domain, 3,707 lines; 5 services, 682 lines), which §5.6.1 maps to
# their new homes (`topic_map` is the one the RFC names only there). The counts and line totals were checked against
# the tree when this list was written.
#
# The list only shrinks, and it may not rot: `test_learning_list_names_existing_modules` fails when a listed module
# is gone. The PR that deletes a module (P5a, P5b1, P5b2) or moves it under `src/*/coaching_types/` (P6, P7) deletes
# its line here; a moved module is covered from then on by the wall's ban on `coaching_types`.
LEARNING_MODULES: Tuple[str, ...] = (
    # deleted in P5a (the clock)
    "src.domain.learning_clock_state",
    "src.domain.learning_clock_round",
    "src.domain.learning_clock_texts",
    "src.domain.learning_lesson_offer",
    "src.domain.target_stuck",
    "src.services.learning_clock_service",
    # deleted in P5b1 (the session and the state block)
    "src.domain.learning_session",
    "src.domain.lesson_pause",
    "src.domain.learning_run_start",
    "src.domain.learning_state",
    "src.domain.learning_state_inputs",
    "src.services.learning_signal_reader",
    # deleted in P5b2 (the old ledgers)
    "src.domain.course_record_write",
    "src.services.learning_journal_writer",
    "src.services.learning_silence_reader",
    # kept, moved in P6 (domain)
    "src.domain.course_map",
    "src.domain.course_pack",
    "src.domain.learner_record_texts",
    "src.domain.learner_record_write",
    "src.domain.learning_signal",
    "src.domain.learning_signal_finders",
    "src.domain.learning_signal_texts",
    "src.domain.learning_silence",
    "src.domain.lesson_call",
    "src.domain.phrase_sheet",
    "src.domain.topic_map",
    "src.domain.tutor_binding",
    "src.domain.tutor_call_block",
    "src.domain.tutor_call_review_texts",
    "src.domain.tutor_lesson_opening",
    "src.domain.voice_learnt_phrases",
    "src.domain.voice_lesson_note",
    "src.domain.word_leech",
    "src.domain.word_schedule",
    # kept, moved in P7 (services)
    "src.services.lesson_call_item_type",
    "src.services.tutor_binding_service",
    "src.services.tutor_call_handoff_service",
    "src.services.tutor_call_review_task",
    "src.services.tutor_call_service",
)


def is_learning_module(module: str) -> bool:
    return any(_under(module, m) for m in LEARNING_MODULES)
