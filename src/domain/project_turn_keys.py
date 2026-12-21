"""Keys the project turn path shares between the chat handler and Smart (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2).

`PROJECT_EXECUTION_KEY` rides the turn's context in a project channel: the project's execution setting (provider, tier,
thinking effort as stored) as a plain dict, None when the project has none; Smart builds the pinned override from it.
The metadata keys are read by the handler from the agent response's metadata: the rendered tool activity of this turn
(`render_tool_activity`, set by Smart) and the prompt size of the turn's last LLM call (every input leg, set by Smart from
the delegation engine; None when that call reported no usage);
`FALLBACK_ANSWER_METADATA_KEY` is set by the handler itself on a reply that is the fallback's.
`REQUEST_FRAME_METADATA_KEY` carries the `RequestFrame` of a project turn (set by Smart, §5.5): the handler saves it
after an owner turn only, stamped with the stored turn's seq.
`USER_MESSAGE_AT_METADATA_KEY` carries the `created_at` (epoch seconds) Smart stamped the turn's live user message with
(set by Smart in project mode): the handler stores it on the owner turn, so the history renders the same stamp (§5.3).
`HISTORY_NEXT_SEQ_KEY` is the key of a project history's `Session.metadata` (set by `ProjectHistoryReader`): the seq
the store would give the next turn, read with the history's turns (`GenerationHistory.next_seq`). Smart returns it under
`HISTORY_MARK_METADATA_KEY` in project mode, and the handler stores it on the owner turn as its `history_mark` (§5.3).
`TURN_NOTE_METADATA_KEY` carries the `ReplyNote` the reply held (scrubbed; set by Smart in project mode, absent when the
reply carried none): the handler (owner turn) and the notification service (background run) store it with the run's start
mark (`ProjectSessionService`).
`SPOKEN_TURN_KEY` rides the context of a chat turn whose owner message holds the transcript of a voice note (True; absent
otherwise), set by the handler where it transcribes (`decisions/voice_message_transcription.md`). Smart reads it in a
Learning project's run: the transcript is the owner's request, never evidence of their language (the turn's note and
`learner_record`'s refusal of a word's result).
`RECORD_DAY_KEY` rides the context of a project run that dates its record writes by a day other than the run's own: a
run started for something that happened on another day (a call review, for the day the call was held, in the owner's
zone) passes that day through `notify`, and the run's record tool dates its writes by it (`record_day_of` reads it
back; any value that is not a `YYYY-MM-DD` day is no day, and the run dates by its own). General since
COACHING_PLATFORM_RFC §6.2 rows 4 and 26; `tutor_call_review_texts` re-exports it.
"""
from datetime import date
from typing import Any, Optional

PROJECT_EXECUTION_KEY = "project_execution"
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
TURN_NOTE_METADATA_KEY = "turn_note"             # the reply's `ReplyNote`, project mode; absent when the reply held none
RECORD_DAY_KEY = "run_record_day"                 # a project run's own record day, `YYYY-MM-DD` (module docstring)


def record_day_of(value: Any) -> Optional[date]:
    """The day a run context's `RECORD_DAY_KEY` value names (`YYYY-MM-DD`); None for no value or any other."""
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
