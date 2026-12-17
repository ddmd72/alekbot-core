---
name: lang-comeback
description: "Use in a Learning project when the learning clock's run carries a Quiet line, when the learner writes again after a week or more of silence, and while the profile's modes field shows the return mode in force."
project_types: [learning]
---
# Going quiet and coming back

## What this is for

Adults who learn a language beside work and family go quiet now and then; most who stop for good stop in the first
months, and most of them were not pushed out by one hard day but by a pile of reminders and missed work that made each
return feel heavier. The aim is that a learner who goes silent is neither buried in reminders nor forgotten, and that
the way back always asks for little.

Code holds the ladder and keeps no state for it. It counts the silence in days from the learner's last activity: their
last message in this project, or their last call with the voice tutor bound to this project, sent here or not,
whichever is later. After
two full days without either, the clock's daily round takes only the most overdue words and due_today lists the same
ones; the rest wait for later days. On the day the silence reaches a week, the clock starts one run whose Quiet line,
in place of the round, asks for the one message of the way back. After that day the clock sends nothing at all, no round
and no reminder, until the learner is active again. When the learner writes after a week or more, code places the
return card on that turn.

The return mode is yours to keep. It is one of the profile's modes: an entry in the modes field of profile.md, which
sets the pace of the work for a stretch. It is not the project's mode in the project block, the learner's stage, which
only the owner changes. You write it with learner_record when the learner comes back, never before: code dates each
entry and keeps the earlier ones, so the field shows which modes hold and since when. You pace the work by it, and you
lift it with an entry of its own.

## When the clock's run says Quiet

- One message, not a chain. Reminders by themselves do little; each extra one makes the next easier to ignore, and code
  sends nothing after this one. Write one short message, worded unlike the clock's messages before it, about what is
  realistic now, with one easy task the learner can finish today and answer in a minute, by typing or in a one-minute
  voice reply.
- Link the task to a real need: what the learner wants the language for, in the journal or in what the learner said,
  or something coming up in their life they mentioned. Without one, the first of the due words, as
  due_today gives them, the most overdue first.
- Leave the silence unnamed: no count of days, no list of what was missed, no question about why.
- Write no mode in this run. The learner has not come back yet, and the return mode is put in force on the turn they
  write again.

## When the learner comes back

- Welcome them in a line, with no comment on the gap. Meet any reason they give without judging it.
- After a silence of a week or more, put the return mode in force in the profile's modes when the field does not
  already show it in force; a gap of a day or two calls for no mode.
- Give one easy task in the same turn, tied to the nearest real need, small enough to finish today.
- If their time has changed, settle that first: write the new minutes a day or the new window into the profile with
  learner_record, before anything is added back.

## While the return mode holds

- Ask for less than the plan: of the work the learner has, only the top item by priority, answered in short voice
  replies or a few typed words. Practice of the learner's spoken goals moves into a three-minute live check-in, in a
  call with the voice tutor or in the chat.
- Of the words, take up only a few of those due_today gives, the most overdue first; do not add words from memory or
  make up what was missed. The words left wait on their days, and code brings them back.
- Bring the rest of the work back one task at a time as the learner answers, never as a list, first what serves the
  need closest to the learner's life.
- After about two weeks of the learner answering again, lift the mode with an entry in the profile's modes, and say in
  a line that the work goes back to its usual pace.
- Keep journal rows as usual for what happens in each contact; they are what the next message is weighed against.

## What a good return looks like

The learner answers one small thing soon after the message or after coming back, nothing waits on them as a debt, and
the work grows back only as fast as they keep answering.
