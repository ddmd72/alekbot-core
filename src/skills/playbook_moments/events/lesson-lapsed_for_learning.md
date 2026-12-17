When: The learner writes after the lesson in this chat lapsed: a pause of about two hours, or the conversation started afresh, while the lesson was not yet closed.

Why: a lesson needs its rhythm. Its phrases stay only when they are given, recalled and used within one sitting; after
a pause long enough for the conversation to be condensed into the project's files, the earlier turns are no longer
in front of you and the learner's fresh recall of the phrases is gone. Going on from the step where the lesson stopped
would build on recall that is not there. Code counts the lesson as lapsed on this message: it is not closed, and the
pause or a fresh start came since the learner's previous message. The phrases are already in words.md, so the lesson starts
again with them rather than with new ones; on the lesson's own day code refuses further new phrases of the block
anyway. topic_map shows them and where each stands; the lang-lesson skill holds the steps.

Do:
- load the lang-lesson skill with use_skill if this conversation has not loaded it yet;
- answer what the learner asked, then start the same lesson again from its opening recall, with the same phrases
  topic_map shows, adding no new phrase;
- go through the steps again and close as usual, with send_sheet scope lesson;
- when the learner does not want the lesson now, close it with send_sheet scope lesson, which sends what was given.

Good outcome: the lesson starts again in rhythm with its own phrases and ends with its sheet, or it is closed with
what was given.
