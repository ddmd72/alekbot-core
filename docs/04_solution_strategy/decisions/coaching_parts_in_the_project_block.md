# Decision: a programme's plan and its type's reference texts stand in the project block, and the block says what it holds

**Status:** Built, dark (no coaching type is registered)
**Date:** 2026-12-23
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/coaching/ENGINEERING.md ("In the cached prompt"), docs/05_building_blocks/project_channels/ENGINEERING.md (§ 3, § 17)
User guide: none — no project uses a coaching type yet; the guide says nothing of how the coach is instructed
**Scope:** `src/domain/coaching_hooks.py` (hook 7, `RunStart.summary_for`), `src/services/project_prompt_service.py`,
`src/domain/project_prompt.py`, `src/domain/project.py` (`RequestFrame.block_holds`),
`src/agents/core/smart_response_agent.py`, `src/domain/coaching/prompt_block.py`, `src/services/coaching/prompt_parts.py`,
`src/domain/coaching/extension/views.py` (`PromptView`), `src/domain/coaching_types/learning/typical_mistakes.py`.

## Context

The coach builds a sitting from the next line of the plan. What the unit adds up to, and what the lines still ahead will
need, stood only on a page. So did the pack's records of the mistakes a first language brings. A model does not open a
page for something it does not know it lacks. Both texts are long and change rarely: under the message they would be paid
for in full on every turn, in the cached prompt a small part of that. But the cached block is frozen for a generation
(`project_prefix_frozen_per_generation.md`), so it can fall behind the records.

## Decision

- **Three layers, one way in.** The host has one hook through which a project's type adds keys to the block, and knows
  nothing of what they say. The kernel uses it for the unit's plan in force, whole, for any type; the type gives its own
  field names and the words for where its ids are explained. `Views.prompt` is the seam for a stable reference text of
  any type; Learning's typical mistakes are its first use.
- **The block says what it holds.** Each part comes with an opaque name of its state (the plan version's record id; the
  pack, first language and level). The names are stored in the prefix frame with the bytes they describe. On a later turn
  the summary is compared with the frame that is sent, never with the process's own block: a second process may have
  built a newer one and still sends the stored bytes.
- **The summary says what is newer**, as its own last lines, once Smart knows which frame it sends.
- **A failed read builds nothing.** It raises, as a failed read of the rules does. A block without its plan, frozen for a
  whole generation, would be worse than one turn that fails.
- **No `PREFIX_VERSION` raise.** A project whose type gives nothing has the same bytes (a test pins them), and the names
  are not in the prefix key. A frame stored before reads as holding nothing, which is true of it.
- **Learning's list is chosen by the records' own fields**, not by a list of ids: sound by the course item, accent and
  records that only sum up others by the words of `correct from`. A record that sums up others stays when most of the
  items it names have no mistake of their own, since nothing else would say it.

## Alternatives

- **The plan's version in the block's stamp.** Rejected: each new version would write the whole prefix again.
- **Read the block's text back to see what it holds.** Rejected: it ties code to wording.
- **Compare record dates with the generation's start.** Rejected: a block is built at the first run after the fold, and a
  plan written between the two would be told as new though the block shows it.
- **A part of its own beside the summary.** Rejected: a second place for what the summary is for.
- **A list of excluded ids.** Rejected: the next pack version would make it wrong in silence.

## Consequences

- A generation's first request writes a larger prefix, and the plan and the list are then read from the cache.
- Between a change and the fold a turn carries a few more lines, on top of the summary's bound.
- A pack whose records stop using the words the exclusions read changes the list; a test over the shipped pack counts it.
- A type's section must not depend on the day: its facts carry the programme's first day.
