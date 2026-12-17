When: The learner writes while the latest lesson in this chat is not yet closed.

Why: a lesson works in one sitting: its three phrases are given, recalled once and used in a scene, and the sheet that
closes it carries them into review. Between the steps the learner asks about other things, and the lesson drifts away
under the side remarks until its phrases are neither tried nor closed. Code knows the lesson is still open: its sheet
has not been sent, so this card comes on every message of the learner until it is. A phrase is tried when the learner
answered it since the lesson last started, which the conversation shows; topic_map lists the lesson's phrases, but
its "answered today" can come from before a restart of the lesson. The lang-lesson skill holds the lesson's steps.

Do:
- load the lang-lesson skill with use_skill if this conversation has not loaded it yet;
- answer what the learner asked, then bring back the lesson's next step, from the phrases not yet tried since the
  lesson last started;
- start no new block and no second lesson while this one is open;
- close the lesson in the reply whose answers leave no phrase of it untried, with send_sheet scope lesson, as the
  skill's Close says;
- when the learner says it is enough, or does not want the lesson now, close it with what was given, with send_sheet
  scope lesson.

Good outcome: the learner's question is answered, the lesson goes on from its next step, and it ends with its sheet.
