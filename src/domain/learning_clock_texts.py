"""The text the learning clock hands to the run it starts (one TurnEvent and the alert frame), and the leech's fact.

Model-read text. The alert frame is the run's own message (`[System: ...]`, kept in the project's history and sent
again on later turns), so it only names what started the run; the event header, keyed for this run alone, says what
the run is and how its lines read; each line is a task the clock woke for: the round, pointing to the review skill, or
on the day a silence reaches a week (`learning_silence.ClockStep.COMEBACK`) the comeback line, pointing to the
comeback skill, with the days counted. The clock wakes only for a task, never for a fact alone: code signals reach a
run through its ranker calls (`learning_signal`), whatever started it, and never ride the event. The facts code needs
the model to see (the skill to open, how many words are due, how long the learner has been quiet) are fixed here, and
so is the leech's fact (`leech_fact`), which the finder writes.

Public interface:
    ROUND_SKILL, COMEBACK_SKILL, EVENT_HEADER, ALERT_FRAME, alert_frame(slug), round_line(words_due),
    comeback_line(last_active, quiet_days), leech_fact(record_id, word, reason, fails)
"""
from __future__ import annotations

from datetime import date
from typing import Final, Mapping

from .learning_signal import signal_value
from .word_leech import RECENT_WINDOW, LeechReason
from .workspace import run_folder_sentence

ROUND_SKILL: Final[str] = "lang-word-review"
COMEBACK_SKILL: Final[str] = "lang-comeback"
EVENT_HEADER: Final[str] = (
    "This run was started by the learning clock of this project, not by the learner. Once a day, at the start of the "
    "learner's window, code reads the learner's words and starts a run when a task waits for the tutor. The lines "
    "below say what: a line starting with Round says that words are due today and how many; a line starting with "
    "Quiet says that the learner has been silent for a week, and stands in place of the round. Take every line up in "
    "this one answer. The learner is not present: what you write reaches them as a message in this channel, and they "
    "answer when they have time.")
ALERT_FRAME: Final[str] = "The learning clock of this project started this run; what it found is in the event below."


def alert_frame(slug: str) -> str:
    """The clock's frame for project `slug`: `ALERT_FRAME` and the run's folder, said here because a project without a
    channel has no project block to say it."""
    return f"{ALERT_FRAME} {run_folder_sentence(slug)}"

_LEECH_FACTS: Final[Mapping[LeechReason, str]] = {
    LeechReason.FAILS_AFTER_PASS: "has failed {fails} times since its first right answer after a pause",
    LeechReason.RECENT_FAILS: "failed {fails} times among its most recent answers, the last " + str(RECENT_WINDOW)
                              + " at most",
    LeechReason.FAILED_AGAIN: "has failed {fails} more times since its last measure",
}


def round_line(words_due: int) -> str:
    """The event's line pointing to the review skill (the round is an event, not a moment)."""
    return (f"Round of words: {words_due} due today. Load the {ROUND_SKILL} skill with use_skill and run the round by "
            "it; due_today gives the words.")


def comeback_line(last_active: date, quiet_days: int) -> str:
    """The event's line on the day the learner's silence reaches a week (`learning_silence.clock_step`): the days
    counted and the last active day, what this run is for, and the skill that holds the way back."""
    return (f"Quiet: the learner has not written in this project and has had no call with the voice tutor bound to it "
            f"for {quiet_days} days, since {last_active.isoformat()}. This run is the one message this silence gets: code "
            "sends no round today and nothing more until the learner is active again, so this message is what the way "
            f"back starts from. Load the {COMEBACK_SKILL} skill with use_skill and write it by it.")


def leech_fact(record_id: str, word: str, reason: LeechReason, fails: int) -> str:
    """The one-line fact of a leech signal: the record id (code's canonical form, which the record parser already holds
    to its pattern), the word quoted by `signal_value`, and the fails counted."""
    return f"word {record_id} {signal_value(word)} " + _LEECH_FACTS[reason].format(fails=fails)
