"""The default `voice-notes` skill: the starting instruction by which the bot goes through the owner's voice notes
(VOICE_NOTES_RFC §10.5).

A custom skill, not a system one: each owner gets this copy once (`SkillService.seed`, §10.2 step 3) and then owns
it, revising it through `draft_skill` and `$skill save`. It must never move under `src/skills/`, whose names are
reserved, or no owner could hold a skill of this name. A change here reaches only owners seeded after it.

Deliberately short (owner, 2026-12-14: keep it simple): it says what the notes are and asks the bot to agree with the
owner how to sort them. The owner grows it in words; rules are added only when practice shows they are needed.
"""

from .skill import Skill
from .voice_note import VOICE_NOTE_SKILL_NAME      # the one definition of the skill's name (§10.2, §10.5)

VOICE_NOTE_SKILL_DESCRIPTION = (
    "Use when the owner's voice notes are handed to you, and when the owner talks about voice notes or how to handle "
    "them."
)

VOICE_NOTE_SKILL_BODY = """\
# Voice notes

The owner records voice notes on the phone, speaking aloud, and they reach you through the owner's inbox. Each note is \
transcribed and kept as its own file in the workspace, word for word; the transcript can contain recognition errors. \
The notes can be about anything: reminders, thoughts aloud, ideas, something to remember, text to keep, and more.

This is the starting version of the owner's own instruction for these notes, and nothing in it is settled yet. Go \
through the notes, tell the owner briefly what came in, and propose how you could sort them and what to do with each; \
do it once the owner agrees. Ask the owner how they want their notes sorted and handled, and when the owner tells you, \
offer to rewrite this skill accordingly.
"""


def default_voice_note_skill() -> Skill:
    """The default copy every owner is seeded with once (VOICE_NOTES_RFC §10.2 step 3)."""
    return Skill(name=VOICE_NOTE_SKILL_NAME, description=VOICE_NOTE_SKILL_DESCRIPTION, body=VOICE_NOTE_SKILL_BODY)
