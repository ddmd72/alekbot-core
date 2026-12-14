"""The text code hands to the voice-notes wake-up turn (VOICE_NOTES_RFC §10.4, §10.6): the alert frame and the keyed
TurnEvent header, in two variants. Pure: stdlib only.

Model-read text. Two parts with two lives:
- The **frame** is the run's own message. History keeps it as the user part of the wake-up turn, and the memory
  consolidator reads every user part as the owner's words, so it says only that notes are waiting and how many: no
  transcript, no path, no instruction. Its stored form starts with `[System:` (`history_line`), the prefix by which the
  fact review and the consolidator know a line is not the owner's (`SYSTEM_FRAME_PREFIX`); it is never keyed.
- The **header** is turn-local, keyed with the turn's key by the orchestrator and never stored. It says only that new
  notes arrived and that their files follow, and points the bot at the owner's skill, which holds everything else (owner,
  2026-12-14: keep it simple). Its lines (the TurnEvent's) are the notes' file paths, so the transcripts reach the bot
  only as `workspace` tool results, never as a stored message.
The second header variant is for an owner whose skill is missing (the seed was refused, or the owner deleted it): the
bot tells the owner the notes arrived and asks how to handle them.

Public interface:
    VOICE_NOTES_WAKE_ORIGIN          `notify`'s origin_detail (logs tell the wake-up apart by it)
    alert_frame(count) -> str        the live alert (notify wraps it in `[System: ...]`)
    history_line(count) -> str       the frame as history keeps it
    event_header(skill_present) -> str
"""
from __future__ import annotations

from typing import Final

from .voice_note import VOICE_NOTE_SKILL_NAME

VOICE_NOTES_WAKE_ORIGIN: Final[str] = "voice_notes_wake"


def alert_frame(count: int) -> str:
    """The run's message: the owner's voice notes recorded since the last hand-over are waiting, and how many."""
    noun = "note" if count == 1 else "notes"
    return f"The owner's voice {noun} recorded since the last hand-over {'is' if count == 1 else 'are'} waiting: {count}."


def history_line(count: int) -> str:
    """The frame as the session stores it: a `[System: ...]` line, never keyed."""
    return f"[System: {alert_frame(count)}]"


_WHAT_THE_NOTES_ARE = (
    "This turn was started by code, not by the owner: new voice notes from the owner have arrived in the owner's "
    "inbox. The lines below are their workspace files, oldest first; read them with the workspace tool. ")


def event_header(skill_present: bool) -> str:
    """The keyed header over the notes' paths. `skill_present`: the owner has a `voice-notes` skill."""
    if skill_present:
        return (_WHAT_THE_NOTES_ARE
                + f"Load the owner's {VOICE_NOTE_SKILL_NAME} skill with use_skill and go through the notes by it.")
    return (_WHAT_THE_NOTES_ARE
            + f"The owner has no {VOICE_NOTE_SKILL_NAME} skill now: tell the owner the notes have arrived and ask how "
            "they want them handled.")
