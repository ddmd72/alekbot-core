"""The texts the kernel's day run hands to the run it starts (COACHING_PLATFORM_RFC §5.4.1, §5.4.6). Pure: stdlib
only. Code texts, shipped by deploy.

Model-read text. The frame is the run's own message (history keeps it, bare: the host frames it), so it only names
what started the run. The header, keyed for this run alone and never stored, says what the run is for, who reads its
answer and how the lines below it read; the lines are the day plan's: the row in one word, then the type's composed
content, then each day line led by its kind word. The rules that must hold are code's (the coaching tool refuses
every write of this run; the day plan chose the row); the texts explain them. They hold no example.

Public interface:
    DAY_FRAME, DAY_HEADER, ROW_LINE, OFFER_BARE_LINE, OFFER_LINE, OFFER_INSTEAD_LINE, UNIT_OVER, NEXT_UNIT_UNPLANNED,
    INTAKE_NOT_THROUGH, NO_UNIT_PLAN, SCHEDULING_LINE, RE_ASK_LINE, QUIET_LINE, DAY_RUN_REFUSED
"""
from __future__ import annotations

from typing import Final

DAY_FRAME: Final[str] = (
    "The coaching programme of this project started this run: it is the client's daily message for today. What it "
    "is for is in the event below.")

DAY_HEADER: Final[str] = (
    "This run was started by code, not by the client. Once each client day, at the start of the window the client "
    "agreed, the coaching kernel reads the programme's records, chooses the one row of today's daily message and asks "
    "the programme's type for the practice that fills it. Your answer is that message: it reaches the client in this "
    "channel as the day's one unprompted message from the programme, they are not present, and they answer when they "
    "have time. The first line below names the row in one word: welcome (the first day back after a dated pause), "
    "pause note (the one note a long open pause gets), pause practice (a small practice the pause allows, "
    "every third day of it unless the client asked for more), comeback (the one line after a week of silence, which neither mentions the silence nor asks about it), or practice. The lines after it are the practice the type composed for "
    "the row; a line that says smaller means the client has been quiet, so the message is lighter, not longer. Then "
    "each day line starts with its kind: a sitting offer offers today's sitting, with what the next line is about when it says so, "
    "or, with no line ahead, what stands in its place, and never starts it; a scheduling question asks, once, whether the agreed sitting days still suit, since several "
    "went by without a sitting; a re-ask means the client takes one unprompted message a day, so this message also "
    "carries a question you would otherwise have asked apart. Of the next line the client hears no more than what it is "
    "about: the rest of its plan, a scene and what waits in it above all, is for the sitting, and told beforehand it is "
    "spent. Take every line up in this one answer. Nothing is "
    "recorded in this run: the coaching tool refuses every write here, and what the client answers is recorded in the "
    "turn their answer starts.")

ROW_LINE: Final[str] = "row: {row}"
OFFER_BARE_LINE: Final[str] = "sitting offer: today is an agreed sitting day"      # how every offer begins
OFFER_LINE: Final[str] = "sitting offer: today is an agreed sitting day; the next line is about {what}"
OFFER_INSTEAD_LINE: Final[str] = "sitting offer: today is an agreed sitting day; {instead}"
UNIT_OVER: Final[str] = "no line of the unit is left, its end is still to be held"
NEXT_UNIT_UNPLANNED: Final[str] = "the last unit is over, and no plan of the next one is in force yet"
INTAKE_NOT_THROUGH: Final[str] = "the intake is not through yet"
NO_UNIT_PLAN: Final[str] = "no unit plan is in force yet"
SCHEDULING_LINE: Final[str] = "scheduling question: {missed} agreed sitting days in a row went by without a sitting"
RE_ASK_LINE: Final[str] = "re-ask: the client's limit is one unprompted message a day"
QUIET_LINE: Final[str] = "smaller message: the client has written nothing for some days"

DAY_RUN_REFUSED: Final[str] = (
    "Tool note: nothing was written: this run is the client's daily message, started by code while the client is not "
    "present, so it records nothing; what they answer is recorded in the turn their answer starts.")
