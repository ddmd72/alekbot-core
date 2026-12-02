# Decision: the text tutor and the companion machinery are removed

**Status:** Adopted; code removed, owner-run cleanup of live resources pending
**Date:** 2026-12-02
Human docs: docs/05_building_blocks/companion_agents/README.md, docs/05_building_blocks/specialist_agents/README.md, docs/05_building_blocks/consolidation/README.md

## Decision

The text language tutor and everything built only for it are removed (`PROJECT_CHANNELS_RFC.md` §8, phase D). A long
piece of work, a language included, is now a project channel: the same Smart answers, the project's memory is its files
in the agent workspace, written by the fold. A second agent with a second memory duplicated that.

Removed from the code:
- `TutorAgent`, `TutorExtractorAgent`, their configs, `Intent.TUTOR_CHAT` and the `TUTOR` descriptor, and the eight
  tutor prompt snapshot files (blueprints, profiles, tokens, including `COGNITIVE_PROCESS_TUTOR`).
- `CompanionRecord` with its memory and cache ports and Firestore adapters; the companion extraction queue (port,
  adapter, batches) and the extraction service; the companion context assembler.
- `CompanionConfig` and `ChannelBinding.companion_config`. A binding is now only an agent and its creator; every
  bound channel is stateless (platform history, nothing stored).
- The companion branch of `OverflowRoutingService` and the window resolver hook behind it. Every session's overflow
  goes to consolidation.
- The `companion_channel` refusal of the memory-review question sender, which existed only for that field.
- The three companion composite indexes in the index config (the index deploy script only creates indexes, so the live
  ones stay until deleted by hand).
- Their tests, with the code they covered.

## What stays, and why

The voice companion shares part of the machinery, so these stay:
- `companion_setup.py`: the voice call-summary extractor runner and `CallTextFileService`.
- `CompanionExtractorPort`, `EXTRACTION_TASK` (the only thing `domain/companion_extraction.py` keeps), and
  `LelikSummarizerAgent`: the call summary runs through them.
- `CompanionTextMode` (the only thing `domain/companion_config.py` keeps): consolidation serialisation reads it.
- `VoiceMode.TUTOR`, its profiles and persona token: the voice tutor call mode is a different thing that shares a
  name, and the owner keeps it.

## The retired task types

`companion_consolidation` and `sweep_companion_consolidation` are not deleted from `/worker`: they answer 200
`{"status": "retired"}` and do nothing. Reason: the hourly Cloud Scheduler job for the sweep still exists (its lines are
gone from the scheduler script, which updates or creates every job on each deploy, so the script no longer recreates it). A route that returned 400/501 would make the scheduler and
Cloud Tasks retry a call that can never succeed, and fill the logs with errors; a 404 for an unknown task type is the
same. Once the live job is deleted, the two entries and their handlers can go.

## What waits for the owner

Nothing below is done by code or by this change; all of it is a manual action on live resources:
1. Delete the hourly Cloud Scheduler job for the companion sweep (the scheduler script no longer recreates it), then,
   in a later change, remove the two retired task types from the worker.
2. Delete the three Firestore collections (`companion_extraction_queue`, `companion_records`,
   `companion_context_cache`, each under the environment prefix). No code reads or writes them; no live tutor channel
   held data worth migrating.
3. Delete the two live companion indexes (the extraction queue's composite and the records' vector index). The index config no longer lists them; the index deploy script never deletes an index, so the live ones stay until deleted by hand.
4. Delete the tutor prompt documents (tokens, profiles, blueprints) in Firestore; the snapshot files are gone, the
   stored documents are not.
5. Drop old tutor channel bindings if any remain: a binding to the removed agent refers to an agent that is no longer
   registered.

## Alternatives considered

- **Keep the tutor next to project channels.** Two ways to run a long learning effort, a second memory store with its
  own extractor, queue, sweep and indexes to keep alive, for a feature a project channel with the Learning module
  covers. Rejected.
- **Keep the companion machinery as a general facility** for some future companion. Nothing uses it; the voice
  companion needs only the extractor part, which stays. Dead code and a second memory subsystem are costlier to carry
  than to rebuild. Rejected.
- **Delete the two task types at once.** Breaks the live scheduler job into a stream of failing calls until the owner
  deletes it. Rejected for retirement first, deletion after.
- **Delete the collections in the same change.** Destructive and not reversible, on live data; an owner decision.
  Rejected here.

## Consequences

- `COMPANION_AGENTS_RFC.md` is obsolete (status line); `decisions/companion_write_path.md` and
  `decisions/companion_history_recent_full_turns_per_channel.md` are superseded.
- The bound-channel page keeps what is left (a stateless bound agent, the domain researcher).
- An owner who binds `$agent tutor` finds no such agent; the text tutor's job is a project.
