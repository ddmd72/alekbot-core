# Decision: lesson calls wait in the owner inbox and go to their project only on the owner's press

**Date:** 2026-12-18
**Status:** Accepted (owner: the design, the Cabinet sketch, the title and the silent expiry); implemented on
`feat/learning-lesson-calls-inbox`.
**Changed by:** [every_lesson_has_its_call.md](every_lesson_has_its_call.md) (2026-12-26): a call counts for the
lesson whose sheet it opened with, and one dialled again within 25 minutes joins the item still unsent
Human docs: docs/05_building_blocks/owner_inbox/README.md, docs/05_building_blocks/voice_companion/README.md
User guide: none — the guide does not describe sending a tutor call to its project
**Context:** a tutor call bound to a Learning project reached the project in one of two ways: the learner asked Lelik
during the call, or pressed "To project" on the call page after it. The server kept one record per user for a day
(the last call's turns) and the button sent whatever that record held. Three things went wrong with it. A second call
overwrote the first, so a call not sent within the next call was lost. The button sent the user's last call, not the
call of the page that was pressed, so a page left open sent another call. And there was no place to see the calls
that had not been sent, or to send one later.

## Decision

1. **A bound tutor call is an owner inbox item** of a new type, `lesson_call` (box "Lesson calls"). The relay's end
   report is received as `{turns, opening, started, duration_s}`; the item's source is a keyed digest of the call's
   ticket, so a redelivered report is the same item. An unbound call, or one with no text, is not kept. A call over
   the call-text size cap is refused and alerted. A bound call still counts as the learner's day on the project's
   clock, sent or not.
2. **Never automatic, as an invariant.** The type is press-only (`InboxInvariants.press_only`): its schedule is on
   demand and no configuration level can put it on a clock; the run, Process now and the tick's retry never hand one
   on. A single send records no failed run, so a press that failed never turns into a later run that sends the whole
   week.
3. **One call per press, one path.** `OwnerInboxService.send_one(user, item)` is the existing run with a one-item
   selection: the same run lock (held five minutes for a single send), the same result tally and final-state hooks,
   inline. It reads the user fresh and refuses a locked account. Three places call it: Lelik's flag at the call's end
   (from the report, with no model call, shielded from the handler), the call page's button, and the Cabinet's
   `POST /api/user/inbox/<item_id>/send` (behind the facts PIN). Its answers are sent, already sent, busy, not found,
   no project, failed (and locked).
4. **The page names its call.** The call page sends its `call_id` with "To project"; the page's hangup writes, while
   the ticket is known, which kept call that `call_id` is. The button sends that call or answers `no_call`; it never
   picks "the newest" one.
5. **Idempotent send to the project the call opened with.** The project file is kept first; the call's own file
   already there means it was sent, so nothing is posted or reviewed again; only a course's call that is still
   unread because its review failed gets a new try, also from a press on its sent item (`InboxItemTypePort.sent_again`,
   `failed` when the try could not be started). The call goes to `opening.slug` when that
   project is open with a channel, else `no_project`; never to the project bound at the moment of the press. A post
   that failed takes the kept file back, so the next press posts it.
6. **A week, silently.** Every open item of the type (received, pending, failed) expires a week after the call,
   counted from the call's time, through the existing `expired` transition (its precondition widened to every open
   state). A sent call is purged a day after its send. Nothing tells the owner a call expired.
7. **A title for the list only.** The type's prepare asks the existing tutor summarizer for a short title after
   receipt; until it is written, or when it fails, the Cabinet shows "Lesson call · 09:32 · 6 min" in the UI language.
   The title never enters the project file and a send never waits for it.

## Alternatives

- **Keep the one-record handoff and fix the overwrite** with a list per user. Rejected: it rebuilds an inbox (states,
  expiry, a Cabinet list, a lock) beside the one that exists.
- **"Send all" in the Lesson calls box.** Cut: it is the one control that would send an off-topic call in bulk, and the
  owner chose one call at a time.
- **The button sends the newest unsent call.** Rejected: that is the wrong-call bug the page's `call_id` removes.
- **A new transition for the week's drop.** Rejected: `expired` already means "dropped unhandled"; widening its
  precondition keeps one meaning and one purge rule.
- **No title (time and length only).** The owner chose the summarizer's title: under a cent per call, and it says what
  the call was about.
- **A "kept until" line on each call.** The owner chose silent expiry.

## Why

The project learns only from calls the owner chose to send, so the send must be his and nothing else may stand in for
it: that is the press-only invariant, kept in code (the policy refuses any schedule; the run, the tick and Process now
refuse the type), not left to configuration. One path for the three places keeps the "sent once" guarantee in one
place, and keeping the file before posting makes the guarantee hold across a cut connection or a double press.

## Rollout

Deploy at a moment when no call kept the old way waits to be sent: the old one-day record is not moved into the inbox
(no migration, by the owner's choice). The existing composite indexes on the owner inbox serve the type's queries; no
token changes.

Open: the native call app's "To project" posts the same route without a `call_id`, so until the app changes its press
answers `409 no_call`. The app will send, for `target: project`, the `call_id` its call started with in the request
body; by the owner's decision the server has no fallback for a body that names no call (it never picks a call for the
press). Lelik's flag and the Cabinet's Send work for the app's calls meanwhile.

Open, a written deferral (found by the pre-merge review): the send keeps the project file before posting it, and an
existing file means "already sent". Three rare sequences break that: the instance stops between the keep and the post
(a deploy mid-send); a send outlives the five-minute run lock and a second press finds the file; a post that Slack
delivered but answered with a timeout takes the file back, so the next press posts again. The first two mark a call
sent with nothing in the channel; the third posts it twice. Each needs a mid-send crash or a stalled post; revisit if
a call is ever reported missing or doubled.
