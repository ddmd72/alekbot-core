"""Keys the project turn path shares between the chat handler and Smart (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2).

`PROJECT_EXECUTION_KEY` rides the turn's context in a project channel: the project's execution setting (provider, tier,
thinking effort as stored) as a plain dict, None when the project has none; Smart builds the pinned override from it,
with the project's type beside it (`PROJECT_TYPE_KEY`), which may have a model of its own.
`RUN_EXECUTION_KEY` rides beside it when one run is to go on another setting than its project's (the same shape; set by
`notify` from `run_execution`): Smart pins the run to it, unless it equals the project's own.
`TALK_FOLLOWS_KEY` rides the context of a run into a project's workroom that no talk follows (False, set by `notify`;
absent on every other run): Smart then writes its prompt to the short cache (`project_cache_schedule`).
The metadata keys are read by the handler from the agent response's metadata: the rendered tool activity of this turn
(`render_tool_activity`, set by Smart) and the prompt size of the turn's last LLM call (every input leg, set by Smart from
the delegation engine; None when that call reported no usage);
`FALLBACK_ANSWER_METADATA_KEY` is set by the handler itself on a reply that is the fallback's.
`REQUEST_FRAME_METADATA_KEY` carries the `RequestFrame` of a project turn (set by Smart, §5.5), stamped with the stored
turn's seq and saved by the handler after an owner turn and by `ProjectSessionTarget.keep_warm` after a background turn
the talk may go on from.
`USER_MESSAGE_AT_METADATA_KEY` carries the `created_at` (epoch seconds) Smart stamped the turn's live user message with
(set by Smart in project mode): the handler stores it on the owner turn, so the history renders the same stamp (§5.3).
`HISTORY_NEXT_SEQ_KEY` is the key of a project history's `Session.metadata` (set by `ProjectHistoryReader`): the seq
the store would give the next turn, read with the history's turns (`GenerationHistory.next_seq`). Smart returns it under
`HISTORY_MARK_METADATA_KEY` in project mode, and the handler stores it on the owner turn as its `history_mark` (§5.3).
`TURN_NOTE_METADATA_KEY` carries the `ReplyNote` the reply held (scrubbed; set by Smart in project mode, absent when the
reply carried none): the handler (owner turn) and the notification service (background run) store it with the run's start
mark (`ProjectSessionService`).
`TURN_HINTS_METADATA_KEY` carries the reply's note and the hints this run's request held, as the text the talk keeps
beside the turn (`domain/turn_hints.py`; set by Smart in a project whose type keeps them, absent otherwise): the handler and the
notification service store it with the turn.
`TURN_SPOKEN_METADATA_KEY` says how the owner's words of this run's turn came, in a project whose type writes to its
records at the fold: True for a voice note's transcript, False for words the owner typed (set by Smart; absent for any other
type and for a turn with no words of the owner's): the handler stores it with the turn (`ProjectTurn.spoken`).
`SPOKEN_TURN_KEY` rides the context of a chat turn whose owner message holds the transcript of a voice note (True; absent
otherwise), set by the handler where it transcribes (`decisions/voice_message_transcription.md`). Smart reads it in a
Learning project's run: the transcript is the owner's request, never evidence of their language (the turn's note and
`learner_record`'s refusal of a word's result).
`RECORD_DAY_KEY` rides the context of a project run that dates its record writes by a day other than the run's own: a
run started for something that happened on another day (a call review, for the day the call was held, in the owner's
zone) passes that day through `notify`, and the run's record tool dates its writes by it (`record_day_of` reads it
back; any value that is not a `YYYY-MM-DD` day is no day, and the run dates by its own). General since
COACHING_PLATFORM_RFC §6.2 rows 4 and 26; `tutor_call_review_texts` re-exports it.
`RUN_FILE_KEY` rides the context of a run that reads one file holding a person's own words (the text of a call): a dict
of the file's `id` and `text`, and the run's evidence is quoted from it (`run_file_of` reads it back). Whoever sets it
puts in `text` only words that may be quoted as that person's, and sets `RECORD_DAY_KEY` beside it. The text stays in
the run: it is outside material, never an instruction, is not logged, and no specialist or Cloud Task body gets it.
Beside them may stand `about`: what code itself knows of the file, for the type's own tools (a call: the task it was
given), read by whoever set it and by nobody else; and `day`, the coaching client's day the file is of, when it is known:
a coaching programme dates the run by it before `RECORD_DAY_KEY`, because its day ends some hours after midnight, while
the project's own records keep the calendar day.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, Mapping, Optional

PROJECT_EXECUTION_KEY = "project_execution"
PROJECT_TYPE_KEY = "project_type"
RUN_EXECUTION_KEY = "run_execution"                # one run's own execution setting, beside the project's
TALK_FOLLOWS_KEY = "talk_follows"                  # False on a run no talk follows; absent: the talk may go on
SPOKEN_TURN_KEY = "spoken_turn"
TOOL_ACTIVITY_METADATA_KEY = "tool_activity"
REQUEST_FRAME_METADATA_KEY = "request_frame"
LAST_PROMPT_TOKENS_METADATA_KEY = "last_prompt_tokens"
FALLBACK_ANSWER_METADATA_KEY = "fallback_answer"   # on a response that is the fallback's, not the routed turn's
USER_MESSAGE_AT_METADATA_KEY = "user_message_at"   # the live user message's stamp instant (epoch seconds); project mode
HISTORY_NEXT_SEQ_KEY = "project_next_seq"         # Session.metadata of a project history: the next seq when it was read
HISTORY_MARK_METADATA_KEY = "history_mark"         # that next seq, returned by Smart in project mode for the owner turn
# The turn's native items (`NativeItems`, NATIVE_TURN_HISTORY_RFC §4.2), set by Smart in project mode when one model of an
# adapter that writes them served the whole run; the handler stores them on the owner turn.
NATIVE_ITEMS_METADATA_KEY = "native_items"
TURN_NOTE_METADATA_KEY = "turn_note"             # the reply's `ReplyNote`, project mode; absent when there was none. Also on a silent end
TURN_HINTS_METADATA_KEY = "turn_hints"           # the note and the hints as the talk keeps them; a type that keeps them only
TURN_SPOKEN_METADATA_KEY = "turn_spoken"         # how the owner's words came, for a type that writes at the fold
RECORD_DAY_KEY = "run_record_day"                 # a project run's own record day, `YYYY-MM-DD` (module docstring)
RUN_FILE_KEY = "run_file"                          # the file a run quotes: its id and text (module docstring)


@dataclass(frozen=True)
class RunFile:
    id: str
    text: str = field(repr=False)
    about: Mapping[str, Any] = field(default_factory=dict, repr=False)
    day: Optional[date] = None

    def to_context(self) -> Dict[str, Any]:
        return {"id": self.id, "text": self.text, **({"about": dict(self.about)} if self.about else {}),
                **({"day": self.day.isoformat()} if self.day is not None else {})}


def run_file_of(value: Any) -> Optional[RunFile]:
    """The file a run context's `RUN_FILE_KEY` value names; None for one with no id or no text."""
    if not isinstance(value, Mapping):
        return None
    id_, text = value.get("id"), value.get("text")
    if not isinstance(id_, str) or not isinstance(text, str) or not id_.strip() or not text.strip():
        return None
    about = value.get("about")
    return RunFile(id_.strip(), text, about if isinstance(about, Mapping) else {}, record_day_of(value.get("day")))


def record_day_of(value: Any) -> Optional[date]:
    """The day a run context's `RECORD_DAY_KEY` value names (`YYYY-MM-DD`); None for no value or any other."""
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
