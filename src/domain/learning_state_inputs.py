"""What the Learning state renderer reads (alek-ops `designs/learning_state_layer.md` v0.2 §2.1, §9.1). Pure: stdlib and
domain only.

At the start of every Learning run code reads the project's record and files and renders one data-only block, the
turn's state part and the ranker's `LEARNING STATE` section from one renderer. This value is everything that renderer
reads, already parsed, and nothing it computes: the renderer derives every line (the open items of each map part, the
checks due, today's round, the session's age and lapse) from these values, and decides nothing for the tutor.

A source that could not be read this run is named in `unread` and its value is left empty: the renderer then says what
could not be read, never "none" (a failed record read never says "no session").

Public interface:
    LearningStateSource
    LearningStateInputs(now, today, stage_level, modes_in_force, course_map, targets, blocks, phrases, words, round_cap,
                        round_sent_today, session, pause, note, unread)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import FrozenSet, Optional, Tuple

from .course_map import CourseMap
from .learning_note import LearningNote
from .learning_session import LearningSession
from .lesson_pause import LessonPause
from .project_registry import RegistryRecord
from .topic_map import Block, Phrase
from .word_schedule import ROUND_CAP, DueWord


class LearningStateSource(str, Enum):
    """A source the state is read from, named when it could not be read this run."""
    RECORD = "project record"       # the session and the latest note
    COURSE_MAP = "course_map.md"
    TARGETS = "targets.md"
    TOPICS = "topics.md"
    WORDS = "words.md"
    PROFILE = "profile.md"


@dataclass(frozen=True)
class LearningStateInputs:
    """The renderer's input (module docstring).

    - `now`: the run's start mark; `today`: the learner's day (in their zone);
    - `stage_level`: the level the project's current mode corrects up to (the type's `stage_corrects`), None for a
      project with no mode;
    - `modes_in_force`: the profile's modes not ended, as written;
    - `course_map`: the project's course map, None when the project holds none;
    - `targets`: targets.md's records in file order; `blocks` and `phrases`: topics.md's blocks and words.md's phrases
      (`topic_map`); `words`: words.md's words with a readable clock (`due_today` over them at `round_cap`);
    - `round_sent_today`: the clock's round went out on `today` (`LearningClockState.last_sent_on`);
    - `session`: the open session, None when none is open; `pause`: what the session record says since the learner's
      previous turn (`learning_session.session_lapsed`);
    - `note`: the latest note, None when no reply carried one yet;
    - `unread`: the sources that could not be read this run.
    """
    now: datetime
    today: date
    stage_level: Optional[str] = None
    modes_in_force: Tuple[str, ...] = ()
    course_map: Optional[CourseMap] = None
    targets: Tuple[RegistryRecord, ...] = ()
    blocks: Tuple[Block, ...] = ()
    phrases: Tuple[Phrase, ...] = ()
    words: Tuple[DueWord, ...] = ()
    round_cap: int = ROUND_CAP
    round_sent_today: bool = False
    session: Optional[LearningSession] = None
    pause: LessonPause = LessonPause()
    note: Optional[LearningNote] = None
    unread: FrozenSet[LearningStateSource] = frozenset()
