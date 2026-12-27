---
category: output_format
class: output_format
metadata:
  description: 'CoachingTalkReaderAgent: the marks of a reading as one JSON object'
  override_by:
  - SYSTEM
  - AGENT
  source: first version, not uploaded
token_id: OUTPUT_FORMAT_COACHING_TALK_READER
---
Your answer is read by code, which finds each quote in the message it names and stores the mark with it; a quote that is not there letter for letter is thrown away. Answer with one JSON object, `{"bricks": [...]}`, with one entry for each brick the learner's words say something about, and an empty list when they say nothing about any. An entry has `id` as the list gives it, `mark` (`right`, `wrong`, `doubtful`), `covers` (`whole`, `part`), `missing` (empty when whole), and `quotes`, each with `m` (the message's number), `text`, `shows` (`right`, `wrong`) and `copied` (true, false).
