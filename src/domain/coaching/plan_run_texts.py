"""The texts of the plan run (COACHING_PLATFORM_RFC §5.4.8), a run of the coach's own that makes the next plan while the
client is away: its frame and event, and the answers of the tools whose use it has not. Pure: stdlib and domain. Code
texts, shipped by deploy.

Model-read text. The frame is the run's own message and only names what started it. The header, keyed for this run alone
and never stored, says what the run is for, who reads what comes of it and what it can and cannot do; the line below it
names what is due. The rules that must hold are code's: nothing of this run is posted, the tools refuse a sitting and,
while one is open, a unit plan in force. They hold no example.

Public interface:
    PLAN_FRAME, PLAN_HEADER, plan_event(need) -> (header, lines)
    PLAN_SITTING_OPEN, NO_SITTING_IN_A_PLAN_RUN, PLAN_AFTER_REPLY, PLAN_AFTER_READING
"""
from __future__ import annotations

from typing import Final, Mapping, Tuple

from .plan_due import PlanNeed

PLAN_FRAME: Final[str] = (
    "The coaching programme of this project started this run to make its next plan. What it is for is in the event below.")

PLAN_HEADER: Final[str] = (
    "This run was started by code, not by the client, who is away. A plan takes minutes to think through and write, so "
    "it is not made while they wait for a reply: the reply goes out first, and this run makes the plan. You see what a "
    "chat sees, and the line below names what is due. Load the text of the step that makes it, weigh what the records "
    "hold, and write it as that text says, in as many calls as it takes; what an earlier run already wrote stands, so go "
    "on from there. Nobody reads an answer of yours: nothing is posted, whatever you write as one, so end with an empty "
    "one. What the next reply needs to know of this run goes into your note, which it is shown: what was decided and "
    "why, and what the client is to hear when they next sit down with you, above all how long the way is and what will "
    "be reached by when, if that is new. A note you are shown of such a run before this one gives way to yours, so take over "
    "what the client has still not heard. What only the client knows is not asked here and not guessed: plan with what "
    "there is and leave the question to the note. There are no words of theirs in this run, so it records no evidence, "
    "and no sitting is opened in it. When the plan stands, or cannot be made yet, end: a run that leaves it open is "
    "made again a few times, and after that it is planned in the chat.")

_DUE: Final[Mapping[PlanNeed, str]] = {
    PlanNeed.FINDINGS: ("due: the findings of the plan check are in: answer each, bring the checked plan into force, mended "
                        "or as it was, and then plan the unit that comes next if none is in progress"),
    PlanNeed.MAP: "due: the programme plan, and after it, when no unit is in progress, the plan of the unit it opens with",
    PlanNeed.UNIT: ("due: the plan of the unit that comes next, or, while a unit is in progress, its lines still to run in "
                    "a new version of its plan"),
    PlanNeed.REVIEW: ("due: the review of what the open re-plan triggers name: something the plan rests on is gone or has "
                      "moved. Weigh what hangs on it, write the review, and then redraw it in this run: first of all the "
                      "lines still to run, since the next sitting takes the first of them and is to serve what counts now, "
                      "and the programme plan where it hangs on the same thing"),
}


def plan_event(need: PlanNeed) -> Tuple[str, Tuple[str, ...]]:
    return PLAN_HEADER, (_DUE[need],)


PLAN_SITTING_OPEN: Final[str] = (
    "a sitting is open: the client came back while this run was planning, and a new unit plan would move the lines under "
    "it. Nothing was saved; leave it, a run after the sitting makes the plan")
PLAN_AFTER_REPLY: Final[str] = (
    "this is work on the plan, and the client is waiting for your reply: a run of your own does it after the reply, or "
    "after the sitting while one stays open, from these same records, so nothing of it is lost and none of it is made here, by "
    "another step neither. Answer the client now. "
    "They may talk of the plan as long as they like: what they want of it is recorded with the other steps, and that run "
    "reads it")
PLAN_AFTER_READING: Final[str] = (
    "this is work on the plan, and the plan waits: it rests on what the client's own words in the last sitting show, and these "
    "are read once the talk they were said in has gone quiet. A run of your own makes it after that, from the records as they stand "
    "then, so nothing of it is lost and none of it is made here, by another step neither. Answer the client now. "
    "They may talk of the plan as long as they like: what they want of it is recorded with the other steps, and that run "
    "reads it")
NO_SITTING_IN_A_PLAN_RUN: Final[str] = (
    "this run was started by code to make a plan and the client is not present, so no sitting opens in it; it opens in "
    "the chat, when they come")
