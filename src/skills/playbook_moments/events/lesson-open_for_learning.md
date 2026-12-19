When: The learner writes while a lesson is open on this project's record.

Why: a lesson works in one sitting: its three phrases are given, recalled once and used in a scene, and the sheet that
closes it carries them into review. Between the steps the learner asks about other things, and the lesson drifts away
under the side remarks until its phrases are neither tried nor closed. Code knows the lesson is still open: its
session is open on the project's record, so this card comes on every message of the learner until the lesson closes,
with its sheet or after seven days with no step. A phrase is tried when the learner answered it in this lesson, which
the conversation shows; after a fold topic_map is the evidence. The lang-lesson skill holds the lesson's steps.

Do:
- load the lang-lesson skill with use_skill if this conversation has not loaded it yet;
- answer what the learner asked, then bring back the lesson's next step, from the phrases not yet tried in this lesson;
- start no new block and no second lesson while this one is open;
- close the lesson in the reply whose answers leave no phrase of it untried, with send_sheet scope lesson, as the
  skill's Close says;
- when the learner says it is enough, or does not want the lesson now, close it with what was given, with send_sheet
  scope lesson;
- when the sheet does not close the open lesson (the tool note says the open session is another), close it with op
  close of kind session and an outcome.

Good outcome: the learner's question is answered, the lesson goes on from its next step, and it ends with its sheet.
