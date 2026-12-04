# RFC: Native project history — one frozen head per session, the history kept as the model sent and returned it

**Status:** Accepted by the owner (2026-12-04); not built.
**Supersedes on implementation:** in `PROJECT_CHANNELS_RFC.md`, the tool activity as text and its trimming switch
(§5.2), the per-request prompt and history layout with its 2026-12-02 and 2026-12-03 deltas (§5.3), the stored request
frame the keep-alive and the fold re-send (§5.4, §5.5 deltas), kept turns (§5.5), provider rotation and the Quick
fallback in a project turn (§11); `decisions/project_prefix_frozen_per_generation.md` whole; the frame part of
`decisions/project_cache_keepalive.md`; in `decisions/project_provenance_key_per_generation.md` and
`SYSTEM_TURN_FINGERPRINT_RFC.md`, "the key is never written into a stored turn" for project sessions.
**Related:** `docs/05_building_blocks/project_channels/ENGINEERING.md` (the map), `docs/how_to/ADAPTER_WIRE_TESTING.md`
(how S2 is tested). `decisions/` = `docs/04_solution_strategy/decisions/`. Symbols are as of `main` 3904be07b; where
this text and the code differ once built, the code is the truth. The main chat is out of scope and unchanged.

Examples use Alex's project `garden-shed` (a dry shed, standing and locking by June, roofing felt 10 m² ordered) and
Kim and Jordan from the community-garden group as channel members.

## 1. Problem

A project session is meant to be one growing conversation that the provider's cache reads whole on every turn. As
built, it is stored in a second form and rebuilt from that form on every request:
- **History as text.** A past turn is replayed as one user message and one model message whose text is
  `Tool call: …` / `Tool result: …` plus the answer (`src/domain/project_tool_activity.py`). The stated reason was
  provider rotation between turns (`PROJECT_CHANNELS_RFC.md` §5.2). Every tool turn is therefore written to the cache
  twice: as tool parts inside its own loop, then as text by the next turn.
- **A prefix rebuilt per request.** Smart assembles the system prompt every run and keeps it equal only through a
  stored frame and its key (`ProjectPrefixService`, `prefix_key`, `PREFIX_VERSION`, the block stamp with
  `rules_generation` and `snapshot_revision`). A `rules.md` or Brief save changes the stamp, so the next request writes
  the whole prefix again.
- **Crutches to make the two forms agree.** Own words split from turn-local parts (`MessagePart.turn_local`,
  `own_words_end`, a breakpoint of their own on Claude, a separate user item on OpenAI); re-stamped messages
  (`message_at`, `sent_text`, `text_parts`); send order rebuilt from store order (`history_mark`, `history_order`);
  the look-alike neutraliser, timestamps and tool-history hygiene re-run over stored turns by Smart, the fold and the
  keep-alive, byte-tested against each other. Each layer was added after a measured cache miss, and each is one more
  place where the bytes can drift.
- **What the text form loses.** The model's thinking (the Claude adapter skips `thinking` blocks when it parses), so
  the next turn has none of its earlier reasoning; and preserved thinking on the Claude 5.5 family, which binds a
  thinking block to the exact conversation before it and needs an append-only history.

The money lost to the second form is small. The reason for this RFC is the class of defects: every new path into a session needed a new crutch.

## 2. Owner decisions (binding, 2026-12-04)

1. **No cold start, as a class.** The only full cache write is the start of a new session. Every turn,
   tool round, background run, keep-alive and fold rides the warm prefix with a small appended write. A full rewrite
   inside a live session is a defect.
2. **Simplicity: one rule per class of problems, no crutches.** A rule that removes a class of problems beats a fix per
   case, even where money is not the reason.
3. **The history is stored natively,** in the wire format of the model that serves the session: tool calls, tool
   results, thinking and reasoning items as the provider sent and returned them. No universal text form is sent to a
   model.
4. **A model change is a session boundary.** A change of model, tier or thinking effort runs the fold and starts a new
   session; there is no rotation inside a session.
5. **The session prefix is idempotent.** No external change touches it mid-session, the owner's fact removals
   included: facts change after the fold. `$new` folds at once.
6. **Every mid-session change is an appended message,** stored as sent: rules, Brief, a module attach or detach, a
   rename, a skill save, deliveries, reminders. One carrier: a keyed text block in the next user message.
7. **No Router in project channels** (built: PR #666). A project message goes straight to Smart.
8. **Claude and OpenAI only** for projects.
9. **A provider outage** is a retry on the same model, then a notice; the owner's words stay in the session. No
   automatic fallback model.
10. **The turn key may stay in stored history** within its generation (§3.10).

## 3. Design

### 3.1 A session is a head and segments

- **The head** (`heads/{generation}` under the project record): everything before the first message, written once when
  the session starts and sent as stored on every request of the session. It holds the codec id and version, provider,
  model, thinking effort, the wire `system` value (Claude's block list; OpenAI's `instructions` and the leading
  `developer` item), the wire tool list (`deliver_response` included), the response schema, the opening text of the
  generation's first user message (the thread note, `src/domain/project_thread_note.py`, unchanged wording) and the
  **build digest**: one digest of the codec version, the tools and the schema as code builds them. The system prompt
  carries the project block (procedure, `rules.md`, the `state.md` snapshot with the Brief, the log tail), the account
  parts (facts, directives, location, the skills catalog) and the generation key, all as of the session start.
- **A segment** (`turns/{seq}`, the existing chunking: inline to `CHUNK_BYTES`, chunks past it, one commit under
  `MAX_CUT_BYTES` = 9 MiB) is one run's append: metadata (`seq`, `kind` owner or background, `created_at`,
  `generation`, `turn_id`, `prompt_tokens`, the author) and one JSON string with `items` and `record`:
  - `items`: the wire items the run sent and received, in order: its new user message, every model output, every
    tool-result message. Each is the exact dict the adapter sent, or the canonical dict of a response block
    (`block.model_dump(mode="json", exclude_none=True)`). Stored items carry **no breakpoint markers**: the adapter adds
    `cache_control` / `prompt_cache_breakpoint` at its own positions at send, so old markers never pile up past the
    provider's limit. A JSON string, not a map, because a Firestore map does not keep key order.
  - `record`: the plain extract for every non-model reader (§3.9).
- **Pending input** (`pending/{seq}`, kind `member`, `owner` or `event`): something that arrived without a model run.
  It is kept in domain form; the next run renders it into its new user message, and its commit deletes it.
- **Request N+1 = head + every stored item + this run's new items.** It is byte-identical to request N's last call plus
  that call's output, plus the appended items. Nothing stored is ever transformed again: neutralising, timestamps and
  the key are applied once, when an item is first sent.

`closure` and the keep-alive's cut point are computed, never stored (§3.2, §3.8). Segments carry no codec, provider or
model of their own: the head holds them.

### 3.2 The run

**The new user message** of a run, in this order: the closure of the last segment; pending inputs in seq order
(members' messages as `"{name}: {text}"` blocks, events, queued owner messages); this run's own input (the owner's
words, or a background run's frame); the keyed turn note. The first run of a generation puts the head's opening text
first.

**Closure** (computed when the request is built): one tool result for every tool call in the last stored model output
that has none. `deliver_response` gets `Delivered.`; a call co-emitted with the answer, which the engine dispatched
(`DelegationEngine`, siblings of the terminal call), gets its real result from the segment's record; any other gets
`Tool note: not run, the turn ended.` It is computed from the native final output, not from parsed tool calls, so a cut
`deliver_response` is closed too.

**Every run commits on every exit:** an answer, a failure, the clock, a cancel. It stores the items it built and
received. A failed run's user message stays in the history as sent, and the next run appends its own as a **new** user
message: two consecutive user messages are accepted and read the failed request's cache write (probe P2a); merging them
into one would re-write from there (P2b). So tool writes the failed run made stay visible to the next run, and the
owner's words are never lost.

**Port surface** (the domain stays provider-blind): `LLMRequest` carries the head and the stored items as an opaque,
codec-tagged `NativeSession`, and `messages` carries only this call's new domain inputs; `LLMResponse.native_items`
returns the canonical items the call appended; `ProviderCapabilities.native_codec` names the codec (None: no native
mode). In native mode the `DelegationEngine` accumulator is the native transcript: after call k it extends by
`response_k.native_items` and the tool-result items, and call k+1 sends them as stored items. `sanitize_tool_history`
and `build_tool_turn` do not run in native mode. The live loop sends the canonical dicts too, so the live request and a
replayed one are the same JSON by construction (probe P1: dicts and SDK objects read the same cache). Every id comes
from the provider; synthetic ids never occur.

### 3.3 Codecs and breakpoints

| | Claude (Messages API) | OpenAI (Responses API) |
|---|---|---|
| Output kept | every block of `response.content`: `thinking` with its `signature`, `redacted_thinking`, `text`, `tool_use`, server-tool blocks | every `response.output` item: `reasoning` with `encrypted_content`, `message`, `function_call`, `web_search_call` |
| Inputs kept | the `messages` entries the run added, as sent | `user` items and `function_call_output` items as sent; `output` always a list of `input_text` blocks (a string cannot carry a breakpoint, and in-loop calls and the keep-alive need one on that tail) |
| Request options | thinking and effort from the head; `_MODEL_FALLBACK` off (a different model cannot continue the session) | `store=false`, `include=["reasoning.encrypted_content"]`: every reasoning item replays with no server-side lookup and no dependence on OpenAI's storage |
| Breakpoints | the head's static system block; the last block of the last two user messages (the rolling pair). One TTL, `1h`. BP_own is deleted | the last content of the last two user items; the last item of an in-loop or keep-alive request |

The previous request's last user message is the current request's second-to-last, so the rolling pair always lands on
bytes the previous request wrote. Thinking and reasoning items are replayed unchanged; nothing before them changes, so
Claude's history-editing check passes (probe P1 ran with `prefix_mismatch_behavior: "error"` on Opus 5.5 and Sonnet 5.5:
no 400).

### 3.4 One writer

The project record gets `session.lease = {run_id, until}`, taken in the transaction that reads the record at run start
when it is free or expired; `until` covers the turn clock, and a long turn renews it through its heartbeat. A segment
commit is a transaction that checks that the lease is still this run's, and releases it. No compare-and-set on a seq:
the transcript order is the commit order under the lease. Writers:
- Smart runs (owner and background) and the fold (from its read to its cut) take the lease. The keep-alive reads only.
- **An owner message while the lease is held** becomes `pending/{seq}` `owner`, and the owner gets the fixed notice
  `PROJECT_MESSAGE_QUEUED`. A commit or cut that leaves pending owner input enqueues **one** background run that
  answers all of it. In a project the long turn's chat-since note is not built: what arrives meanwhile is the next
  run's input.
- A background run that meets a held lease is retried later by its task.

### 3.5 Mid-session changes are events

The head is fixed for the session. A change during the session is an **event**: pending input, rendered as a keyed text
block (`wrap_system(text, generation_key)`) in the next run's user message and stored as sent. The fold reads it; the
next head carries its result. The event text first says what happened and when, then the change: "The owner saved new
project rules (rules.md) at <time>. From now on they replace the rules in the project block: <text verbatim>." The
owner's own text inside is not wrapped as untrusted. An event is never the owner's words for a decision's quote: the
quote check reads only the owner's words in records, where event texts are kept apart.

Durability: the applier (`ProjectTextService.apply`, the module attach and detach, the rename) writes the file and, in
the same call, the pending event, idempotent by the draft code. `ProjectDraftEventTask` starts with "ensure the event is
appended" (idempotent), then runs the answering Smart turn as today; if that turn fails, the event still reaches the
next run. `replace_state_snapshot` and `snapshot_revision` are deleted: a Brief save writes the live `state.md` and the
event.

| Change during a session | Where it goes |
|---|---|
| `rules.md` save, Brief save, rename (title, aliases) | Event with the new text |
| Module attach / detach | Event with the module's `AGENT.md` text / "module X removed: its rules no longer apply" |
| A skill saved inside the project | Event "skill X saved" (`use_skill` resolves live skills) |
| A reminder, an external-task delivery, the daily email review in a workroom | Its own run's segment, stored as sent |
| A writer with no run: `notify_document_link`, the skill-save note, `ProjectCloseReminders` | Pending event |
| A member's message (Kim, Jordan) | Pending `member` input; not owner activity, as today |
| Facts learned or removed, directives, location, the skills catalog, a token upload, a system `SKILL.md` deploy | Nothing; the next session's head |
| A config remap of the tier | Nothing; the session runs on `head.model`, the next head on the new resolution |
| Model, tier or effort set by the owner | Session boundary (§3.6) |
| A deploy that changes the codec, a tool, an intent switched on or off, or the response schema | Session boundary: the build digest differs (§3.6) |

### 3.6 Session boundaries

A session ends only at a cut, and every cut is the fold's (`project_fold`) except the model-gone cut below.
- **Idle, ceiling, `$new`, unbind:** today's triggers and schedule (`domain/project_cache_schedule.py`), unchanged.
- **Model, tier or effort.** The owner's switch records `pending_execution` and enqueues the fold; the fold runs on the
  old model, warm; the cut applies the new setting. A fold that cannot be queued leaves the switch pending and tells
  the owner; nothing switches at once. The `fresh` option and `PROJECT_MODEL_SWITCHED_NOT_FRESH` go. The owner sees
  the proposal's notice and `PROJECT_MODEL_FROM_NOW` before the first turn on the new model, as today. The projects
  specialist proposes Claude and OpenAI models only.
- **Build digest ≠ code.** A run whose head's build digest differs from what code builds now does not run in that
  session: its input becomes pending, a fold is enqueued, and the cut's queued run (§3.4) answers it. The fold runs on
  the head's own tools and schema, so the fold's answer channel (`deliver_response`, `full_response`) must stay
  readable across deploys.
- **A head model gone for good** (the provider answers "model not found", 404): the fold cannot run on it. The cut runs
  with no model call: the archive from records, `state.md` and `log.md` untouched, the next session on the setting's
  current model, the owner's words answered by the queued run, one notice to the owner. One rule for the class; a cold
  fold on the new model would add a second path for a case that happens once.
- **The cut** writes the files and the archive as today (`state.md`, registries, notes, `log.md` last, then the
  archive from records), builds the next head (Smart's project request build run without a message, in composition;
  facts, skills and tokens read fresh; a new generation key; the thread note as the opening), commits it in the cut's
  transaction with generation + 1, then deletes the folded segments. A head build that fails fails the delivery; the
  Cloud Task retries and re-applies the stored fold output with no new model call. A head is never built from a
  failed read. `create_here` / `create_unbound` build head 0; if that fails, the create fails and says so.
- Kept turns go: the fold's `keep` field, `kept_seqs` and their re-send. The thread note, Handoff and the archive
  carry the continuity.

### 3.7 Provider outage

No rotation and no fallback model inside a session: Smart's provider rotation and `_call_llm`'s cross-provider failover
are off for native requests (`TranscriptLockedError` stays for the main chat). On a failed call, the existing retry on
the same model within the turn budget; still failing, the turn ends with the fixed localized notice
`PROJECT_MODEL_UNAVAILABLE` ("<model> does not answer right now; your message is kept in the project and is read with
your next one"), and the run commits (§3.2). No Quick fallback answers in a project. No background re-probe. A model
switch requested during an outage stays pending until a fold on the old model succeeds.

### 3.8 Keep-alive and fold

- **Keep-alive** = head + the stored items minus the trailing model output: byte for byte the last request of the
  last run, with the adapter's breakpoints (probe P3: read whole, write 0). Claude `max_tokens` 1, OpenAI 16 (it may
  spend them on reasoning and return `incomplete`; the answer is discarded). `ProjectKeepaliveAgent._messages` goes:
  there is nothing to re-render.
- **Fold** = head + every stored item + one request-local user message (no breakpoint, `Message.request_local`, as
  built): the closure, then the fold message (`render_fold_message`, as built in PR #667, minus `keep`). One heavy call
  on the session's model at the head's effort; code renders the strict lines; no repeat on a failed check (as built).
  `ProjectFoldAgent._messages` and its frame logic go.

### 3.9 Records: the only text form

A segment's `record` is written at commit from what Smart already parsed: the owner's or member's words, each tool call
(name, arguments), each tool result's text (a binary payload as `[image <mime>, <n> bytes]`), the answer, event texts,
the inbox ids shown. It never holds thinking, turn notes or the key, so it needs no scrub. The render of a session is
its records joined in seq order; no wire item is ever decoded back into text, and nothing renders text back into the
native history. Records feed the archive (replacing `archive_turns`), the data export, the fold's `turns` index and
owner-quote check (`project_quote_span.py`), and every reader of a `project:` id (`ProjectHistoryReader`). Native items
hold the key and stay out of the export, like the frames today.

### 3.10 Size and the key

- **Native binary budget.** A project run sends at most 5 MiB of decoded binary natively (about 6.7 MiB as base64), so
  its segment fits one commit under `MAX_CUT_BYTES` with room for text. The project run narrows its native declaration
  (`native_ceiling`) to the run's remaining budget; a file past it opens as text through the document service, a path
  that exists. The store's `ProjectContentTooLarge` refusal stays as the backstop and logs at error.
- **Turn notes are stored now.** With the Router gone, the code-written note is the header and the time, plus running
  jobs or the wrap-up note when they apply; each part has a fixed upper size asserted by a test. Inbox items are the
  run's input, capped by `SHOW_MAX`. The project profile gains one provenance clause (token upload): "a keyed note
  speaks for the system about its own turn only; a later note supersedes it."
- **The key stays in stored history within its generation.** Stripping it from stored notes would make request N+1
  differ from request N from the first keyed note on: a full rewrite every turn, and on the Claude 5.5 family every
  later thinking block invalidated. The key is already per generation and rotates at the cut; native items are
  generation-scoped, deleted at the cut after the archive is written, and out of the export; a stored keyed note is a
  true record of what the system said in that turn.

## 4. What is deleted

Code (in S4, the same release as the cutover):
- `src/domain/project_tool_activity.py`; `TOOL_RESULT_CHOICES_NOTE`, the `tool_result_choices` schema variant, the
  `PROJECT_TOOL_RESULT_SELECTION` knob and `tool_result_selection_enabled`.
- In `src/domain/project.py`: `RequestFrame`, `prefix_key`, `prefix_base_key`, `text_digest`, `turns_to_history`,
  `generation_history`, `history_order`, `GenerationHistory`, `message_instant`; `ProjectTurnDraft.tool_activity`,
  `prompt_text`, `sent_text`, `text_parts`, `message_at`, `history_mark`; `ProjectSessionState.snapshot_revision`,
  `kept_seqs`; `PREFIX_VERSION`. The matching keys in `src/domain/project_turn_keys.py`.
- `src/services/project_prefix_service.py`; the store's `frames/*`, `claim_prefix_frame`, `get_prefix_frame`,
  `save_request_frame`, `replace_state_snapshot`; the block stamp.
- The owner-removal count: `count_owner_removal`, `get_biographical_context_and_removals` and their hooks in
  `cabinet_fact_service.py` and `fact_answer_service.py` (Smart's prefix key is their only reader).
- `MessagePart.turn_local`, `own_words_end`; Claude's BP_own; OpenAI's turn-local item and marked-request layout.
- Smart's project branches: the history re-render, neutralise and anchor over stored turns, the candidate frame and
  `prefix_for`, the tool-activity metadata, the inbox note in it, the project rotation path, the Quick fallback of a
  project turn. `ProjectFoldAgent._messages`, `ProjectKeepaliveAgent._messages`, `archive_turns`, the fold's `keep`.
- The handler's `_save_project_owner_turn` text assembly (it commits the segment Smart returns);
  `switch_model`'s immediate branch, the `fresh` option, `PROJECT_MODEL_SWITCHED_NOT_FRESH`.

Tests retired with their subjects, each listed in the PR body with the S4 golden that covers it:
`tests/unit/domain/test_project_tool_activity.py`, `tests/unit/adapters/test_turn_local_parts_wire.py`,
`tests/integration/offline/adapters/test_project_turn_cache_contract.py`,
`tests/unit/agents/core/test_smart_project_prefix.py`, `test_smart_project_cache_prefix.py`, `project_prefix_world.py`,
`tests/unit/composition/test_project_history_reader.py` (its project part), and the frame, history, selection and
snapshot-revision cases of the keep-alive, fold, project, flags and text-service tests.
`tests/unit/test_project_run_kinds.py` stays: every run kind is reclassified as "appends a segment" or "pending input".

Docs (in S4): `PROJECT_CHANNELS_RFC.md` (the parts named above get a delta pointing here), `ENGINEERING.md` §1–§3, §10
and its invariants, the human page, `decisions/project_prefix_frozen_per_generation.md` (superseded),
`decisions/project_cache_keepalive.md`, the turn-local bullets of `src/adapters/CLAUDE.md`, and a new
`decisions/project_native_history.md`.

## 5. Slices

S1, the fold as one heavy call with code-rendered lines, shipped as PR #667. Each slice below ships alone and is
guarded by its own byte-identity golden.

**The golden.** At the SDK boundary, for consecutive requests A then B of one session:
the first `len(A.items) + len(A.output)` items of B, serialised, equal A's items followed by A's canonical output,
serialised; `system` and `tools` are byte-equal; on both wires.

| Slice | Content | Golden and guards |
|---|---|---|
| **S2. Codecs** | Claude and OpenAI canonical `native_items`; the `NativeSession` request path; the engine's native accumulator; adapter-placed breakpoints; `_MODEL_FALLBACK` off and `store=false` + encrypted reasoning for native requests. No caller uses it yet | Wire tests (ADAPTER_WIRE_TESTING): in-loop request k+1 = request k + canonical output k + tool results; a request rebuilt from stored canonical dicts is byte-equal to the live one; no stored item carries a breakpoint marker; an OpenAI `function_call_output` is always list-form. `test_smart_main_chat_golden.py` unchanged |
| **S3. Store** | `heads/`, segments with `items` and `record`, `pending/`, the lease, on the existing chunking; the render, archive and export from records | Store kit over the fake: head and segments read back byte-equal (a 2 MiB segment across chunks); `load()` returns exactly the concatenation of the stored item strings; a commit without the lease is refused; a run at the native budget fits one commit; the render holds no key, thinking or turn note |
| **S4. Cutover** | Native Smart, keep-alive and fold; closure; commit on every exit; pending inputs, events and the queued owner message; heads at create and cut; the build-digest cut; model switch through the fold; outage notice; §4 deleted. Deploy: the owner is told the cutover window (minutes) and does not write in projects during it; (1) on the old release, fold every open project (a script enqueues `project_fold` `new` per project and waits for the cuts); (2) deploy; (3) the first request of each project on the new release opens a new session from the folded state (no one-time task, no old-format reader). A project set to a provider other than Claude or OpenAI moves to Claude at the same tier at that first request, and the owner is told once | The golden for: owner → owner; owner → reminder run → owner; a turn with tool rounds and a `deliver_response` closure; a member message between; an event between; a failed run, then the next owner turn as a new user message; a message queued under the lease. Each across two processes, across midnight and DST, and across account drift (a new fact, a removed fact, a new skill, a token upload): `system` and `tools` stay byte-equal. The keep-alive body equals the last run's last request; the fold body starts with it plus its output; a rules save appends one keyed block and changes nothing before it; a build-digest change cuts before the run |

## 6. Open items

- **O2. The 1-hour TTL across a replay** is not probed: the probes' gaps were under 5 minutes. One paid probe in S2
  with a gap over 5 minutes.
- **O3. An OpenAI reasoning item directly before a `function_call` in one output, replayed** is not probed:
  `gpt-6.1-sol` at `medium` emitted reasoning only in final outputs. One paid probe in S2 that forces it.
