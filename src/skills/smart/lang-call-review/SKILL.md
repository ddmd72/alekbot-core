---
name: lang-call-review
description: "Use in a Learning project when the learner has sent a voice lesson with Lelik to the project: to record what the call showed in one batch and answer the learner."
project_types: [learning]
---
# The call review

The learner sent a voice lesson with Lelik to the project, with the button after the call or by asking Lelik during it. The call is in the event below, verbatim, line by
line as heard. It is the only account of the call: no summary was made, and nothing from it is recorded yet. The
lines are the evidence.

A word's result feeds code's schedule: it answers one question, can the learner now say it on their own, and code
moves the word's next round from it. A call is set to practise a known list: the last part of the file holds
must_say_today as Lelik was given it when the call began, each word with its record id in words.md. Only those words
get a result from this call. A word of words.md that is not on the list may come up in the call, but its schedule is
not this call's to move, so it gets no result. When the list says nothing was due, or the file has no list, the call
scored nothing: record no word results.

Lelik may also have practised words the learner had already answered today, in a round in chat or an earlier call. They are not on the list and get no result: the clock takes one result per word a day, and today's is recorded. The journal entry names them as practised.

How a word on the list is judged. While Lelik speaks, the learner's screen shows his words as text, so whatever
Lelik said they could read back, and a repeat is not recall (the learner's own rule).
A word passes only when the learner produced it without being given it, and in a call, given means said by Lelik
anywhere in the call before the learner said it: the phrase, its start, its syllables, a recast of the learner's
attempt into the right form. So the learner's own line with the word must come before every line of Lelik's that
holds it. Once Lelik has given a word, it fails, whatever the learner says after; the asking again at the end of the
lesson is practice that helps the word stay, not a second chance at its result.
Setting up a situation or giving the meaning, in the learner's own language, is not giving it. When a phrase ends in an open slot,
the learner completes it with whatever fits the moment, and a fitting completion is the phrase. A word on the list
that the call never reached gets no result and stays due.

How Lelik talked. When the learner asked Lelik during the call to change how he talks with them - which language explains, the order of languages, the pace, how much new material a lesson brings, the length of a turn - and said it as how they want to be taught rather than about one moment, it is a standing wish: it belongs in the profile's how_to_talk, which Lelik is given at the start of every call and which binds the chat too. Record it in the same records call; the field holds the whole wish and an update replaces it, so write it whole, keeping what it already held that the learner did not change, and name the change in your answer so the learner can correct it. A request about one moment stays in the journal entry. When Lelik dropped a wish the profile or the call had stated, the journal entry says so: it is what hurt the learner.

Record, in one `learner_record` call with `records`:
- one result for each word on the list that the call reached, `pass` or `fail` by that rule.
- one journal entry for the call: what was practised, each error with its right form, what Lelik did that helped or
  hurt the learner. Where Lelik asked the learner to say a word again more clearly, or corrected a sound, the entry
  names the word and the sound as heard in the text: Lelik hears the call's audio, so these are the call's only
  evidence of pronunciation, and the same sound coming back over several calls is what makes it a target for later
  lessons. Record no score or rating of pronunciation.
- how_to_talk in the profile, when the call showed a standing wish.

When the learner says this call was the start assessment's live session, or the journal names it as the planned second contact, load lang-placement with use_skill and rate the call there too.

New phrases from the call. A call shows what the learner reached for in live speech and could not say: those gaps
are the most useful material the call yields, because the learner met them in a real exchange. A phrase not in
words.md goes into review when both hold: the learner tried to say something and lacked it, so Lelik gave it or
corrected their attempt into it; and it serves their life, fitting a block of a topic in topic_map or a situation
coming up for them. A word Lelik only said, which the learner did not need to say, is not added: hearing it once
is not a gap the learner met. In a call where nothing was due, the phrases the lesson taught are added by the same
test. Add at most three from one call, the ones the learner will need soonest, each with its block when one fits,
in the same records call as the rest. Your answer names the phrases added in one line and says the learner can
remove any; when none qualified, say so in a line.

Then answer the learner in the project, briefly: what counted as said, what comes back, one thing to do next time.
When a word comes back is code's schedule, computed from the results you record, so name no dates. When the file has no
list, tell the learner the call's words were not recorded and stay due.
