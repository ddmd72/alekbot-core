# A course's channel is a room of its own: one short start prompt, chosen by the project's type

Human docs: docs/05_building_blocks/project_channels/README.md
User guide: none — the guide says nothing of how the coach is instructed

**Date:** 2026-12-25
**Status:** Built; the owner approved the shortening of the start prompt. In force from the deploy that follows the upload
of its two prompt documents
**Scope:** `TypeDescriptor.own_room` and `ProjectRunHooks.own_room`, `src/agents/core/smart_response_agent.py`,
`src/infrastructure/hand_over_tool.py`, `render_course_catalog` (`src/domain/skill.py`), `src/skills/smart/hand-over-*`,
the profile `smart_course` and the token `OUTPUT_FORMAT_JSON_COURSE`

## Context

A course (a Learning project) ran on the prompt of a project the bot leads: the main chat's rules, the standing rules of a
led project, every specialist's whole description, and beside them the course's own rules. By the
size of the texts themselves, the larger part of the start prompt was about other work than teaching. That costs money on
every cache write, and it costs attention: general rules contradicted the course's in several places (praise, reminders, how many questions
to ask at once), and the model had to settle that on every turn.

## Decision

A project type may declare that its runs are a room of their own (`own_room`). Smart then sends another start prompt:

- **The profile `smart_course`**: the project pilot's without the general process, the samples of humour, the delegation and
  video rules, the standing rules of a led project and the rule that points at the personal facts. Manner, language,
  privacy and long turns keep their slots, so a user's overrides land as before.
- **One answer form.** `OUTPUT_FORMAT_JSON_COURSE` lists all eight keys, the type's `sitting_state` among them, so the
  separate block of a type's keys (`render_answer_fields`) is not sent. The schema and the parsing are unchanged.
- **The hand-over tool.** `delegate_to_specialist` keeps its name and parameters, and names each specialist once: eleven
  ready to call, the rest under four texts loaded with `use_skill` before the first hand-over of their kind. It is a
  fraction of the long description's size.
- **The course's own skills** in the catalogue. The user's skills for other matters are not listed and still load by name.
- **No personal facts.** Standing directives and the location stay; what is known of the learner's life is searched for when
  a plan needs it.
- **No `awaiting_answers`** (tool, part, read) and no `draft_skill`: the course's record says what is open.
  `propose_project_text` stays.

**The type alone decides.** Neither who starts the run nor whether the project pilot is on changes the tools or what Smart
chooses of the system text: they are one prefix per generation (`project_prefix_frozen_per_generation.md`). So the
workspace tool names `playbook/` in such a room even with the pilot off; a read of it is then answered as for any path
that is not there.

**An incomplete prompt fails the turn.** A missing profile raises at its blueprint. A missing token does not: the assembly
skips it with a warning and caches what is left for a day. Without the answer form a course would run and lose its
lesson's state unseen, so Smart checks the assembled prompt for the output format and each of the type's keys, as the
fold and the plan checker check theirs, drops the cached template and fails the turn before any model call.

With the course's half (the unit's plan and the typical mistakes read as pages) the start prompt is, by the
length of its texts, less than half of the old one.

## Alternatives

- **Take tokens out of the pilot's profile in code, or send the form as a static block.** No upload would be needed, but
  the prompt store would no longer be the one source of a prompt.
- **Choose by the pilot or by the kind of run.** Two prefixes in one generation: each switch writes the whole prefix again.
- **Shorten the tool for every project.** Handing work over is what the main chat is for, and there a text to load first is one
  more round for the user to wait.
- **Compose the hand-over texts from the manifest.** They also hold how to word a brief in this room, which the manifest
  does not know. A test holds the two together: each specialist's description word for word, and exactly its fields.
- **Raise `PREFIX_VERSION`.** It would rebuild the prefix of every project; the digest of the tokens and the tools rebuilds
  a course's by itself.

## Consequences

- The profile and the token are uploaded before the deploy. Without them every turn of a course fails.
- The wording of `sitting_state` stands in code (the schema) and in the token (what Claude reads). A test compares the
  snapshot with the code; a change needs the token uploaded too.
- The texts speak of a course and its learner. Another type that wants a room of its own gets its own wording first.
- A type that moves to a provider with typed tool schemas is tried first: fields named only in a hand-over text are not
  declared there and may be dropped.
- A running generation takes the new prompt at its next request, while step texts already loaded stay in its talk until the
  fold.
- Entries of the awaiting-answers list from before are still swept by the fold.
