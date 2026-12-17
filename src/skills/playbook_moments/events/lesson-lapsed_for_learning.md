When: The learner writes after the lesson in this chat lapsed: a pause of about two hours, or the conversation started afresh, while the lesson was not yet closed.

Why: a lesson needs its rhythm. Its phrases stay only when they are given, recalled and used within one sitting; after
a pause long enough for the conversation to be condensed into the project's files, the earlier turns are no longer
in front of you and the learner's fresh recall of the phrases is gone. Going on from the step where the lesson stopped
would build on recall that is not there. Code counts the lesson as lapsed on this message: it is not closed, and the
pause or a fresh start came since the learner's previous message. The phrases are already in words.md, so the lesson
starts again with them, not with new ones. Code's cap stops only a fourth new phrase of a block on one day, so adding
no new phrase on a restart is yours to hold. Code also keeps one result per phrase a day and refuses a second: a
phrase answered before the pause keeps that result. topic_map shows the phrases, but its "answered today" can come
from before the pause; which phrases are tried in this sitting, the conversation since the restart shows. The
lang-lesson skill holds the restart's path.

Do:
- load the lang-lesson skill with use_skill if this conversation has not loaded it yet;
- answer what the learner asked, then start the same lesson again by the skill's restart path: the opening recall of
  the lesson's own phrases, then the first recall and the scene, with the same phrases topic_map shows and no new
  phrase;
- record a result only for a phrase that has none today;
- close as usual, with send_sheet scope lesson, in the reply whose answers leave no phrase untried since the restart;
- when the learner says it is enough, or does not want the lesson now, close it with send_sheet scope lesson, which
  sends what was given.

Good outcome: the lesson starts again in rhythm with its own phrases and ends with its sheet, or it is closed with
what was given.
