"""The text the learning clock hands to the run it starts (one TurnEvent and the alert frame), and the leech's fact.

Model-read text. The alert frame is the run's own message (`[System: ...]`, kept in the project's history and sent
again on later turns), so it only names what started the run; the event header, keyed for this run alone, says what
the run is and how its lines read; each line is a task the clock woke for: the round, pointing to the review skill and
naming the block the next lesson is for when there is one; on the day a silence reaches a week
(`learning_silence.ClockStep.COMEBACK`) the comeback line, pointing to the comeback skill, with the days counted; or,
on a day with no words due and a lesson owed (`learning_lesson_offer`), the lesson offer, one line that offers the next
lesson and never starts it (the block named, or with no topic map an invitation to pick a situation). The offer and
the round's next step also carry the topics left waiting (`learning_lesson_offer.waiting_topics`), counted facts the
model may choose one from: one proposal, never two; each value has its own text, built here. The clock wakes only for a task, never for a fact alone: code signals reach a
run through its ranker calls (`learning_signal`), whatever started it, and never ride the event. The facts code needs
the model to see (the skill to open, how many words are due, how long the learner has been quiet) are fixed here, and
so is the leech's fact (`leech_fact`), which the finder writes.

Public interface:
    ROUND_SKILL, COMEBACK_SKILL, LESSON_SKILL, EVENT_HEADER, ALERT_FRAME, alert_frame(slug),
    round_line(words_due, next_block=None, waiting=()), lesson_offer_line(block_name, topic_name, waiting=()),
    LESSON_OFFER_NO_MAP_LINE,
    comeback_line(last_active, quiet_days), leech_fact(record_id, word, reason, fails)
"""
from __future__ import annotations

from datetime import date
from typing import Final, Mapping, Optional, Sequence, Tuple

from .learning_lesson_offer import WaitingTopic
from .learning_signal import signal_value
from .word_leech import RECENT_WINDOW, LeechReason
from .workspace import run_folder_sentence

ROUND_SKILL: Final[str] = "lang-word-review"
COMEBACK_SKILL: Final[str] = "lang-comeback"
LESSON_SKILL: Final[str] = "lang-lesson"
EVENT_HEADER: Final[str] = (
    "This run was started by the learning clock of this project, not by the learner. Once a day, at the start of the "
    "learner's window, code reads the learner's words and starts a run when a task waits for the tutor. The lines "
    "below say what: a line starting with Round says that words are due today and how many; a line starting with "
    "Quiet says that the learner has been silent for a week, and stands in place of the round; a line starting with "
    "Lesson offer says that no words are due today and a lesson is owed, and asks for one line that offers it. Take "
    "every line up in this one answer. The learner is not present: what you write reaches them as a message in this "
    "channel, and they answer when they have time.")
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


_OFFER_ONCE: Final[str] = (
    "Code sends no other lesson offer until the learner is active again, so this one line is the whole invitation.")
_START_LATER: Final[str] = f"it starts when the learner says they want it, by the {LESSON_SKILL} skill."
_LESSON_STARTS_LATER: Final[str] = f"the lesson starts when the learner says they want it, by the {LESSON_SKILL} skill."
_WAITING_RULES: Final[str] = (
    "A return to a waiting topic is a plain offer, never something the learner owes. When the learner answers that a "
    "topic is no longer needed, set the plan of that topic's open blocks in topics.md to dropped.")


def _named(block: Tuple[str, str]) -> str:
    return f"the block {signal_value(block[0])} of the topic {signal_value(block[1])}"


def _waiting_facts(waiting: Sequence[WaitingTopic]) -> str:
    """The waiting topics as counted facts, each quoted by `signal_value` (the model wrote the names)."""
    return "Other topics are left waiting: " + "; ".join(
        f"{signal_value(w.topic)}, no word added for {w.idle_days} days, next block {signal_value(w.next_block)}"
        for w in waiting) + "."


def _choice(block: Tuple[str, str]) -> str:
    return (f"{_named(block)}, or, when you judge that a waiting topic matters more for the learner's life now, that "
            "topic's next block")


def round_line(words_due: int, next_block: Optional[Tuple[str, str]] = None,
               waiting: Sequence[WaitingTopic] = ()) -> str:
    """The event's line pointing to the review skill (the round is an event, not a moment); with `next_block` (the
    block's name and its topic, `topic_map.next_block`), also the lesson to propose as the next step, and with
    `waiting` (`learning_lesson_offer.waiting_topics`) the topics left waiting to choose from, every record value quoted
    by `signal_value` (the model wrote them). Without `next_block`, the text is the round alone."""
    line = (f"Round of words: {words_due} due today. Load the {ROUND_SKILL} skill with use_skill and run the round by "
            "it; due_today gives the words.")
    if next_block is None:
        return line
    if not waiting:
        return (f"{line} The next step after the round is a lesson on {_named(next_block)}: name it as an offer in one "
                f"line at the end of this message, and do not start the lesson in this run; {_START_LATER}")
    return (f"{line} The next step after the round is one lesson. The block the map puts next is {_named(next_block)}. "
            f"{_waiting_facts(waiting)} Choose the one lesson to propose: {_choice(next_block)}. Name it as an offer "
            "in one line at the end of this message, one proposal and never two, and do not start the lesson in this "
            f"run; {_START_LATER} {_WAITING_RULES}")


def lesson_offer_line(block_name: str, topic_name: str, waiting: Sequence[WaitingTopic] = ()) -> str:
    """The event's line on a day with no words due and a lesson owed (`learning_lesson_offer`): the block the next
    lesson is for (`topic_map.next_block`) and its topic, and with `waiting` the topics left waiting to choose from,
    every record value quoted by `signal_value` (the model wrote them)."""
    block = (block_name, topic_name)
    if not waiting:
        return (f"Lesson offer: no words are due today, and the learner's next lesson is waiting: {_named(block)}. "
                "Write one line that offers this lesson and names its block, and nothing else: do not start the lesson, "
                f"teach no phrase and ask no question of practice in this run; {_LESSON_STARTS_LATER} "
                + _OFFER_ONCE)
    return (f"Lesson offer: no words are due today, and the learner's next lesson is waiting. The block the map puts "
            f"next is {_named(block)}. {_waiting_facts(waiting)} Write one line that offers one lesson and names its "
            f"block: {_choice(block)}; one proposal, never two, and nothing else: do not start the lesson, teach no "
            f"phrase and ask no question of practice in this run; {_LESSON_STARTS_LATER} "
            f"{_WAITING_RULES} " + _OFFER_ONCE)


LESSON_OFFER_NO_MAP_LINE: Final[str] = (
    "Lesson offer: no words are due today, and this project has no topic map yet, so no lesson has a block to start "
    "from. Write one line that invites the learner to name a situation of their everyday life to start on, and nothing "
    "else: do not start a lesson and write no map in this run; the lesson starts when the learner answers, by the "
    f"{LESSON_SKILL} skill. " + _OFFER_ONCE)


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
