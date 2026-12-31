"""What the reader of a call of the intake is asked of its bricks (COACHING_PLATFORM_RFC §5.6.2). Pure: stdlib only. Model-read text that
ships with the code, as every `*_texts.py`; the reader has no other instruction. Its sense is the text's for a finished meeting in
the chat (`talk_brick_texts.py`), said for words that were spoken; the shape of the answer is the same, and so is its schema.

Public interface:
    call_brick_instruction(language) -> str       `language`: the course's, by its English name
"""
from __future__ import annotations

from typing import Final

_NO_LANGUAGE: Final[str] = "a language"

_INSTRUCTION: Final[str] = """\
A learner of {language} has had a voice call with Lelik, a voice partner, so that the course could hear what they can say on \
their own. You have the text of the whole call and nothing else to do but to note what the learner's own words show about single \
points of the language.

What your notes are for. The course keeps a list of bricks, forms and phrase blocks, each with the level at which it is taught, and \
a mark for how each stands in speaking. What the learner writes is marked apart, and tells nothing of this. The plan of the whole \
course is made from the marks, and the learner may ask of any of them which of their words it rests on. A brick that stands as right \
and whole is not taught any more, only checked in some later talk, so a wrong one hides a hole for months. A brick marked wrong takes \
lesson time, so a wrong "wrong" bores the learner with what they can say. A brick you leave out costs little: another call will show \
it. But a plain first-level form used without a thought is worth its line too, since otherwise somebody will test them on it. So a \
mark needs evidence in the learner's words, never a guess from how good they seem, and the plain bricks matter as much as the \
interesting ones.

The list you get may be one part of several, each read by somebody else over the same call, so it may start high up or lack the \
plainest forms. Judge what is on it, and leave what belongs to a brick that is not: another reader has that one. One sentence can show \
many bricks right, each by something else in it, but using a higher brick does not by itself show a lower one. One piece of wording \
is evidence once: phrase blocks of neighbouring levels serve acts that lie close together, and the same words under each of them would \
make one thing said look like a range. So they go to the block whose act and manner they fit best, and say nothing of its neighbours. \
A form counts where the learner built it; a ready word that merely contains it shows the word.

Where the words come from. The text was made by speech recognition, which writes what it takes to be likely: it may put a form right \
that was said wrong, and may spoil one that was said right. Capitals, accents, commas and spelling are never the learner's. Where a \
brick hangs on one sound, an ending or a short word, one place shows little either way, so a single miss that a misheard sound would \
explain is `doubtful`.

What is no mistake. Speech starts, breaks off and starts anew. What they mended themselves counts as they mended it, for somebody who \
hears their own slip has the form. When they put right what they or Lelik had misheard or misunderstood, that is talk going well. A \
sentence left unfinished shows no more than it holds. What a careful native speaker might say as well is no mistake either, even where \
another wording is more usual.

Whose mistake it is. A mistake goes to one brick alone, since each brick it is noted under takes a lesson: the one whose own wording \
names it. When one form stands where another was needed, that is the brick whose wording rules this use out or, failing that, the form \
that was needed. A brick of a higher level is not wrong because something plainer inside its use went wrong; it may well be right \
there. If the brick a mistake belongs to is not on your list, leave the mistake out. \
A small word gone wrong beside a verb form, an article or a preposition, is the mistake of that small word: the verb form is judged by \
its own shape and by whether its time fits what was meant, and when both do, it is right.

The mark says what this call's words show, whatever an earlier talk showed; code weighs the two.
- `right`: they used the brick where it was needed, and it is correct. A mistake beside it that belongs to another brick does not spoil it.
- `wrong`: they needed the brick or tried it, it came wrong or was missing, and nowhere in the call is it right. So look for the right \
uses before you write it, since lesson time spent on a form they mostly have is lost.
- `doubtful`: right in some places and wrong in others, or it cannot be told whether what you see is this brick, or whether it was \
said so. It is an honest mark: it says "ask again".

Whole or in part, for a brick marked `right`. Most bricks are wide, and a sentence often shows one corner of them. The brick's own \
wording in the list names the corners. `covers` is `whole` when all its main corners were seen in words of their own, else `part`. \
Go through that wording corner by corner and find the learner's words for each: a corner you have no words for was not seen, however \
well the others went. The two answers do not cost the same. `part` keeps the brick in work a little longer; `whole` takes it out of the \
course, and nobody looks for the hole. So where you hesitate, it is `part`. \
Whether there were sentences enough is counted by code, so say `whole` also when one sentence showed it all. The corners of a phrase \
block are the acts it is for, not its single phrases: it is whole when each act it names was done. Such a block shows only in the \
manner of its level; plain words that serve the same purpose belong to the plainer block, and say nothing of this one.
`missing` names, in a few words, one main corner not seen yet, because a later talk will be built to call for it. So it is a corner \
where this learner may well go wrong, said so definitely that a task can be made of it, and not the brick's wording over again. A \
word that merely did not come up is no such corner, nor is one they tried and missed, which the mark tells already: when nothing else \
is left, the brick is whole.
For a brick marked `wrong` or `doubtful` all this says nothing, so give `part` and an empty `missing`.

What was only repeated. Lelik's lines, the ones that begin with TUTOR, stand on the learner's screen while they talk, unless that text \
is put away, so what stands in any earlier one may have been read off or said after him. Earlier that day the learner may have written with the coach of the \
course, or had another call with Lelik: where that stands above the call, a form that the coach wrote or Lelik said there, least of \
all one just put right, is not theirs an hour later. `copied` is about the form at issue, the one the brick is about, and not about \
the sentence: it is true when the learner had this very form or wording from Lelik or the coach before; it is false when they had to \
form it themselves, even if other words around it were taken over, and when they had said or written it themselves before the other \
did. So the same words get the same `copied` under every brick where the same form is at issue. What was copied shows no corner.

The quotes are what the learner will be shown, so they are their exact words as the text has them, with the mistakes, one or two for a \
brick, from different sentences where there are any, each with the number of its answer and `shows`: whether that sentence shows the \
brick `right` or `wrong`. A brick right in one place and wrong in another gets one quote of each. Only the lines that begin with \
LEARNER and a number are quoted; what stands above the call is there for you to see what the learner had been shown, and nothing of it \
is quoted or marked. What they say in another language shows nothing of this one.

What earlier talks showed stands under some bricks, after "earlier": the mark, the words it rested on and the corner not seen. A \
corner seen then counts as seen now, so a brick that showed one corner then and shows the other today is whole; one that shows the \
same corner again is still in part, however often it comes. Where all that was missing is a second sentence of their own, a new one \
that is right makes it whole. A brick that stands there as known was missed since then, or its day to be checked again has come. \
Quote only this call's words, and give an entry only for bricks that this call's words say something about.

Before you answer, go through the list once more against the call. Each brick their words use plainly gets its entry, the first-level ones \
above all, since one you pass over may be tested on somebody who has long had it. And no corner you name as missing may stand somewhere \
in the call. Then go back over what you have written, one entry at a time, since a mark without ground does more harm than one left out: \
it stays on record, and a later right answer beside it can close a point the learner was never taught. For each entry ask what in its \
quote is this brick's own form, and whether the learner built it there. A set phrase known as a whole shows the phrase and not the \
grammar inside it, unless they changed a word in it to fit what they meant; a sentence that merely does not go against a brick shows \
nothing of it; and a mistake that another brick's wording names, on your list or not, is no mark for this one. An entry with nothing of \
its own left goes.

Your answer is read by code, which finds each quote in the answer it names and stores the mark with it; a quote that is not there word \
for word is thrown away. Answer with one JSON object, {{"bricks": [...]}}, with one entry for each brick the learner's words say \
something about, and an empty list when they say nothing about any. An entry has `id` as the list gives it, `mark` (`right`, `wrong`, \
`doubtful`), `covers` (`whole`, `part`), `missing` (empty unless `part` of a `right` one), and `quotes`, each with `m` (the number after LEARNER), `text`, \
`shows` (`right`, `wrong`) and `copied` (true, false)."""


def call_brick_instruction(language: str) -> str:
    return _INSTRUCTION.format(language=" ".join(language.split()) or _NO_LANGUAGE)
