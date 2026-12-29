# RFC: The coaching platform — a kernel, and Learning as its first type

**Status:** Accepted (owner, 2026-12-21); built up to the switch (P1–P18): Learning is registered. The phases after it
(P19 on, §13.2–13.3) are not built, except where their rows say so. Draft d4.3. d2 applied the rulings of
`synthesis_critics_rfc_d1.md` (1–26 and O1) on the three critiques of d1; d3 applied `rulings_rfc_d3.md`: the owner's
D7, the independent verification of the cleanup (`verify_rfc_d2_cleanup.md`) and the pack session's nine points
(`pack_es/open.md` §1); d4 applies that verification's d3 re-check (N1–N6 and the P2 detail) with the coordinator's
ruling on N4, splits P5b in two and adds the build-time check of §6.7; d4.1 applies the coordinator's ruling on d4's
open point: the words line's format stays on the type's side (§6.2 row 11); d4.2 answered the owner's question of how
a step's text and state reach the model between turns, and d4.3 applies the three critiques of it: the step named on
every write, exit writes, the progress section and the anchor line (§5.3.7). d4 is the last paper round: from here an
import-level miss is caught by the build (§6.7), not by another review. §15 maps every ruling and finding to its
section.
**Owner's map:** `docs/05_building_blocks/coaching/ENGINEERING.md`.
**Replaces:** the four technical designs written before the platform decision: the learner entity (d4), the engine
(d2), the lesson plug (d2) and the build plan (d1) (alek-ops design files; private). This RFC is the one public source.
**Follows, and does not change except where §12.1 says:** the concept in two layers, the coaching kernel (d3) and the
Learning type (d3) (alek-ops design files). Ids from the concept (I1, PP-1, R4, F6, …) are kept so nothing is lost;
they appear in this document and in docstrings only, never in stored data (§5.2.9).
**Owner's map, once built:** `docs/05_building_blocks/coaching/README.md` (human page) and `ENGINEERING.md` beside it;
Learning's own map is `docs/05_building_blocks/coaching_learning/ENGINEERING.md`, so a Learning change never has to
touch this RFC (its `covers:` names the kernel only).
**Every example is invented:** the client is an unnamed learner; every id, word, date
and phrase is invented. Code paths are alekbot-core at `0483c37`.

---

## 0. In plain words

1. **What we build.** A coaching platform inside the bot. A *kernel* does what every coaching programme does, whatever
   it teaches: it takes the client in, agrees goals, makes a plan, has the plan checked, runs sittings, checks
   progress, reviews, handles pauses and returns, and finishes. It keeps the records and works out every day what is
   due. A *type* is one kind of coaching. The first type is **Learning**, a language tutor; a fitness coach can come
   later without touching the kernel.
2. **The boundary.** A type plugs in only through eight declared extension points. The kernel never names a type. A
   change inside Learning (new texts, a new check, FSRS for words) never changes kernel code. Tests enforce it: an
   import wall, a scan for the type's names inside the kernel, a frozen list of stored names and fields, and the
   kernel's own tests run on a toy type, so a Learning change can never break them.
3. **The Learning PoC ends first.** Existing Learning projects are archived before P5a; its old code in shared files is deleted; there is
   no second mode. What the PoC defined (the three-phrase lesson and its sheet, the word ladder, the silence ladder, the
   comeback, the call with the voice partner, the moment cards and texts) is carried into the new Learning type.
   **A new Learning project starts clean**: no data is migrated from PoC Learning projects; a new project starts empty.
4. **There is a gap, decided.** Learning is unavailable between P5a and P18; no interim path is built.
5. **The safety hold for injuries stays out** until a fitness project needs it. Its place is kept, so adding it
   later changes nothing already stored.
6. **Order of work.** First the shared files are cleaned, so new code never lands where the old mess was. Then the
   kernel and Learning are built in their own folders, dark. Then one small switch turns the new Learning on.
   **24 pull requests**: 20 before the first programme (10 of them the cleanup), 2 before day 14 of a programme, 2 later.
7. **What the client sees after the switch.** The client creates a Learning project; the tutor takes the client in, holds the meetings of the intake,
   agrees goals and a plan, has it checked, and teaches on the plan's lines. Every lesson leaves a record of what it
   taught. During a step that takes several messages (the intake, a check, a review) the tutor sees on every message
   which step it is in, what is done and what is left, and the name of the step's instructions to reread when they
   are no longer in front of it: nothing rests on its memory. One daily message comes on each of the client's days, with practice and, on agreed days, a lesson offer. A pause
   works from day one; the client's own reminders still fire, the course's go quiet. The limit on course messages holds
   across all the client's coaching projects. Anything the client answers, by practice or a plain message, counts as being there.
8. **What stays open** is short (§14): build details. The plan checker runs on the model the project is set to, at the
   same level of thinking (the owner's decision of 2026-12-22).

```
   A TYPE (Learning now; fitness later): its words, checks, sittings, texts, content, its own tools and services
            │ eight extension points, nothing else (registry keyed by package id, validated at startup)
            ▼
 ┌──────────────────────── COACHING KERNEL ────────────────────────┐
 │ STEPS   start → intake → goals → plan → plan check → unit plan  │
 │         → sittings → unit end · checks → review → … → finish    │
 │         any time: client message · pause → return               │
 │ STORE   records (never erased) · client/ pages · one write tool │
 │ ENGINE  the day · dues · agenda · waits · the reminders gate    │
 │ SWITCHES one list, with defaults                                │
 └───────────────────────────────┬─────────────────────────────────┘
                                 │ CoachingHooks: seven host-called hooks, each injected alone
                                 ▼
          THE HOST: project channels, clock, reminders, skills, fold, tools, voice
```

---

## 1. Problem

The Learning type was built as a proof of concept on project channels (`PROJECT_CHANNELS_RFC.md`; the map
`docs/05_building_blocks/project_channels/ENGINEERING.md` § 16, `:1409`). The PoC defined the parts a tutor
needs, but its code is woven into general files: 30 files outside `src/composition/` and outside Learning's own 39
modules import Learning code (measured at `0483c37`, §6.1). The general `Project` record carries Learning fields
(`src/domain/project.py:371`, `:380`); the general project store port carries Learning methods
(`src/ports/project_store_port.py:321-362`); `WorkspaceService` holds the lesson session, the course seed and the
lesson sheet and sits at the constructor cap of 12 because of six Learning parameters
(`src/services/workspace_service.py:270-283`; `tests/unit/architecture/test_arch_constructor_arity_cap.py`); Smart
renders the Learning state block and wires the Learning record tool (`src/agents/core/smart_response_agent.py:46-56`,
`:668-687`, `:857-863`, `:937-948`).

The design that followed (the concept at d9 and its four technical designs) was mostly clean inside, but built a
second generation of the same machinery under Learning names, with a dual mode that kept the old project running beside
the new. The owner then decided to build a coaching platform at once, with Learning as its first type (§2). This RFC
is the technical design of that platform: the kernel, the Learning type on it, the cleanup of the old code, the tests
that hold the boundary, and the build plan.

---

## 2. Decisions (binding)

The owner's (2026-12-21):
- **D1. Build the coaching platform now, Learning first.** A fitness coach should not need a redesign.
- **D2. The old Learning code in general files is cleaned.** The kernel is general, clean and hexagonal; everything
  language-specific is added on top through declared extension points, never pulled into the kernel.
- **D3. No dual mode.** The Learning PoC is not kept running. The store mark, `poc.md`, the old lesson-session code
  and the two copies of each box text are not built; the old code is deleted. Its learnings (moment cards, texts,
  approaches) are inputs to the new type.
- **D4. One public RFC** (this one).
- **D5. The safety hold (the restriction) stays deferred** until a fitness project starts. Its slots are kept
  (§5.5.10). *Confirmed by the owner.*
- **D6. A new Learning project starts clean; nothing is imported from the PoC.** No data is migrated from PoC Learning projects; a new project starts empty; an import script is
  out of scope. *Confirmed by the owner.*
- **D7. The gap.** *Decided (owner, 2026-12-21).* Learning is unavailable between P5a and P18; no interim path is built.

Carried from the concept (rulings already made, not reopened): the extension points (eight: `texts` folds into
`steps` and `boxes`, §5.5); break kinds as data; the kernel suite on a toy type only; stored names readable and frozen
by namespace; one status source with the Passport as its mirror; the four removed due kinds stay removed; the start
slip; the line run decided by code; the claim-and-task fan-out for the day, with its forward-only claim; due kinds as
plain functions; one write tool beside the reply; read-only pages generated from records; `history` of a page.

Where the concept is silent, this RFC decides; each such decision is listed in §12.2. Where the RFC differs from the
concept, §12.1 lists it with the reason.

---

## 3. History: the state before the build (verified in code at `0483c37`)

**A record, not a map.** What the plan was made against, with the paths and lines of that commit; the third column was
carried out in P1–P18. What stands now: the engineering maps named at the top.

| Live piece | Where | What happens to it |
|---|---|---|
| `ProjectType.LEARNING` | `src/domain/project_template.py:123-130` | stays: the host's per-type tables keep naming types (kernel concept §11) |
| Learning package | `src/skills/projects/types/learning/` (`template.yaml`, `SKILL.md`, `FOLD.md`, `skeleton/`, `packs/es/`) | stays as the type's data and texts; `template.yaml` gains `coaching: true` (P5a) and loses `journal.md`, `profile.md`, `targets.md`, `stage_corrects` (P5b2) |
| The `learning` **module** (Leitner `review.md`, `mistakes.md`, attachable to any type) | `src/skills/projects/modules/learning/`, tool `LEARNING_TOOL` (`src/domain/project_catalogue_texts.py:20`, `src/infrastructure/project_catalogue_tools.py:128-155`) | **stays, untouched**: a general module, not the Learning type (ruling 1) |
| The word clock and the leech | `src/domain/word_schedule.py`, `src/domain/word_leech.py` | move into Learning; the clock becomes the one implementation of Learning's `ItemClock` protocol. The words line's format and its row rules (its fields, its code fields, a new line's values, the clock check) go first, in P5b2, to `src/domain/coaching_types/learning/ledger_rules.py`, which the template loader resolves from `template.yaml` (§6.2 row 11) |
| The record tool `learner_record` | `src/infrastructure/project_catalogue_tools.py`, `src/domain/learner_record_write.py`, the learner cases of `WorkspaceService.catalogue_record` (`src/services/workspace_service.py:1085`, the dispatcher of every record tool) | moves into Learning's own tool and service; the lesson ops are new |
| The lesson session | `Project.learning_session` (`src/domain/project.py:380`), `src/domain/learning_session.py`, `WorkspaceService._open_lesson` `:1411`, `_close_lesson_session` `:1436`, `_session_op` `:1466` | **deleted** (D3); replaced by the kernel's sitting record |
| The clock | `LearningClockService` (`src/services/learning_clock_service.py:89-125`), `Project.clock` (`src/domain/project.py:371`), `ProjectStorePort.claim_clock_round`/`record_call_day`/`record_clock_sent` (`src/ports/project_store_port.py:321-362`), job `alek-bot-dev-learning-clock` (`scripts/infrastructure/cloudbuild_scheduler_jobs.sh:299-326`), task `learning_clock` (`src/composition/worker_setup.py:203-208`) | **deleted**; replaced by the kernel's day tick and day task on a new job (§5.4.1) |
| The pause gate of the clock | `passport_status(...) == "paused"` (`src/services/learning_clock_service.py:121`) | deleted; the kernel status is the truth, the Passport its mirror |
| The state block | `render_learning_state` in the pilot branch (`src/agents/core/smart_response_agent.py:668-687`) | deleted; replaced by the kernel summary, outside the pilot |
| Code signals | `src/domain/learning_signal.py` (`CodeSignal`, `signal_value`, `SIGNAL_CARDS`, the closed `SignalKind`, `LEARNING_CLOCK_*_ORIGIN`), `learning_signal_finders.py`, `chain_ranking_service.py:46` | the general part moves to `src/domain/code_signal.py` with an open card registry; Learning's kinds and the leech go to Learning; the stuck target and the clock origins are deleted |
| The silence ladder | `src/domain/learning_silence.py` | becomes the kernel's ladder (`ladder.py`), counted over inbound contact (§5.4.5) |
| The return event | `run_events.py:43` (`QUIET_DAYS`), `:51` (the gap table) | reused; its gap comes from hook 1's answer (`run_start`) |
| The voice tutor | `tutor_*`, `voice_learnt_phrases`, `voice_lesson_note`, `lesson_call` modules; host voice files import them | Learning's; the main service's call setup builds the call config through hook 6 (`feed`); the relay (`relay_main.py:206`, `:241`) answers call-local tools from that config, generically |
| The playbook root | `WorkspaceService` serves `playbook/` read-only (`src/services/workspace_service.py:346-350`, `:440`) | becomes the first read root; `client/` is the second |
| Reminders | `ExecuteReminderTask` sends with no pause check (`src/services/execute_reminder_task.py:136-152`); `AgentNote` carries `project_slug` (`src/domain/agent_note.py:52`) and `created_at` (`:28`) | the reminders gate (hook 4) runs before `notify` |
| Project creation | `ProjectCommandService._create_project` (`src/services/project_command_service.py:693-745`) | hook 5 writes the programme root after the files and before the record (`:730-737`) |
| Passport status writes | `ProjectCommandService._set_passport_status` (`:435-467`, private) with `with_passport_status` (`src/domain/project_fold.py:1302`) | extracted as a public writer (P3) and reused as the status mirror |
| Daily fan-out pattern | `StartDailyEmailReviewTask` (`src/services/start_daily_email_review_task.py:34-95`) | the day tick follows it |
| Constructor cap | 12 (`tests/unit/architecture/test_arch_constructor_arity_cap.py`); `WorkspaceService` and `ProjectCommandService` at 12; `UserAgentFactory` (18) and `VoiceSessionService` (20) on the ratchet | the seam replaces parameters, never adds; hooks ride existing bundles (§5.7) |
| Arch tests | `tests/support/arch_ratchet.py`; REQ-ARCH layer rules `tests/unit/test_req_arch_01_hexagonal_isolation.py:151-233`, REQ-ARCH-22 `:961-998` (a services subpackage may import itself); no import-cycle test exists | the wall adds what they do not cover (§7.1), and an import-cycle test |

---

## 4. The model: two layers

**The kernel** is everything in the concept's kernel: steps and their contracts, the state model (four layers,
provenance, standing and epochs, evidence, sittings, plans, waits and break kinds), the engine, the invariants
I1–I12, the switches with defaults and the host seam. It is written in neutral words (client, coach, programme, unit,
sitting, box, evidence, pause, break kind) and knows no type.

**A type** is a package that registers one descriptor with eight points: `vocabulary`, `steps`, `dues`, `boxes`,
`views`, `policies`, `pack`, `services`. Points 1–7 are pure (data and pure functions); point 8 is the type's own I/O.
A type brings no engine, no store and no step order.

**Learning** is the kernel plus six parts (Levels, Words and items, Can-dos, Lessons, Calls, Hidden mechanics), its
language pack, its texts and its own services (§5.6).

**The host** is the bot: project channels, the workspace, Smart, the clock and worker queue, reminders, skills, the
fold, the voice companion. The host knows the kernel only through `src/domain/coaching_hooks.py`: seven hooks, each
injected alone into the one host service that calls it (§5.7). It never imports a type.

### 4.1 Where every piece lives

| Piece | Module path | Layer |
|---|---|---|
| The host-facing contract: the hook callables' signatures and their answer shapes (`RunStart`, `ReadRoot`, `GateAnswer`, `Feed`), `COACHING_DAY_RUN_ORIGIN` | `src/domain/coaching_hooks.py` (a family, waived in its docstring) | domain (the only kernel file a host file may import) |
| Kernel public API for types (`__all__`) | `src/domain/coaching/api.py` | domain |
| Stored names, records, envelope, ids | `src/domain/coaching/names.py`, `records.py`, `envelope.py`, `ids.py` | domain |
| The extension points and the descriptor | `src/domain/coaching/extension/{vocabulary,steps,dues,boxes,views,policies,pack,services}.py`, `descriptor.py` | domain |
| The registry and its validation | `src/domain/coaching/registry.py`, `validation.py` | domain |
| Merge, references, quotes, projection, anchors | `src/domain/coaching/{merge,resolve,quote,projection,anchors}.py` | domain |
| Status, break kinds, ladder, sitting rule, day plan, sitting day, client day | `src/domain/coaching/{status,breaks,ladder,sittings,day_plan,sitting_day,client_day}.py` | domain |
| Facts, due kinds, agenda, return entry, gate decision | `src/domain/coaching/{facts,due_kinds,coaching_agenda,return_entry,gate}.py` | domain |
| Switches (defaults, a type's overrides) | `src/domain/coaching/switches.py` (a frozen `Switches` dataclass) | domain |
| Pages and the summary (kernel sections, the strands of §5.3.4) | `src/domain/coaching/pages/*.py`, `summary.py`, `strands.py`, `standing.py`, `open_points.py` | domain |
| What a programme puts into the project block (hook 7) | `src/services/coaching/prompt_parts.py` | services |
| The store port | `src/ports/coaching_store_port.py` (`CoachingStorePort`) | ports |
| The Firestore store | `src/adapters/firestore_coaching_store.py` (`FirestoreCoachingStore`) | adapters |
| Writes (the five ops), sittings, root, inbound contact, engine reader, day tick and task, gate, return, plan check task, after-write dispatch, the hook implementations | `src/services/coaching/{write_service,sitting_service,root_service,contact_service,engine_reader,day_tick_task,day_task,reminder_gate,return_service,plan_check_task,after_write,kernel_hooks}.py` | services |
| The write tool's declaration and handler; the `client/` root reader | `src/infrastructure/coaching/{coaching_tool,client_root}.py` | infrastructure |
| The plan checker (tool-less, built per call) | `src/agents/coaching_plan_checker_agent.py` | agents |
| Registration and wiring | `src/composition/coaching_setup.py` (`COACHING_TYPES`, `build_coaching_kernel`, `wire_learning`; **as built (P8):** Learning's parts as separate adapters, one per host service; gathering them in one place waits for a second type, §6.2 ratchet note) | composition |
| The kernel's common text | `src/skills/projects/coaching/SKILL.md` | texts |
| **Learning, pure** | `src/domain/coaching_types/learning/` | domain |
| **Learning, I/O** | `src/services/coaching_types/learning/` | services |
| **Learning, tools** | `src/infrastructure/coaching_types/learning/` (`learner_tool.py`, `tutor_tools.py`, `tools.py` the builder) | infrastructure |
| **Learning, data and texts** | `src/skills/projects/types/learning/` (`template.yaml`, `coaching/{vocabulary,steps}.yaml`, `packs/es/`, `SKILL.md`, `FOLD.md`, `skeleton/`, `resources/`) and the box skills `src/skills/smart/lang-*` | texts |
| The toy type | `tests/fixtures/coaching_types/toy/` | tests |

**Where type packages live and how they register.** A type's code lives in three mirrored folders,
`src/domain/coaching_types/<package>/`, `src/services/coaching_types/<package>/` and
`src/infrastructure/coaching_types/<package>/`, and its data and texts in `src/skills/projects/types/<package>/`. A type
needing an adapter of its own would put it in `src/adapters/coaching_types/<package>/` (Learning needs none: its
ledgers are workspace files). The package exports three factories: `descriptor(data) -> TypeDescriptor` from its domain
package, `services(deps) -> TypeServices` from its services package, and `tools(services, project) -> ToolSpecs` from
its infrastructure package (AR F13: services may not build infrastructure objects). Only
`src/composition/coaching_setup.py` imports them: it lists `COACHING_TYPES = (TypeEntry("learning", descriptor,
services, tools),)`, builds the `CoachingRegistry` keyed by **package id** (the `type:` of `template.yaml`), hands each
descriptor factory its package's text from the host's `TypePackage` (loaded and failed at startup by
`load_project_packages`, `src/adapters/filesystem_project_template_loader.py`), validates (§5.5.10) and refuses to start
on any problem. **As built (P16a, P16d):** `TypeEntry` holds the package id, the descriptor factory and the
services factory, `services(ServicesDeps) -> TypeServices` (the project store, the workspace store, the registry guard;
none for a type with no I/O half); no tools factory joined it (P16f): a type's own tools are declared for its projects
whether or not it is registered, and get the sittings and the bound programme at the wiring (`learning_lessons`). The services are built once, after the
service container, and that one mapping is what the programme reader (so the pages too), the kernel and the engine
hold. The registry maps a package id to `ProjectType` only at the
host edge, so the toy type is no enum member.

**The import rules hold.** Domain modules import only stdlib, pydantic and domain (a type's domain imports from the
kernel only `src/domain/coaching/api.py`). The port imports domain only. The adapter imports domain, ports and config,
no other adapter (REQ-ARCH-23). Kernel services import domain and ports and reach other services only by constructor
injection (REQ-ARCH-22); REQ-ARCH-22 lets files of one services subpackage import each other, so the wall adds a
direction inside `services/coaching/` and forbids one type importing another (both under the one subpackage
`coaching_types`, §7.1). Infrastructure imports no service (REQ-ARCH-14): composition builds the tool specs and the
`client/` root and hands the host already-built callables, as it feeds `project_catalogue_tools.py` today.

**One public class per file.** The family modules (`coaching_hooks.py`, `records.py`, `facts.py`, `coaching_agenda.py`,
`registry.py`, `extension/dues.py`, `extension/boxes.py`) each hold frozen shapes of one concept and say so in their
docstring (the waiver the convention allows, as `word_schedule.py` does).

**The general `learning` module is not the Learning type** (ruling 1). The module `src/skills/projects/modules/learning/`
and its tool `LEARNING_TOOL` stay as they are; the wall bans imports of the Learning *type package* and the type-certain
names (§7.2), never the word "learning" (`fact_domains.LEARNING`, `src/domain/fact_domains.py:57`, is a memory domain
and stays too).

---

## 5. Design

### 5.1 Words

The kernel's glossary is the concept's §1 and is not repeated; the words that are stored are frozen in §5.2.9. In
short: **client** (the person coached), **coach** (the role the assistant plays), **programme** (the one engagement of a
project), **step** (a node of the kernel graph; ids `start`, `intake`, `goals`, `plan`, `plan_check`, `unit_plan`,
`sitting`, `unit_end`, `check`, `plateau`, `review`, `client_message`, `pause`, `return_entry`, `return_end`,
`finish`; `restriction` reserved), **unit**, **unit plan**, **line**, **sitting** and its **sitting record**, **box**,
**evidence**, **standing**, **epoch**, **pause span** with its **break kind**, **end span**, **wait**, **agenda**, **due
kind**, **ranked card**, **switch**, **pack**, **client day**. A type's stored kinds carry its package id and a colon
(`learning:sample`). `client` is never a stored key outside the root (CK §1): their words are `answer_text`, the coach's
are `asked_text`. Learning keeps its own words inside its package: learner, tutor, lesson, "block" (the topic blocks of
`topics.md`) and "hold" (the corrected-phrase hold).

### 5.2 The kernel store

#### 5.2.1 The rule: text is content, never structure

Code types and checks everything that other records, code or a later step link to, count or compare: ids, dates, a
unit and its attempt, a plan version, a line, a pack item, a status, a standing, the evidence a judgement rests on.
Free text is only content in named fields (a why, their words, a note, a plan's prose). No count, gate or code decision
reads wording.

#### 5.2.2 Firestore layout

Everything of one programme lives in subcollections of the project record (`{prefix}projects/{user_id}:{slug}`,
`project_record_id`, `src/domain/project.py:71-73`), the pattern of the awaiting-answers list
(`src/adapters/firestore_project_awaiting_answers.py:1-14`). The names are distinctive, so no TTL policy set on a
collection-group name can cover them (`src/adapters/CLAUDE.md`'s `draft_files` trap). One collection is per client,
not per programme: `coaching_client_days` (§5.4.7).

| Collection | Holds | Written by | Read by |
|---|---|---|---|
| `coaching_programme/root` | the programme root: `package`, `form_version`, `created_at`, `start_on` (create-once) | the root service at creation (hook 5) | every kernel read |
| `coaching_values/{val-N}` | value records (§5.2.3), immutable | the write service | rebuild, history pages |
| `coaching_evidence/{ev-N}` | evidence, add-only | the write service | pages, gate pages |
| `coaching_notes/{note-N}` | notes, add-only | the write service | `client/notes.md` |
| `coaching_plans/{plan-N}` | plan versions, immutable | the write service | plan pages, the checker |
| `coaching_sittings/{yyyy-mm-dd}:{box}:{seq}` | sitting records (open → closed, fields only added), keyed by client day, box and a sequence number per box per day (ruling 12) | the sitting service | counts, pages, the engine |
| `coaching_current/{attribute}` and `…/{attribute}/keys/{key}` | the projection (§5.2.6): what is in force, plus the attribute's **anchors** | the write service, in each write's transaction | the summary, pages, facts |
| `coaching_current/_latest_evidence`, `_pointer`, `_claims` | the newest evidence per kind; the next line pointer, stamped with its plan, version and attempt (§5.3.2); `last_claimed_on` (three documents, so `observe`, `advance` and the claim never contend, AR F27) | the write, sitting and day services | the fixed reader |
| `coaching_current/_ids/{kind}` | the id counter of one kind (the awaiting-answers `meta/ids` pattern) | the write of that kind | — |
| `coaching_current/_mirror` | the mode the stage mirror last wrote, with the generation and day (ruling 22) | the stage mirror | `settle`'s replay |
| `coaching_code_findings/{find-N}` | plan findings (`plan_finding`) | the plan check task | the coach, I7 |
| `coaching_code_pack_copies/{pc-N}` and `…/{pc-N}/parts/{part}` | pack copies (`pack_copy`), one document per part (`part`, `records`: maps as the type gave them) | the write service at the copy points, the copy and its parts in one commit | references, the checker |
| `coaching_code_epochs/{epoch-N}` | epochs (`epoch`), opened by an intake | the write service | M3 |
| `coaching_code_day_claims/{yyyy-mm-dd}` | the day claim (`day_claim`): `state` `claimed` · `started` · `sent` · `released`, `attempt`, `invited` (the message reached the client and offered the sitting) | the day tick and task | the tick, the task |
| `coaching_code_return_marks/{entry}` | `return_mark`, create-only by its entry key | the return service | the return kinds |
| `coaching_code_contacts_in/{yyyy-mm-dd}:{origin}` | `contact_in`: one per client day and origin their own contact came from, create-only (ruling 8) | the contact service | silence, presence |
| `{prefix}coaching_client_days/{user_id}:{yyyy-mm-dd}` | the client's unprompted course messages of one day across all their programmes: `sent` (slugs) | the day task, in its send transaction | the day task's limit (ruling 14) |

One collection per code kind, each queried by `on` or by key alone, so none needs a composite index (BP X23).

#### 5.2.3 Record shapes and stored names

**The envelope**, on every record in `coaching_values`, `coaching_evidence`, `coaching_notes`, `coaching_plans` and
every code kind, written by code:

| Field | Type | Meaning |
|---|---|---|
| `id` | string | code id: `val-231`, `ev-140`, `note-31`, `plan-7`, `find-2`, `pc-1`, `epoch-2`; list entries by a short prefix per attribute declared in the vocabulary (`goal-3`, `wish-5`, `trig-1`, `brk-1`, `date-4`, situations `situ-`, `req-` for `requests`, `mat-` for `material`, `like-` for `interests`); a sitting by its key; the plan's own `u1`, `u1:l3`. Lowercase with a hyphen, so no id can parse as a pack item (`[A-Z]{1,3}\d{2,3}[a-z]?`, `src/domain/course_map.py:49`) |
| `kind` | string | the record kind (§5.2.9 namespace `record_kind`) |
| `form_version` | int | the shape's version |
| `on` | date | the client day (§5.4.1; the call's day for a call review) |
| `at` | instant | when code wrote it; orders records of one day |
| `by` | string | a step id, a type step id, or `engine`; for a coach write, the call's required `step` field (§5.3.7) |
| `actor` | string | `coach_turn` · `code` · `role_agent:<role>` (the write entry takes it explicitly) |
| `turn` | map, optional | `id`, `generation`, `seq`, `attempt` |
| `why` | string | the reason; **required** on every coach write (I10, ruling 24) |
| `flags` | list of strings | only flags a page or a due kind reads: `uncited_conclusion` (gate pages), `yes_kept_partial` (a sitting's outcome), `fallback_open` (the sittings page); telemetry goes to the run line |

**Value** (`kind: value`): `attribute`, `key` (optional: a part, an entry id, or a keyed attribute's key), `fields`
(the attribute's typed fields; a text attribute has one field `text`), `standing` (optional), `status` (entries:
`open` · `ended`, triggers `open` · `taken`), `epoch`, `supersedes` (the record id it replaces), `cites` (resolved
references with the names given).
**Evidence** (`kind: evidence`): `evidence_kind` (a registered kind, e.g. `learning:sample`), `fields` (typed: text,
enumerations, numbers), `source` (`kind`: `turn` · `turn_quote` · `file_quote` · `code` · `role_agent` or a type's
registered source; `modality`: `typed` · `spoken`; `turn_ids`; `file`; `span`), `asked_text` and `answer_text` (copied
by code, each ≤ 2,000 characters), `about` (resolved references), `note` (≤ 240).
**Note** (`kind: note`): `topic` (one free word, slugged), `text` (≤ 1,500), `about`.
**Plan** (`kind: plan`): `plan_kind` (`programme_plan` · `unit_plan`), `for` (a frame value or a unit id), `version`
(per kind and `for`), `derived_from`, `cites` (findings accepted), `outline` (units, or lines with the type's line
fields), `text`. A plan is never "in force" by itself: coming into force is a value record of the attribute
`programme_plan` or `unit_plan`, where I7 is applied (§5.3.6).
**Sitting** (`kind: sitting`): `box`, `seq`, `line` (`plan`, `version`, `unit`, `attempt`, `line`, or `trial`),
`origin` (`chat` · `call` · `intake` · `fallback` · a type's registered origin), `performed_on`, `recorded_on`,
`opened_at`, `status` (`open` · `closed`), `closed_at`, `closed_by` (a type closer id, `day_end` or `pause`),
`closed_turn` (the turn whose write closed it, empty for the day's end), `outcome` (`done` · `partial` · `unknown`;
`done`: the line was gone through with the client, never that the client has learnt it), `record` (the type's "what was
done" fields), `amendments` (later additions, each dated and with its `turn`), `plan` (what the coach meant to do in it, §5.3.2; none for a
sitting nobody planned), `messages` (how many messages of the client's it holds, counted by code as they come; none for one
reported afterwards or held in a call) and `last_message` (the turn counted last), `message_parts`
(of each message counted after the opening one, the part of the plan it came to, §5.3.2), `kept_text` (a text for the client that code is to
give, §5.4.9; as built).
**Code kinds:** `plan_finding` (`plan`, `version`, `milestone`, `part`, `criterion`, `text`), `pack_copy` (`pack`,
`pack_version`, `serves`: `start` or a frame value, `parts`), `epoch` (`opened_by`), `day_claim` (`day`, `state`,
`attempt`, `task`), `return_mark` (`entry`, `days_away`, `band`), `contact_in` (`day`, `origin`, `turn_id`).

**Pause spans** are entries of the list attribute `pauses` with typed fields `start`, `resumes_on` (optional: the first
active day, for a dated span; HR M15), `ended_on` (code: the first active day after a write ends it), `break_kind` (a
registered kind; unregistered is refused), `practice` (`none` · `a_little`, within what the kind allows), `contact`
(`unsaid` · `may_write` · `do_not_write`). Both ends are the first active day, so one rule reads both. A span without
`break_kind`, `practice` and `contact` is refused with the form; an overlapping span is refused naming the other. **The
end span** is an entry of `pauses` with `span_kind: end`; its `resumes_on` opens the programme again, as it ends a
pause (P16h).

#### 5.2.4 The port

`CoachingStorePort` (ABC, one port for one boundary; `src/ports/coaching_store_port.py`). Every method takes the
project's `(user_id, slug)`, except the client-day methods, which take the user.

| Method | What |
|---|---|
| `read_root()` / `create_root(root)` | the root; create-only (a second create returns the stored one) |
| `commit(apply)` | one transaction: `apply(reads) -> writes` reads the projection documents it names and appends log records; the only write path of the five ops; anchors are updated in the same transaction |
| `read_projection(attributes, keys=None)` | the current documents with their anchors; a `keyed: open` attribute's key documents only when asked; unknown keys kept |
| `values_by_key(attribute, limit)` | the values in force of a `keyed: open` attribute, by key, to a limit: a page's read (§5.3.3), never a run's (P16d) |
| `values_of(attribute, keys)` | the values in force of these keys of a `keyed: open` attribute, in one round: a chat's read of the open sitting's line (§5.3.4) |
| `values_due(attribute, limit)` | the values in force of a `keyed: open` attribute that fall due (`due_field` in the vocabulary, but for those its `due_unless` flag rests), the earliest first, to a limit: a chat's read (§5.3.4), so what is overdue shows however long ago it was set |
| `history(attribute, key=None, since=None)` | the log of one attribute, newest first (pages, `rebuild_projection`) |
| `evidence_since(day, kinds=None, page_by=None)`, `notes_since(day)`, `plans(kind, for_)` | page reads |
| `open_sittings()` / `sittings_since(day)` / `sitting_conditional(key, expected, change)` | sittings: equality on `status`, range on `performed_on`, a transition only from the stored state |
| `append_code_record(kind, record, key=None)` | code kinds; with `key`, create-only by key |
| `records_on(kind, since)` | code kinds by day |
| `claim_day(day)` / `mark_day(day, expected, state)` | the forward-only day claim and its state transitions (§5.4.1) |
| `count_client_day(user, day, slug, limit)` | in one transaction, adds `slug` to the client day's `sent` if fewer than `limit` are there; answers whether it did |

No method updates or deletes a log record. The store kit (`tests/support/coaching_store_kit.py`) runs the same tests on
an in-memory fake and on the adapter against the test database (`make test-cloud`), the pattern of
`tests/support/firestore_parity.py`.

#### 5.2.5 Indexes and what a run reads

- **Anchors are a small projection** (ruling 21, AR F12, HR M11): each projection document carries, per concluding
  step (`by`), the id, `on` and `at` of the latest record that step wrote for that attribute and key, and per declared
  anchor value (`anchor_values` in the vocabulary, e.g. `check_progress: no_gain`) the latest record with that value.
  They are written in the write's transaction, and a record that `supersedes` another takes its place, so a
  superseded record is never an anchor and same-day order is `at`. No run re-reads the growing log.
- **A projection document carries `due`**, the day its value falls due (null for none), written in the same transaction:
  `values_due` is a range and an order on that one field, which needs no composite index.
- **One composite index:** `coaching_values` on (`attribute` asc, `on` desc, `at` desc), for `history` and
  `rebuild_projection` only, never on a run's path.
- **Field overrides** exempt the large text fields from single-field indexing: `answer_text`, `asked_text`, `note`,
  `text`, `outline`, `fields.text` (`scripts/deploy_firestore_indexes.py:47` supports them).
- **What a run reads is bounded:** the projection documents (keyed-open key documents only when a due kind declares it
  needs them), the three small documents, the sittings within a declared look-back (`facts.sittings_lookback`: the
  longest clock the descriptors declare, 12 weeks, plus one review period; counts a due needs beyond it live in the
  unit's own values), and the spans. A store-kit test counts the reads of one `facts()` call on the three-year fixture
  and fails above a fixed number (HR M13).
- Every other query is a single-field equality or range inside one programme's subcollection. Each PR lists its
  queries; a composite one ships its index in `config/firestore.indexes.json`, deployed with `make deploy-indexes` and
  READY before the deploy whose code reads it (CLAUDE.md trap).

#### 5.2.6 Size over years: the sharded projection

One current-state document per programme would hit Firestore's 1 MiB cap: Learning's item labels alone are about 170
pack items × 4 skills, each with a standing and a reason, and grow with every level the pack adds; and every write would
rewrite the whole document. The projection is therefore **one document per attribute**, and an attribute the
vocabulary declares `keyed: open` (open-ended keys, such as `learning:item_label` keyed `G06:writing`) keeps **one
document per key** under `coaching_current/{attribute}/keys/{key}`.
- A write's transaction reads and writes only the documents of the attributes it touches (and the counter of the kind
  it creates), so concurrent writes on different attributes never contend.
- A list attribute's document holds its open entries and its 50 most recent closed ones (a module constant,
  `CLOSED_KEPT`); every entry stays in the log for ever and its history page shows it.
- A size test renders a three-year fixture (≈ 12,000 values, 9,000 evidence entries, 2,000 sittings) and asserts every
  projection document stays under 64 KB.
- **Growth estimate:** an evidence entry with its turn pair is ≤ ~4.5 KB; for an assumed client with four lessons and two calls a week, 5–10
  entries each, ≈ 1,500–3,000 entries (≤ 15 MB) a year, plus a few thousand small values. Storage is trivial for
  years; read cost is bounded by §5.2.5.

#### 5.2.7 Never erased

- Log records are immutable: no update, no delete (I3). A change is a new record that `supersedes` the old one; a
  same-day correction supersedes with `why: correction`, a plan's later version of the day without it (§5.3.1).
- Evidence is corrected the same way, by the fold alone (§5.7): the new record keeps the day, instant, step, turn, words
  and source of the old one and carries its own actor and reason. Several may supersede one (a split), one may only
  withdraw it, and one more undoes a correction. A superseded or withdrawn record stays in the log and the export, and
  every other read leaves it out (`projection.in_force`). A plan line stays counted by the names its first record gave.
- Sitting records change only by code transitions (`open → closed`) and additions to `amendments`.
- No TTL and no `purge_after` on any coaching collection: the existing TTL registry test
  (`tests/unit/test_ttl_registry.py`, which scans every writer of `expires_at`/`purge_after`) covers the adapter.
- **Erase stays designed, not built** (ruling 18): it is the owner's alone, team side (PP-37), by a script built on his
  first word: one record's content replaced with "erased on <date> at the owner's request", its envelope and references
  kept; or the whole programme's subcollections deleted. The port offers no delete; the script would use its own admin
  client.

#### 5.2.8 Rollback-safe reads

- The projection is a cache: `rebuild_projection(programme)` rebuilds it, anchors included, from the log (a script,
  and the store-kit test "projection equals the fold of the log").
- The adapter keeps keys it does not know on every read-modify-write.
- A read skips an attribute or kind its code does not know, and the summary says so in one line, "n records this
  version cannot show".
- A store-kit test commits through code of version *n* over documents written by version *n+1*.
- **Nothing is added to an existing record** (ruling 22): every coaching collection is new; `Project`,
  `ProjectModeEntry` and `AgentNote` gain no field (`Project` and `ProjectModeEntry` refuse unknown keys,
  `src/domain/project.py:337`, `src/domain/project_mode.py:24`). The stage mirror's marker is `coaching_current/_mirror`.
  So every revision back to `0483c37` can still load every project record, and a rollback across P3 or P4 is safe.
- The one-way doors (the PoC's deletion and the switch, §8) are named; no rollback crosses them.

#### 5.2.9 Stored names and fields: namespaces and the golden file

Every stored name is a readable token, never a design id. `src/domain/coaching/names.py` lists the kernel's; a type's
are declared in its vocabulary and steps and carry its prefix. The golden file `tests/unit/coaching/stored_names.golden`
lists every stored name **keyed by namespace**: `step`, `attribute`, `attribute_part`, `record_kind`, `span_kind`,
`evidence_kind`, `source`, `origin`, `break_kind`, `due_kind`, `card`, `milestone`, `value:<field>` for each
enumeration's values, and **`field:<attribute | evidence_kind | line | record_kind>`** for every typed field's name,
generated from the vocabularies (ruling 17, HR M6). **As built (P16a):** a type's names are read from its whole
descriptor, for every type the repository ships, registered or not, so the file also has `box`, `closer`, `type_fact`,
`pack_part`, a box's record fields (`field:<box>`) and a type's own values of a kernel field
(`value:frame.value:<package>`). A token may appear in two namespaces only with one meaning (the
step `plan_check` and the attribute `plan_check`; Learning's box and origin `learning:sent_call`). The test admits additions and fails on a change or a removal. It is
**frozen at the switch** (P18), when the first record is stored: `stored_names.frozen` beside it keeps the lines of that
day and is never edited; before the switch a change of a stored name was a design correction, not a migration (AR F31). The client-day boundary (§5.4.1) is written in the file's notes, since `on` is
stored for ever.

The kernel's attributes (stored keys): `patterns`, `engagement`; `rhythm`, `availability` (parts `sittings`, `window`,
`daily_message`, `limit`), `time_outside`, `events`, `span`, `ground_rules`, `how_coached`, `goals`, `direction`,
`situations`, `requests`, `material`, `interests`, `self_view`; `phase`, `bound_for`, `frame`, `setting`,
`programme_plan`, `unit`, `unit_plan`, `unit_result`, `last_replan`, `replan_trigger`, `plan_check`,
`finding`, `agreed_dates`, `pauses`, `last_return`, `check_progress`, `let_go` (a list, its one field `thing`: an open point
the coach gave up, §5.3.4; only of a type that declares open points, for any other the word does not exist),
`project_closed` (`closed_on`, `outcome`, `opened_on`: the project's close and its opening again, written at the opening by code, §5.7 row 5). Computed, never
stored: the open points, `status`, `sittings_run`, `review_due`, `silence`, `sitting_day`, `break_effect`, the agenda.
`requests`, `material` and `interests` are lists like `how_coached` (as built): each thing the client asked for, brought or
likes is an entry with its own id, so a second one erases none, the one that is met is ended alone, and a unit's plan or a
sitting's part can name the request it answers.

### 5.3 The write tool, the pages, the turn summary

#### 5.3.1 The one write tool: `coaching`

One tool, five ops, always `records: [ … ]` and a required `step` (the step every item of the call is written by,
§5.3.7), sent beside the reply.

| Op | Arguments | Code adds |
|---|---|---|
| `set` | `attribute`, `key` or part, typed fields or `value`, `standing`, `why`, `cites`; `null` clears a field; a due day that has come is settled by a judgement that calls the thing known, and not carried on; any other leaves it due | envelope; field merge onto the current value; M3; the epoch; anchors; I7 for `programme_plan`/`unit_plan`; `status: ended` on a list entry ends it (not a pause, which ends by its `resumes_on`); a `last_replan` marks the open re-plan triggers it names in `triggers` `taken`; a span's end calls the return service |
| `add` | `attribute` (a list), its fields, `why` | the entry id |
| `observe` | `kind` (an evidence kind), its typed fields, `about`, `note`, `why`, optional `quote` | the turn pair or the quoted span, the source and modality; in a run that reads a file, the quoted span of it and the file's id |
| `note` | `topic`, `text`, optional `about` | the id |
| `plan` | `kind`, `for`, `derived_from`, `outline`, `text`, `cites`, `in_force`, `why` | the version; the plan check pending at a milestone; I7 at `in_force` |

- **Order.** Each item is its own transaction and is answered on its own. The handler takes the run's
  `WorkspaceSession` lock (`src/infrastructure/workspace_tools.py:1-13`), so items apply in written order and so do the
  calls of several tools in one response (`src/agents/core/smart_response_agent.py:919-920`): a span ended earlier
  makes the programme active for Learning's start slip after it. A test pins it.
- **`as`** labels on every op; later items reference them (`$g1`).
- **References by name**, resolved by code, the name and the resolved record both kept: `attribute:key`, a type's
  keyed form (`G06:writing`), `u2`, `u2:l3` (stamped with plan version and unit attempt; while no programme plan is in
  force, against the newest saved one for the frame, PP-34), a record id, a batch label, `sitting:today` (the client
  day's latest sitting of the box named).
- **No writes in a day run**: an item whose run origin is `COACHING_DAY_RUN_ORIGIN` is refused with a `Tool note:`.
- **Answers by class:**
  - *refused* (one repair round where the provider has it): unknown op, attribute or kind; an unresolved subject; an
    unparsable typed field; a quote that matches nowhere or twice; an observation without a quote in a run that reads
    a file; a source the kind does not take, or not for that value of its field (`sources_by`, §5.5.2); a code kind; a span without its typed fields or
    overlapping; a write in a day run; **a coach write without `why`** (I10, ruling 24); **a second value of a
    code-read attribute by the same step on the same client day** unless it supersedes the first with
    `why: correction` (I2; a `plan` is held to no such word, below; the first `outcome` of a list entry, the next thing known of it, is no second value, nor is
    what a pause's entry left open and the client says later that day, nor the first `phase` or `bound_for` a step writes
    after the step `plan_check` answered a check's findings that day: the checked plan's mend). A refusal gives every reason that needs no read;
  - *kept, flagged*: a concluder's write citing no evidence of a gate page's window (`uncited_conclusion`);
  - *kept, not applied*: a standing from a non-concluder → provisional; `not_shown` where this epoch has found a value;
  - *no-op*: an identical item in the same turn, any attempt; a quote of a file already in the record with the same
    file, kind, fields and words, in any run (P16d).
  A cap passed, an unresolved secondary reference and an outline that does not parse are answered as done, never
  stored as flags; an unresolved reference is counted on the run line. One by the label of an item the same call
  refused, or by a label no item has, is said in the item's own answer too, so that it can be set again.
- **A refusal names what the write takes**: the fields of the attribute or the kind, less code's own, when a field is not
  declared or none is given; for an unknown attribute its stored name when only the package before it is missing, else
  the closest names; a quote, when the kind is kept with the client's exact words.
- **What the tool's one form for all writes invites is taken**: `value` is the field of that name where an attribute has
  several, and a quote for a kind that comes from the whole turn and never from a quote is left out, the answer saying so.
- **A plan's answer names what of it was not kept** (P16h): the plan is saved with the rest, and the answer says how to
  put it back. It names each outline line as sent, its field and the reason: a line that is no object, a declared field
  of the wrong kind, an entry of a list of ids that is no id (an object, or words beside an id; the other entries stay).
  It names an outline that is no list, a `derived_from` whose label no item of the call has or whose id no saved plan
  has (kept as written), and an `in_force` that is no flag. It also names a field the type has written no longer
  (`plan_fields.kept`): left out when it is sent, readable in older plans, carried along with a line that is taken over,
  removed by null; the tool does not offer it. A type may refuse a value for what only its data knows
  (`TypeDescriptor.value_rule`): judged on the merged fields, in the write's transaction, by the values the rule names;
  what a programme plan is `for` is judged as `frame`.
- **A line of a plan is changed alone** (`decisions/coaching_plan_line_alone.md`). An entry of `outline` with `line`, a
  number, stands for that line of the version named in `derived_from`, with the fields sent beside it in place of its
  own and null taking one out; an entry without `line` is a new line. The entries' order is the new plan's, and a line
  not listed is not in it. The `text` of the version in `derived_from` stays when none is sent, and its `cites` beside
  those sent, whether an entry points or not; the cite of an entry ended since does not. A first plan points at nothing:
  with no version named and none saved, `line` is dropped. A unit of a programme plan under another number than it had,
  with no `lineage` named, is said in the answer with the lineage to send. Code stores a whole new version, so every
  reader is as before. Refused, saying what to send: such an entry without `derived_from`, a line the base has not, a
  base of another kind or `for`, a base that a newer version was made from (the newest is named). An outline of such
  entries alone brings a finished version into force.
- **A `plan` is never refused for a second version that day** (I2 as amended): code sets `supersedes` on the value it brings
  into force when the step's earlier one of that client day is for the same `for`. I2 holds for every other value.
- **Words over their maximum are kept to it, and the answer says so** (P16h): how much of how much, for a note, the
  coach's note on evidence, the client's words, and a text of a plan's line, which is cut at a whole word (a list written in
  one text after a whole part) and mended by changing that line alone; the rest of the others goes in a second note, or a quote of the part that matters.
- **An outline's line, declared**: `what`, `lineage`, `kind`, `size` and `success`, which every type's texts read a unit
  by, and the type's line fields, a text one with the length it takes, one of a few words with them. A line keeps any
  other field as given.
- **A turn re-run** (Smart re-runs a whole turn on another provider, `src/agents/core/smart_response_agent.py:451-519`):
  the no-op key holds across attempts; in a later attempt `plan` of the same kind and `for`, and `observe` of the same
  kind and `about`, answer with the first attempt's id whatever their wording or quoted span (HR M14); `add` and `note`
  key on turn, attribute or topic and normalised value; a plan that changes lines of a version keys on that version too, since it
  is no repeat of the plan an earlier attempt wrote. The re-run attempt starts with a turn-local note of what the
  turn already recorded.
- **What the coach never writes:** dates, ids, provenance, sitting records, findings, pack copies, epochs, the engine's
  marks, counts, clocks, a span's end day, the unit opened by a unit plan in force.
- **Quotes** are matched with case, spaces, punctuation and diacritics folded (`quote.py`); the stored text is their
  original span, copied by code from the client's words through `quote.py`'s own exact, diacritic-folded match (one
  match only; none or two refuse). The host's `project_quote_span` is not used: it takes the closest window even
  when the quote is inexact, and its fold keeps diacritics (amended in P11).
- **A run that reads a file** (P16d; a call's review): the host puts the file's `id` and `text` in the run's context
  (`RUN_FILE_KEY`, `src/domain/project_turn_keys.py`), only words that may be quoted as the client's, with the record
  day beside it and, when it is known, the client's day the file is of (`day`, P16g), which dates the programme's records. Such a run's evidence is a `file_quote` and nothing else, found by the same match: `turn_ids` empty,
  no modality, no `asked_text`. The text is outside material: it stays in the run, in no record, log, specialist message or
  task body. The same call may be reviewed again by another run, so what makes two quotes one is the file, the kind,
  the fields (but code's `pack_version`) and the words, looked for in the record on the client day the file is about.
- **Ending an open pause, or a stop, before the return is built** (P21): `set` on `pauses` with its key and
  `resumes_on` today; on the span's own first day, tomorrow. The tool's description, the refusals and the summary's
  line while the span lasts (§5.3.7 item 4) say so.

#### 5.3.2 The sitting interface

The kernel tool opens no sitting. A type's tool or service raises an opener through `SittingService` (injected into
the type's services by composition; its protocol `SittingInterface` is in `src/domain/coaching/api.py`):
- `open(run, box, origin, line, performed_on, plan, known, record)` → the box's open record if one is open (a second
  opener while it is open feeds it); otherwise a new record with the next **sequence number of that box on that client
  day** (ruling 12: the intake's trial and the first lesson on one evening are two records, `…:lesson:1` and
  `…:lesson:2`). Refused while the status is not active, computed after the batch's earlier items, and for a line whose
  plan, version or attempt is not the pointer's, read in the same transaction: a lesson on a replaced line could move
  nothing, and the client would be taught it again. The refusal names the line to send. A line the plan does not hold
  (the coach writes the id) is refused with the lines it holds, here and for a day's late record; the plan's versions
  are read before the transaction, since a saved one never changes. With no pointer, or no plan found, nothing is
  refused, and `report` is not held to the pointer: it tells what was run then. One record open per box at a time: one
  left open by an ended day is closed first, by that day's end. Two openers at once make one record. `record` holds
  fields the new one has from its first write; one already open keeps its own;
- `close(run, box, closer, record_fields)` → the box's `judge(view)` answers a verdict: `done` · `partial` ·
  `unknown`, "what was done", and flags. The verdict is merged onto what was reported, in the same transaction. The
  answer hands the view back, so a type's tool can say what is still missing;
- **what the rule sees** (`SittingView`): the line and its fields, the unit's lines in order, the evidence that is the
  sitting's own (of the box's kinds and its client day, written up to its close, so what the coach wrote before opening
  or reporting the sitting is not lost; but for what a sitting closed before its opening that day had taken, which is
  what the box's rule says that one's line takes; or in the turn that opened, closed or amended it), what was reported,
  the closer, and the **earlier sittings of the same line**;
- **a line may be finished over several evenings**: the earlier sittings handed to the rule are the closed `partial`
  ones of the same box, unit, attempt and line, within the look-back, back to the line's last `done` (a
  line run again starts anew) or to a gap of `return.line_only_below` days (PP-2, 29) or more between two sittings of
  the box. A shorter break changes nothing, the evening a pause closed included: a lesson in progress is taken up as it
  was left. After one that long, declared a pause or not, the line is gone over again. A line of an older version of the
  plan is the same line when its words are (§5.3.4, "A line is known by its words"); a rule a type wrote itself is
  handed the sittings of the line's own version alone. What the sittings add up to is the box's rule's. The intake's trial has none and never adds up;
- a pause span starting today closes the day's open sittings in the span's transaction: each is judged over what it
  holds, so nothing recorded is lost, its outcome is `partial` and the pointer stays;
- **`settle(day)`**, one of the two writers run before a read (with the inbound contact, §5.4.5): closes every sitting
  still open from a client day that ended, with the box's outcome rule, and replays the types' after-write mirrors
  (§5.5.8);
- **a late report**, `report(run, box, closer, performed_on, record_fields, why, origin, line)` (a call review after
  the call's day ended), appends an `amendment` to that day's latest record of the box, which is judged again with what
  it adds; closes that record when it is still open; or writes a new record, already closed, with the next sequence
  number when there is none;
- **an amendment by key**, `amend(run, box, key, record_fields, why)` (as built): adds record fields to the closed
  sitting `key`, of any day, and has it judged again with the evidence of this turn. For what is known to belong to one
  sitting and comes later, as Learning's call does. Refused for an open sitting, for one that is not there and with no
  field sent;
- **the pointer** is the next line of the unit plan in force, stamped `plan`, `version`, `attempt`. A sitting moves it
  only when its own line carries the same stamp, or is of an older version of the same unit and attempt (§5.3.6 item 6), and
  only in two cases: the line was gone through (`done`) and the pointer stands on it, in a newer version on the line worded
  the same, and then to the next line, or to none after the unit's last; or the report names the line to
  take next (`next_line`, a line of that plan, which a newer version in force must have too), unless a later day of the box has run. `advance(view, verdict)` names
  the line, and the kernel holds it to this rule. A `partial` or `unknown` outcome, a pause and the trial leave it. An
  amendment moves it only by turning the outcome into `done`, and never back, so it cannot undo a later sitting's move.
  A line after it that is done already is passed, so a line told of out of its turn is not offered again; a line run once more
  after its own `done` is followed by the next, whatever that was, since the client went back to it on purpose.

**As built (P16c):** the whole rule is one table, step by step, in the docstring of `src/domain/coaching/sittings.py`,
with its invariants; a walk of short step sequences checks them against its own books
(`tests/unit/coaching/test_coaching_sitting_sequences.py`). The interface takes the run first, since the day, the turn
and the actor are the run's. Learning's lesson is its first user (P16f), through
`standing`, `look` and `feed` beside the four.

**As built: a sitting's plan** (`sitting_plan.py`). A line says what a sitting is about; how the coach means to go through
it with this client, today, it decides at the opening. Kept nowhere, that decision lived in one reply, and the later ones
went by what the coach remembered of it. So a box may declare that its sittings open with a plan (`Planned`, §5.5.5):
- **the plan**: `why`, a few words, and one to eight parts, each a short name, a sentence and the ids it works on. Code
  numbers them p1, p2 and on, in the order sent. The coach may name the part to **leave out first** when not all of it fits
  (as built: a count of what an evening holds, never clock time, which nothing here measures), so that what the parts
  build up to keeps its place; it is shown, and code never acts on it;
- **the opening brings it.** The kernel gives the piece of schema (`plan_schema`) and the checks, and the type's opener
  puts the piece into its own tool; the kernel's tool still opens nothing. An opening is refused without a plan, with nine
  parts, with more than can stand under every message (one bound on the whole, none on a single text), or with an id
  nobody knows, and the refusal says everything to put right at once: by how much it is too long, and the known ids
  closest to an unknown one first. An id that differs only by case is stored as the known one. Known ids are what the unit plan names in any version, every entry of the
  kernel's lists (`nameable.py`), and what the type vouches for of its own ledgers and packs (`known`); what a type writes
  beside the plan, as a lesson's sheet, takes the same (`SittingInterface.nameable`). A repeated opening changes nothing; one
  that meets an open sitting with no plan gives it the plan it brings, when it names that sitting's own line (else it is
  refused with the line that is open);
- **a change comes the same way**, in the same piece beside any later call while the sitting is open (`change_plan`):
  parts added under the next numbers, parts left out, and why. The plan as first written stays, the change stands under
  it on one line, and at least one part and at most eight stand after it. A turn that is run again changes nothing twice,
  and a part that stands already is not added again when the plan is sent once more;
- **none**: a sitting code opens (the origins the box names in `unplanned`) has no plan until the coach sends one, and
  a chat's summary says so while it is open; one
  told of afterwards (`report`) and one kept before there were plans have none. A closed sitting keeps its plan.

**As built: how the plan stands** (`sitting_state.py`). The plan says what was meant; what became of each part only the
coach knows, and a later reply cannot tell it from the plan. So the coach says it with every answer, in a required key of
its answer object, `sitting_state` (hook 2's `answer_fields`), which the kernel declares for every registered type with a
box that keeps a plan, in the type's own word for a sitting, and for nobody else:
- **the value** is one string: every part that stands, by its number, `not reached`, `in work`, or `finished` with a mark:
  `alone`, `with_help`, `not_done` (tried, and it did not come right). `none` where nothing is due;
- **when it is due**: in a reply to the client while a sitting with a plan is open, the reply that opens or closes it
  included (a message whose run began before the sitting had its plan, and did not give it one, owes nothing), and in
  the review of a call while a sitting of the call's day is open with its plan. The day's message, a reminder and every other run code
  starts write `none`, and it is not read;
- **kept at the run's end**, after the run's tools, on the open sitting, else on the day's last one: parts the reply
  added are due, parts it left out are not. A closed sitting takes it without its close being judged again, but from the
  review of a call it takes none: its marks tell what came of the parts there, and the call was no part of it. Of two runs
  that said a state the one that started later wins; the same run again changes nothing, and a miss overtakes nothing;
- **a miss** is a due state that is absent, `none` or unreadable. What was said before stays, the next message says so in
  one line, and one line is logged. A value that reads in part keeps the parts that read; the others stand as before and
  are named. Nothing is guessed: a `finished` with no mark, other words, or two answers for one part do not read. A bare
  number is a part's only at the place of its id, in a value that names none by `p1`: the reply that opens a sitting says
  the state before anything has shown it the ids. Such a value reads whole or not at all: a bare number may also count
  the parts, and a count never names each of them once. `alone`
  and `with_help` read without `finished`, since only a finished part takes them; `not_done` alone reads so of
  a part that stood in work or finished before, and of no other: there it may mean still to do. Numbers
  joined by a comma, a slash, `and` or a space share the words after them, `to` or a dash is the whole stretch, and any
  other sign between them, or words that end in a colon, leaves the part before it unread. A value too long to be a state
  is a miss. After a miss or a part unread the next message says which
  words read;
- **code never changes a mark.** A finished part whose ids have no answer in the sitting is shown with `no answer
  recorded`, by the one reckoning of what is answered (`NamedThings`);
- **it never costs the client the answer**: a store that fails or hangs is logged and left, after two seconds at most.

`sittings_run` and a type's hour clock count records, so two lessons in one day count two.

#### 5.3.3 The pages: `client/`

A read-only top-level root served by `WorkspaceService` through its `read_roots` callable (§5.7), the second root
beside `playbook/` (`src/services/workspace_service.py:346-350`). It is gated to the run's project, refuses every
changing command, and is not searched by a grep of the project folder; the project block's folder line names it beside
the folder. A path that puts it inside the run's own folder (`projects/<slug>/client/…`) is read as `client/…`,
unless a live file of the project stands at that very path: then it is the file, for every command.
- **Kernel pages:** `index.md` (what each page holds, attribute names and forms, the exact grep forms), `now.md` (the
  uncut summary), `for-client.md` (plain words, for "what do you know about me": the client's givens, goals, situations and what
  they can do now; never engagement, notes, standings or the agenda), `about.md` (givens and direction), `programme.md`
  (phase, bound for, plan and unit in force, attempts, results, open triggers, breaks with return marks),
  `sittings/<yyyy-mm>.md` (a sitting's plan with its changes and how its parts stood, those left out named, after the close too), `plans/<version>.md`, `evidence/<yyyy-mm>.md`, `notes.md`, and, of a type that
  declares open points, `open-points.md` (all of them whole, by unit, and those let go with the reason; §5.3.4).
- **Gate pages, paged** (ruling 11, HR H4): the evidence a gate judges (a unit end, a level check) is rendered from the
  fields the gate reads (typed fields, `answer_text`, ids; never `asked_text`), split by the type's `page_by` field
  (Learning: the skill) as `evidence/unit-<u>-a<n>/<page>-<k>.md`, each window at most 100 KB
  (`VIEW_MAX_BYTES`, `src/domain/workspace.py`) with a code header "window k of m". A size test renders the three-year fixture's
  largest unit and level check. The concluding write cites the evidence ids it read; a window none of whose ids is
  cited makes the write `uncited_conclusion`, shown on the gate page.
- **Type pages** come from `views` (Learning: `typical-mistakes.md`, `levels.md`, `words.md`, `can-dos.md`, `programme-items/<part>.md`, `check-<skill>.md`).
  A page that shows more than the facts hold declares it (P16d, `Page.reads`; the table is in `extension/views.py`): the values of a
  `keyed: open` attribute, those written in the last days, an evidence kind's last days, a part of the pack copy in force, a ledger of the type's own.
  The kernel reads them only when that page is opened, each to a bound, and a page cut at its bound says so.
- **Verbs** are the workspace's own: `view` (a long page gives an outline with line numbers), `grep`, and
  `history <page> pattern=…` (changes grouped by attribute and key, newest first; kept because the owner asked to "see
  how one value changed", ruling 19). There is no as-of view (ruling 18).
- Every physical line starts with its record id and kind; their text is wrapped and its markdown neutralised, so no id is
  lost to the 2,000-character line cut (`src/domain/workspace.py:72`).
- **The channel** is the ordinary workspace result: a `view` result is never stored ("Nothing from the workspace enters
  session history", `src/infrastructure/workspace_tools.py:7-9`), so no new field is needed (AR F21).

#### 5.3.4 The turn summary and its channel

The summary is the run-start hook's answer (hook 1), called by Smart directly on every run of a coaching project,
whatever the playbook pilot's setting. It sits where the Learning state block sits today, a keyed turn-local part at
the end of the last user message, never stored (`src/agents/core/smart_response_agent.py:1075-1079`). Its worst case
is under 6,000 characters (a test on a fixture with every kind due and an intake at work), and up to 1,700 more while
`Views.line_state` stands in it.

| Run kind | Kernel sections | Type sections (Learning) |
|---|---|---|
| chat | the agenda whole (or "dues not computed"); **the anchor lines and the step at work's progress section** (§5.3.7; the anchor lines first); one sentence on how to read what follows; with no line left of a unit in progress, that its end comes next and by which text (P16h); the open re-plan triggers with id and text (P16h, at most 600 characters, a cut said in one line; P19's agenda takes them over); **the strands** (below); today, with whether it is an agreed day; the direction and the ids in force only while a step that writes by them is at work (the ids also while a plan is unchecked or its newer version waits for its check); the per-reply thread note never hidden; **policies in force** (the current values of the switches the texts read, §5.5.6); "n records this version cannot show" | among the strands: the stage, the levels held, `return_pace` when on; the words; the forms; the kinds of work; whether the homework set last still waits or what came of it, with a lesson open only that it waits; the voice-note note when the turn is spoken |
| day message | no agenda; the day plan's row and lines, in the event; with a re-plan trigger open and a line ahead, the trigger and that a line whose reason is gone is not named (§5.4.8); the strands (below) but for what the client asked for and the line after the next one, which serve a plan, and the lists of ids in the last sittings' records, and with a sitting open without its plan and how that stands; a small message (`DayMessage.small`: the welcome, the comeback, a pause's rows, the ladder's smaller day) has the dates ahead, how they want to be coached and today alone, and in a pause no day is called an agreed one; today with the status and whether it is an agreed day | in the event (the practice box's `compose`): on an ordinary day how the words go, the words due with the way each is asked, the phrases of the last two lessons; among the strands the stage, the levels and `return_pace`, and on an ordinary day the forms and what came of the homework set last |
| plan run (§5.4.8) | the chat's, but for where a sitting's text is; what is due is in the event | as in a chat |
| call review | status; today's sittings; the plan of the day's sitting, open or closed, a line that the day's answers were not read here, how its parts stand and the parts due in this run's answer (§5.3.2); the open wishes about how the client is coached | stage, words due (the call's task comes from the kept file; rendered from P16e) |
| reminder run | status; the next line's `what` through `signal_value` (no ids); the client's open wishes on how to be coached, since that run speaks to them (as built) | — |

Each type section has a byte budget declared in `views`; the kernel cuts a type section that exceeds it, says so in one
line and logs it.

**The strands** (`strands.py`) say how the programme goes, where the lines around them say where it stands: numbers,
which way they move and what is stuck, as facts that hint at the next move and never as tasks, each with the page that
holds more. The kernel's stand in this order, and a type gets all of them by its declarations alone:

| Strand | What it says | Whose |
|---|---|---|
| programme | in a chat, for two weeks after the project was opened again, the days it was closed and opened on; the unit with its plan's page and the sittings held in it (none running: the one concluded last, and its result); in a chat, of a type that declares open points and gives its units a size, how long the whole programme plan is: its sittings, those still ahead and about when they end at the agreed days, for the coach's own weighing; the agreed days of two weeks with no sitting; the lines done, by their words over every version of the plan, and the lines passed over; the next line whole, on how many days it was begun and how each thing it names was answered; the line after it | kernel |
| the open points | of a type that declares them (below): what the plans named and no sitting reached, those a line ahead needs first, each with why it is open and how often it was carried, at most six; those of the units before as a count, but for what a line ahead needs; from the third day on, what the next plan can do with it; how many units were not read whole | kernel |
| the last sittings | the last two: the day, the line, how it ended (said once: outcome, or what cut it off), how many parts of its plan were finished and what the others came to, what its record holds; with none in two weeks, the day of the last one and its page | kernel |
| the type's sections | what only its subject has (Learning: the words due, some days ago too, new, answered today, those that keep failing; the checks of forms; the last day of each kind of work) | type |
| life | the near dates with the days and the agreed sitting days left; the past ones whose outcome nobody recorded; a moved sitting; a pause to come | kernel |
| how | how the client wants to be coached, each wish whole or, with no room left, not at all, since half a wish reads as another, the newest first, so that it is the oldest that go; their engagement | kernel |
| asked for | in a chat alone: the open requests (whole, or by the id alone when the others leave no room), the situations with no date and, short, the interests, each by its id, so that the next plan and an answer about a wish find them | kernel |

**With a sitting open** only what touches its line stands: what the coach planned for it, whole and never cut, when it has
a plan (§5.3.2): its reason, each part with its number and ids, the part to leave out first, and a line for each change,
under the type's own word for a sitting, the times on the client's clock; the line whole; **how the plan
stands** (§5.3.2): the parts finished, with their marks and "no answer recorded" where there is none, those that did not
come right, in work and not reached, in the first line when that was said and whether the last reply left it out; how
each thing the line names or the plan works on was answered today or before; the key and the parts due in the coach's
answer; the open points its plan works on, each there alone until it is answered in this sitting; the type's sections that ask to stand there, and how the client wants to be coached. A type's section
(`SummarySection`, §5.5.5) can show only what the plan works on (`Facts.standing.touched`) and says where it stands, outside a sitting (`outside`), inside one (`inside`) or both, and with `always` also in a reminder and a small message of the day; one too long for every message has another form for where nothing is cut (`whole`: `client/now.md`, the fold); it is
placed among the kernel's strands and can take the place of none. `Views.beside_line` gives a few words beside a plan line the strands name. `Views.line_state` says, right under the next line of a chat in
which a sitting may be opened, how each thing it names stands with the client, whatever sitting showed it; it is never cut, the summary's
bound grows by its length, and the type keeps that to 1,700 characters (`decisions/learning_line_state.md`).

**What a line names** is the type's declaration on the box that makes sittings (`named`: `NamedThings`): the fields of
a plan line that hold ids, the evidence that answers one and what counts as a success, the pages where an id is looked
up. A type that declares none gets every strand, with no word on what was answered. **The latest answer decides** how a
thing stands, right or missed; an evidence kind with no rule of success says "answered" and no more; what a sitting's
record names and no evidence shows is said to be answered with its result not read, never to be right.

**An answer no sitting took is not lost in silence.** An opening can be refused, and the answers sent with it are kept;
a check can be written by its own step on a day with no sitting. So the next line shows how its things were answered not
only once it was begun, but also when such an answer is among them: one of today counts once a sitting of the line is
opened today; one of an earlier day is named with that day, and that a report of a sitting held then still brings it to
the line. What no report would bring there (another sitting took it, or the day has a record of the line) is said to be
not counted, and no more.

**As built: open points** (`open_points.py`, whose docstring is the whole rule). Sittings end before everything is done, and
a plan is revised. What was planned and not done must neither vanish nor pile up into a debt, so whoever plans the next
sitting sees what is still open, and why, with no need of notes: a thing never taught is taught, a thing never tried gets
an occasion, a thing tried without success gets another way. It is a hint for the next plan: the client is shown no list,
code makes no task or card of it, and nothing is refused because of it. A type switches it on beside what its lines name
(`NamedThings.open_points`, an `OpenPoints`); for one that does not, nothing is read, shown or stored:
- **the point**: a thing a line works on in any version of a unit's plan that came into force, that nothing settled and no
  line still ahead holds. Answers go by the one reckoning (below, "What counts as answered"), here over every sitting
  whichever line it ran; and, once a unit has ended, a thing the programme plan's entry for it names and no line of any unit's
  plan took. It goes by the programme plan as it is now, the unit found in it by its lineage: what it moved to a unit still to come or dropped is decided, not
  lost, and while the unit runs nothing is said, since its plan is the coach's own fresh choice. The long gap after which the line at hand starts again takes nothing from this list: a success
  stands through a break, and so do a miss and its count. Whether a thing held is what the return and the check days ask;
- **the mark**: `never taught` (in no part of a sitting's plan that was begun, and never answered), `never tried`, `tried
  without success`, `missed since its last success`, `answered outside a sitting only` (such an answer does not count toward
  a line, and "never" would be untrue). A sitting that kept no plan, or closed with a part whose state was never said,
  cannot tell what it taught: those things are never tried;
- **how often it was carried**: the days with a closed sitting that took it on, by its line or by a part of its plan, and
  ended without its success, over units, since the last success or letting go. Days of sittings and not lines, because a
  sitting is the occasion on which it is put off, and a revision renames and moves lines; two sittings of one day put it off
  once. One that stood in the line and in no sitting's plan is told apart, since no plan has tried it. From the third day on
  the summary states them, and for the next plan: another way, the unit's closing line, or `let_go` with the reason, and
  which of them may not be let go. It is a fact and not an order, and it is left out of an open sitting;
- **settled** by a success, before the plan named it too; by a place in a line ahead; by a day set for its check that has
  not passed, when it was taught (`checks`: the type's attribute that holds the day, `check_keys`: its keys for a thing); or let
  go, an entry of `let_go` with the reason. Letting go is refused, with the line, for what a line ahead names (an open sitting's
  line too) or what such a line's things rest on, and for a thing no plan in force has named. It holds until a later sitting
  takes the thing on or a later version names it in a line that did not name it before;
- **what rests on what** (`rests_on(facts)`, optional): for a thing, all the others it uses. What a line ahead needs comes
  first, of an earlier unit too, and neither a letting go nor a check day hides it. Without it the order is the plan's;
- **how far back**: the look-back of a chat, 140 days, so that the read stays bounded. An attempt at a unit that began before that was
  not read whole, and nothing is said of its things but of what a line ahead needs: the summary counts such units in a few
  words, and the page names each with its plan. When it is the unit in progress, as after a break of some months, the summary
  says that it began before that day and names the plan's page. Of a thing that such an attempt names too, the point says "no answer
  since" the first day read, or "answered outside a sitting; not read before" it, never "never taught".

**A line is known by its words over the versions of its plan**, and by its id within one, since a line put in before it
moves every id after it: so are the lines done, the days a line was begun and the line a past sitting ran. Words that two lines
of a version share tell neither: such a sitting is told by the words alone, and no line is called passed over that may be
the one done. In a unit
longer than the look-back, what was done before it was not read, so no line is called passed over there.

**What counts as answered** is one reckoning for the summary and for the kernel's rule of a line (§5.5.5): the evidence
given in the sittings that count toward the line, whichever version of the plan they ran, and in the open one. An answer
given in another line's sitting, or in none, does not count, and the summary shows it apart and says so, because the
close asks for it again. With no sitting open, one given today that no sitting took is said to count once a sitting of
this line is opened: an addition to a closed sitting does not reach it, and a sitting of another line may take it. When
one turn closes a line's sitting and records an answer in the next line's, that answer counts toward the first line too.
A type with a closing rule of its own is not
held to this.

**What a chat reads for them, beside the facts** (`Facts.standing`; no other run's start reads it): the sittings of the
running unit back to its first plan, at most the 140 days of the look-back (§5.4.2), in the one sittings query; the
unit's plan versions, which the next line's read brings anyway; the evidence of two weeks once, when the type declares
kinds that answer, or back to the day the line at hand was begun when that is longer ago; what the type's sections
declare (`views.state`). What falls due is read to a limit, so with a sitting open a read that says which keys its line
stands on (`line_keys`), or its plan touches (`plan_keys`), is of those keys instead: nothing due on them is lost to the limit. With none open, a chat (no other run) also reads what `Views.line_state` needs: `line_values`, of the keys the next line makes, and `line_evidence`. So the cost grows with the unit, never with the course. **For a type that declares open points** the same queries reach
further, since a point outlives its unit: the sittings and the evidence that answers go back to the look-back, and the plan versions are those of every unit and of the programme plans. The log of `unit`, which tells the versions that came into
force, is read beside them, and the days its taught things are checked on beside the last reads: more documents, and no
round trip more. That cost grows with the last 140 days, and by the plan versions, a few a unit, with the course. These reads run at the same time as the
type's facts, which bring the ledgers they were made of (`TypeFacts.ledgers`), so the client waits no round longer. Each
fails alone: "not computed" stands in its place and the rest of the summary is whole.

**As built: what is longer stands on a page.** The unit's plan in force, with every line and field, is the page the summary
names beside the unit; the step texts say when the coach reads it. The cached prompt holds no text of the programme's: it did
for a while, with lines in the summary on what was newer than the block (`decisions/coaching_texts_read_from_pages.md` says
why that ended).

#### 5.3.5 Notes

A topic word, text, optional `about`, written once; one page, newest last, a heading per month (PP-35). Never a value
code reads, never a gate's evidence, never the only home of a wish, date, goal or trigger.

#### 5.3.6 Plans and I7

1. `plan` saves a version, never in force at save.
2. At a milestone (the kernel's (a), (c), (d), (f) and the type's), code writes `plan_check` pending for that version
   and queues the checker; only the first version saved after the milestone's trigger is queued. The checker ships
   before the switch (ruling 20), so every pending check is queued as it is written. The check of a frame's first plan starts
   four minutes later (as built): the first unit is planned right after it in the same run (§5.4.8), runs under this check (item 5)
   and is read with it, whole, beside the text it was made by; no check of its own ever comes.
3. Findings arrive as `plan_finding` records; the coach answers each with `set attribute=finding key=find-2
   status=accepted|rejected why=…`; a revision cites the findings it accepted.
4. **I7 at coming into force:** a `set` of `programme_plan` (or `in_force: true` on the plan) brings a milestone version
   into force only if a finding set exists for it or for the version it derives from, every finding is answered and
   the accepted ones are cited. Otherwise the version is kept, not in force, and the answer says why. "Derives from" holds
   through versions in between that have no check of their own, so a version kept out for one missing cite is mended from itself.
5. **At a frame's first plan (PP-34's code clause, AR F32):** while the programme plan's check is pending, its first
   unit plan may come into force marked `under_check: <plan version>` without its own check; the first unit runs, no
   second unit is planned, and the line pointer advances as usual. When the programme plan comes into force, the mark
   ends; when the plan is revised instead, the unit continues under the revised plan's first unit or a re-plan trigger
   is written, by the revision's `derived_from`. A unit plan at a type's unit-plan milestone otherwise comes into force
   only past its check, or on the coach's write marked unchecked when the checker failed; the check is retried at the
   next run. The switch's rehearsal runs this case (P18).
6. A unit plan put in force opens the unit (lineage from the outline, attempt counted by code) and sets the pointer to
   its first line, stamped with the plan, version and attempt. A revision of the unit already running goes on in the
   same attempt (a sitting still open on a line of the older version moves the pointer on when it closes `done` and the new
   version's next line is that very line, or when the close names the line to take next and the new version has it); the answer names the next line and says that a line listed again is offered again, since code cannot
   tell which of the new lines an earlier version already ran.

#### 5.3.7 The step at work: what reaches the model on every turn (d4.3)

**The gap.** A step that runs over several turns (an intake over a week of evenings, a check, a review, a return)
needs three things on every turn, and the model keeps none of them by itself: which step is at work, the step's text,
and how far the step has come. A project session keeps a loaded skill's body whole, as a `Tool result:` line, only
until the **fold**: the idle fold after a quiet spell, the ceiling fold, or `$new` (`project_channels/ENGINEERING.md`,
the fold; the main chat's stub logic does not run there). So a text loaded on an evening lasts that evening; the next
evening's generation starts with neither the text nor any answer the coach kept only in a reply. And d4.1 never said
how code learns the step of a coach write, though `by` (§5.2.3), the concluder rule (§5.3.1) and I2 read it.

**The rule: a step's state lives in records only; on every chat turn code shows the step at work, its progress and
whether its text is in front of the model; the model never has to remember any of it.**

1. **The step of a write is named on every call.** The `coaching` tool takes a required `step` field per call,
   applied to every item of the batch, and `by` is that step (§5.2.3). A call without it is refused, like a write
   without `why`, with the steps the programme may name and its `bound_for`; one repair round. A step the type does
   not run is refused. So a batch never changes step midway, a check written inside a lesson names its check, and
   start → intake → goals in one turn is three calls with three steps (I2 keys on step and client day, unchanged). A
   type's own tool names the step of the kernel records it writes the same way (the lesson's writes are `sitting`).
2. **Conclusions are exit writes.** `names.py` lists each kernel step's **exit write**, the write its contract names
   (intake: `bound_for` written by intake; `plan_check`: every finding answered; `return_entry`: its `last_return`
   entry; `return_end`: its conclusion; and so on); a type step declares its own in `steps`. Anchors, the re-intake's
   end and a type step's due end read the exit write, never "the latest write by that step", so an interim write
   never takes a due off the agenda.
3. **The step at work is computed**, purely, from records: the step of the coach's latest `coaching` call unless that
   step's exit write came after it, and the step `bound_for` names; at most two, the latest call's first. Before the
   first coach write, with nothing bound, it is `start` (P16h): otherwise nothing would name the text a programme
   begins with. Code reads what the coach wrote; it decides no next step (concept §2 rule 1).
4. **The anchor line names a skill and states the fact.** Step texts are system skills scoped to the type
   (`project_types: [learning]`, as `lang-placement` is today), never `resources/` files, which `use_skill` cannot load;
   several steps may share one skill, and a step run on the common text alone has no line. Smart finds which skill
   bodies the outgoing history holds in this generation and passes their names to hook 1 (§5.7). The summary's first
   line is then, for each step at work with a skill: "step at work: `intake`. Its text, `coach-intake`, is shown above:
   act by it." or "… `coach-intake` is NOT in this conversation: call `use_skill coach-intake` before you answer." An
   open sitting of a box declared `held` (Learning's lesson) gets the same line for its box skill, first; one of the intake, which runs no line of a plan, is run
   by the intake's own text, and the step's line names it already. Before one
   opens, the line after the unit plan's next line says where the text of the box that makes sittings is (P17), for step
   `sitting` has none of its own. Only the chat run kind carries these lines. While a pause or an end span covers the
   day the steps wait (P16h): one line stands for theirs, with the state, the span's key, that a first answer after a
   long absence is step `return_entry`, with that step's text, and the `resumes_on` that ends the span, written by step
   `pause` and only if the client wants to go on (P21's `ReturnService` takes the line over); no step is at work and no
   progress section shows. A write by a step whose skill is not in this generation is answered with a `Tool note:`
   naming the skill, once per step in a run.
   *Host fix in the same PR:* `visible_skill_names` (`src/domain/skill.py`) matches the skill marker only at a line's
   start, and a project's stored line starts with `Tool result: `, so in a project `use_skill` never answers "already in
   your context" and every reload stores another copy; the match is fixed and tested.
5. **The progress section**, a kernel section of the chat summary computed from records and written by no one, for
   the step at work: its exit row (for intake: every placed belief has a value or `not_shown`, and the type's
   intake-complete fact, each yes or no; `not_shown` is accepted from intake and any other step that opens the
   belief's epoch, and may come without a value, P16d) and, **only where the type declares one**, its checklist (Learning: `start`
   and `intake`; a check reads its gate pages, §5.3.3). Each item is one line in words from typed fields, no id lists:
   `done` (value, standing), `not shown`, or `open` with what was gathered; of an attribute whose entries it asks for
   (Learning's `intake`: item labels), `none yet` while nothing of it is in force, and then nothing. That one is no
   placed belief, so the exit does not wait for it. What only the client can say (`told`: Learning's why, situations,
   earlier learning, likes) stands on one line in the type's words while nothing of it is written. **One window:** records after this step's
   last exit write, and for intake within the current epoch, so a re-intake never starts out "done". Items count only
   the sources the vocabulary allows them (a speaking sample comes from a call), and an item's evidence key is a value of the
   type's `page_by` field where the kind has it, else what its `about` names (P16d). An item of evidence the type `held` (Learning: 5
   attempts at reading, 3 at writing, 3 calls read) is part of the exit row, with how many there are. The section is at most 1,000
   characters; the summary's worst case stays under 6,000 (`Views.line_state` aside, §5.3.4).
6. **What a reply knows that records do not.** The question just asked and the next probe live in the bot's per-reply
   thread note, which the host already keeps across folds; Smart hides that note today whenever a state block shows,
   and the coaching summary must never hide it (a test). Learning's `FOLD.md` asks the fold to carry an answer given
   but not yet written into that note. The kernel's common text states the one rule the section depends on: **write
   each answer, sample or estimate in the turn it arrives, beside the reply.** Code refuses intake's exit write while a
   placed belief has neither a value nor `not_shown`, an item of `told` has nothing written or a held item of evidence is short
   of its count since the epoch began, and `start`'s while its
   checklist has a value missing: a stored-fact check of the contract's own exit condition, as I7
   is, not a judgement. An intake is not passed by: while the course is bound for it, `bound_for` to a further step is
   refused to every step on the same grounds, as it is to a `start` that would go past an intake never held; and an intake
   that binds a course bound for nothing yet is held to the start's list too (`write_rules.ending_steps`). That the client
   would rather not say is an answer, written in the item's place. **A held item short of its count** is closed by its belief
   (`Held`), written on a later day than the last thing any held item counted: a value where any evidence of its key is on
   record since the epoch began, counted or not, `not_shown` with or without. One rule for every item, read by the refusal and the summary alike (`held_evidence.py`),
   so that no intake ends on one evening's talk and nobody is held for ever.
7. **What is measured.** The run line records the anchor lines placed and whether the named skill was then loaded.
   The P18 rehearsal measures write recall offline (answers given against records written) over an intake that crosses
   a fold, and reports it; the owner sets the bar on that number.

**Declared by the type.** In `steps` (§5.5.3): per kernel step it runs and per step of its own, its `skill` (or
`common`), its exit write (a type step's), an optional `checklist`, and what `rests` while the
programme is bound for it: summary sections and the practice of the day's message (Learning's intake: what calls for
practice or a check, which would change what is being found out). In `boxes` (§5.5.5): `held` per box. Startup
validation (§5.5.10) refuses a skill that is not in the catalog for the type, and a checklist item naming an undeclared
attribute, key, evidence kind or type fact.

**Learning declares** (P16; the skills written in P17, each standing alone, since the anchor may send the coach to read
it fresh mid-step): a text for each of its twenty-one steps: the kernel's `common` text for `sitting`, `check`,
`client_message` and `pause`, and eight skills for the other seventeen (the step texts of §5.6.3); checklists for
`start` (the rhythm, the sittings and window of `availability`, `learning:lesson_length`, `learning:language`) and for
`intake` (told: `goals`, `situations`, `self_view`, `interests`; `learning:level` for each of the four skills, `learning:first_language`, a sample for each skill from the
sources the vocabulary allows, but for listening, which every step text leaves for later: `LATER_SKILLS`; held: `learning:can_do_attempt` of reading and of writing and `learning:call_result`, each closed by the skill's `learning:level`); the lesson box held; the sent-call and daily-practice boxes not held (each is one run).
Learning names no intake-complete fact in its steps: an intake is several meetings that find out what the learner can do and
teach nothing, so that one of them was held says nothing of whether it is done. The fact is still computed under its stored
name (`intake_complete`); no summary shows it and no step ends by it. A meeting of the intake is stored as the line `trial`.
What the unaided tasks of reading and writing add up to is counted by code, by the rule of the intake's text, and shown once the intake's
tasks of both skills are in and no meeting is open, until both levels are written (`learning:level_count`, `level_count.py`): the level rests on every mark on record and not on what is remembered of
them. Who will do no more tasks before that is judged by the coach from the tasks. The level itself is the coach's to write; the count concludes, stores and refuses nothing. It is read from the epoch the
intake opened, which the reader has then anyway (`Facts.epoch_began`), so no run reads more for it.

**Next, not in the launch: code delivers the text.** The same need covers every procedure at unit level and above.
Delivery would come from hook 1, not the playbook pilot (which is behind a switch). The cheapest reliable form is the
text stored once per generation as code-written tool activity (one cache write, cheap reads after), which needs a host rule for code-written tool activity (never in a user-role message) and a guard against a second load.
It replaces the anchor line with no change to the `step` field, the exit writes, the progress section or any stored
shape (§14 item 7).

Step texts may one day be delivered by code, from hook 1. **A moment card never is** (owner, 2026-12-23): its only way is
the existing one, `RunStart.cards` for what code counts, the one ranking, the one placement. How many come is decided
by that ranking's cut, whose rule may differ by the cards' own marks (cards that name a list: the best of each list, on the
learner's message ranked by title and cut once more across the lists; all others: the ordinary rank cut), never by a second path. No
hook, summary section or type writes a card or a text that does a card's work
(`decisions/learning_cards_one_cut_by_title.md`). **As built, the runs a course starts for one moment** (the comeback, a
pause's note, the welcome back, a call's report): hook 1 names the event in `RunStart.events`, and the host's typed
events, which are part of that same channel, place the type's one entry for it. Nothing is ranked there, since only one
thing can hold; the hook still names no card. **As built, a hint stays in the talk** (owner, 2026-12-23,
`decisions/hints_stay_in_the_talk.md`): every hint a run's request carried stands beside its turn in the later requests
until the fold, for a type that declares `hints_stay`. The placement is still the one placement: no hook or type writes a hint into the talk.

### 5.4 The engine

#### 5.4.1 The client day, the tick, the claim, the task

- **The client day** (ruling 13, HR M2) is their local calendar day in their profile's time zone, cut at a fixed small hour,
  the switch `day.cutoff_hour` (default 04:00, the same for every type): a lesson at 01:30 belongs to the day before.
  The window start (`availability:window`) only says when the day run fires; it never moves the boundary.
  `client_day(instant, zone, cutoff)` in `src/domain/coaching/client_day.py` is the one function every `on` comes from.
- **The tick** is the worker task `coaching_day_tick`, run hourly by a new scheduler job `alek-bot-dev-coaching-day`
  (`22 * * * *`, the slot the old job leaves; `docs/07_deployment/SCHEDULERS.md`). It lists active users and their
  projects whose type is a registered coaching type (by package id) and which are **neither archived nor unbound**
  (ruling 15, HR M4: no workroom, no day run), and fires a programme's day at the first tick after its window start.
- **The claim** is forward-only and create-only (ruling 19): in one transaction it is refused when
  `day < _claims.last_claimed_on`; it creates `coaching_code_day_claims/{day}` with `state: claimed`, `attempt: 1`, or
  takes an existing claim whose `state` is `released` again (`attempt + 1`, HR M8); it sets `last_claimed_on`. A
  time-zone move west never replays a day; a skipped day costs nothing, since dues carry their dates.
- **The message does not go into a talk** (`day_hold.py`): it speaks to a client who is not there. While a sitting of the
  client day is open, or the client's last message in the programme's channel is less than `day.quiet_minutes` (30) old,
  the tick claims nothing and the next one of the same client day looks again. A sitting left open in silence holds its
  own day only: the day's end is what the kernel takes it as broken off by. A plan run under way holds it too (§5.4.8). A sitting code opened because nobody had
  (origin `fallback`: a phrase saved at noon), which nobody planned or closed since, holds nothing and is no sitting held that day, for the
  message, the invitation and the missed days alike (`SittingRecord.by_code_alone`). The task looks again after its reads,
  and once more right before it counts the day, each time on a fresh read, since a talk may begin after the tick; it then
  moves its claim to `released`. A client day that ends while held had no message.
- **The latest hour** (`day.latest_hour`, 22 in the client's zone; `client_day.message_until`): from then on the tick claims
  nothing and the task posts nothing, since a message in the night is worse than none; the day passes and is no missed
  one. The first hour from the window start is always allowed, so a client who chose a later hour is written to in it, and
  one whose window opens shortly before the latest hour still meets the hourly tick.
- **The fan-out** follows `StartDailyEmailReviewTask` (`src/services/start_daily_email_review_task.py:34-95`): one
  named task `coaching_day` per programme, day and attempt (`dedup_key = coaching_day:<user>:<slug>:<day>`, from the
  second attempt on with `:<attempt>`, or the queue's memory of a used name would swallow the second look; mapped to a valid
  task name by `enqueue_worker_task` as the daily review's is); a failed enqueue marks the claim `released`. The
  fan-out is kept (ruling 19): an inline run of every programme's turn cannot finish within the job's 180 s deadline.
- **The task** (the `/worker` blueprint already refuses an inactive user for a task whose payload names one,
  `src/web/main_service_routes.py:40-52`):
  1. moves the claim `claimed → started` conditionally; a task that finds `started` or `sent` ends 200 (HR M9: a
     re-delivered task never posts twice);
  2. runs `settle(day)` and builds the facts; **a failed read answers 500 before any turn starts** and moves the claim
     back to `claimed`, so the queue retries (HR M8); `nothing` is a row only for a read that succeeded;
  3. calls `plan_day`, composes the row through the type's box;
  4. before posting, `count_client_day(user, day, slug, limit)` with the lowest `availability:limit` among their active
     programmes (ruling 14, HR M3); a refused count turns the row into `nothing`, logged;
  5. sends through `notify` with `run_origin = COACHING_DAY_RUN_ORIGIN` (`background:coaching_day`) and moves the
     claim to `sent`. A started turn's outcome is final (one lost beats one doubled).

#### 5.4.2 The fixed fact reader

`EngineReader.facts(programme, day, run_kind)` (`src/services/coaching/engine_reader.py`) builds one frozen `Facts`:
the projection's current values and their anchors (§5.2.5); `latest_evidence` per evidence kind (so a call that
arrives after a check concluded "not shown" puts that check back, F9); the sitting records within the look-back, and
those of the last 14 days again as `recent_sittings`, which the summary's reader gives too (P16d; for a chat it adds
`standing`, where the unit stands, §5.3.4); the
spans with their break kinds; the engine's marks; the inbound contact days within the look-back (§5.4.5); then the
**type facts** from the type's provider under its contract (§5.5.8). The kernel side is closed: a new kind of kernel
read is a kernel change; a type's computed fact is declared in its vocabulary and needs none. A read that fails yields
`Facts.unread(source)`. The reader never writes: `settle` and the inbound contact run before it, explicitly, at run
start and in the day task.

#### 5.4.3 Due kinds

A due kind is a pure function `evaluate(facts) -> DueLine | RankedCard | None`, with `ends_with` (the write that ends
it) and `waits_for` (the waits it waits on), each with a per-kind table test that has a row where its end fact holds
and the line is absent (I12). Status `paused` makes every due wait whatever its own `waits_for`. Every anchor is read
from the anchors projection and is `max(anchor, the last intake's conclusion)`, so a re-intake restarts every due.

| Kernel due kind | Fires when | Ends with | Waits for |
|---|---|---|---|
| `plan_pending` | no plan in force for the frame; the frame's or setting's value changed since; a re-plan touched it; `bound_for: plan` newer; a type milestone's `when` | a plan newer than the cause | — |
| `unit_plan_pending` | plan in force (or the first plan under check, §5.3.6(5)), no unit | a unit set | — |
| `unit_end_pending` | no next line left and no result for the attempt (BP X10) | the unit result | — |
| `reintake` | `plateau` or `return_entry` chose it | intake's conclusion after it | — |
| `type_step_pending` | the type step's fact | the step's write | as the type declares |
| `plan_check_answers` | findings in | every finding answered | — |
| `plan_check_failed` | the checker failed n times (BP X11) | findings in | — |
| `sitting_outcome_unknown` | a day-end close with outcome `unknown` | the coach's amendment of that sitting | — |
| `date_passed` | a goal, situation or event date before today with no outcome and no trigger citing it | the outcome, or a trigger citing it | — |
| `replan` | an open trigger | `review` takes it | return wait, except a date that cannot wait |
| `review` | the second distinct unit ended since the last review-mode re-plan, else `review.due`'s weeks after it, the first counted from the first plan in force | a review-mode re-plan | return wait |
| `return_entry` | a return mark from PP-2 | a `last_return` entry after it | — |
| `return_check` | past PP-3 at the second sitting back; PP-4's band when the type's `return_sign(facts)` holds | its evidence after the mark | — |
| `return_end` | the second sitting back; no line left and no check due; or PP-6 | `return_end`'s conclusion | — |

`plan_check_failed` and the "no next line" start of `unit_end_pending` are additions to the concept's table (§12.1).
**Not due kinds** (R7): the sitting day and PP-13 (day-plan lines), an awaiting answer's check-on (the host renders it
with its date), their unanswered message and an inbound artefact (the turn's own input).

#### 5.4.4 The agenda

`compute_agenda(facts, kernel_kinds + type_kinds) -> CoachingAgenda` (named so it never collides with the Goal and Area
`Agenda` section): every line with kind, source, "due since", typed fields and `ends_with`; values from their records
quoted through `signal_value`; listed, never ranked, never cut; a failed read renders one line, "dues not computed",
never a partial list. Ranked cards go to the host's code-signal seam (`ChainRankingService`), never into the agenda.
Nothing is stored; the agenda is recomputed on every run.

#### 5.4.5 Status, break kinds, inbound contact, the ladder, presence

- **Status** (`programme_status(spans, day)`, pure): `stopped` when an end span covers the day, `paused` when a pause
  does (from `start` up to the day before `resumes_on` or `ended_on`); `active` otherwise. One source (R4).
  For a coaching project the Passport's `status:` line is its mirror, written by code through the public Passport
  writer extracted from `ProjectCommandService._set_passport_status` (`src/services/project_command_service.py:435-467`)
  in P3, whenever the computed status changes (after a span write and in `settle`); the fold carries the line through
  and its edit is refused, by the template flag `status_owner: coaching` (generic, P4).
- **Break kinds** are data in a type's vocabulary: `practice` (default and whether their word may change it), `open_note`
  (PP-9), `reply` (a text id). The kernel ships `ordinary` and `illness_or_loss` with d9's values; a type takes them by
  default and may add its own with its prefix. The shape is open (ruling 18): the fitness-only fields (`check_ons`,
  `ends_on: clearance`, `return: replan_first`) are not built; their names are reserved in the golden file, and adding
  them later is an enumeration value and a reader each, with no stored shape changed.
- **Inbound contact** (ruling 8, HR H1): at run start of every run their own contact started (a chat turn in the
  project, a practice answer, a call review of their call), the contact service writes one `contact_in` create-only for
  that client day and origin, before the facts are read. A day is **active** when it has any `contact_in`; it is
  **present** when it has one from an origin whose `presence` is yes, or a sitting of a box whose `presence` is yes (an
  origin may override its box). Silence counts days with no inbound contact, as today's code does
  (`learning_silence.project_last_active_day` counts any owner turn); days away count days since the last present day.
- **The silence ladder** (`ladder.py`, moved from `src/domain/learning_silence.py`, neutralised): smaller after three
  silent days (the owner's decision of 2026-12-23; two before), one comeback line on day 7, then quiet (`day.ladder`);
  the type composes "smaller": one thing, and another each day (`word_lists.py` for Learning). Silence is counted from the latest of their last active day and the last span's `resumes_on` or `ended_on`, so a pause's days are never
  silent days, and **after a dated pause the ladder restarts from the welcome** (ruling 9, PP-12): the welcome day is
  ladder day 0; unanswered, practice continues, smaller on day 3, the comeback on day 7.

#### 5.4.6 The day plan, the sitting day, the return

- **`plan_day(facts, descriptor) -> DayPlan`**, one row, checked in order: `nothing` (stopped; daily message off; a
  sitting of today, open or closed: a second call on one evening is one too many, and what is due waits for the next day) ·
  `welcome` (the `resumes_on` day of a dated span, not active since) · `pause_note` (start + 30 days of an open span
  whose kind has `open_note` on, contact unsaid) · `pause_practice` (paused, the kind and their word allow
  practice, `contact` is not `do_not_write`, and it is every third day of the span, `pause.practice_every`, but its last, the eve
  of the welcome; every day when they set `daily_message` to `on` with this pause or while it lasts, also after its dates changed) ·
  `nothing` (paused otherwise; past the ladder) · `comeback` (silence exactly day 7) · `practice`. On an agreed sitting
  day the practice row carries the **sitting offer** (the next line's `what`, no
  ids; without a theme when the line has none; with no line ahead, what the records say stands instead: the unit's end is
  still to be held, no plan of the next unit is in force, no unit plan yet, the intake not through); on PP-13's day the **scheduling question**; under a limit of one, a
  re-ask (PP-33). Each line starts with its kind word, so the box can tell a pause round from an ordinary one. The offer
  is reason enough for the message: on a day for which the type composes nothing it goes alone (`DayPlan.invites`). A
  `lighter` daily message sends only on a sitting day or when the provider says `content_due`.
- **`sitting_day(facts)`** (pure): agreed today (the weekday in `availability:sittings`, minus agreed moves away, plus
  moves onto today), a sitting today, the next line, the days missed in a row. A day is missed when its
  message invited to the sitting and none was held; a day whose message carried no invitation is never one, whatever
  the reason: the welcome, the comeback, a day held to its end by a talk, no message at all. The day claim keeps it
  (`invited`). Where no message can invite, the daily message being off or no hour agreed, every agreed day without a
  sitting is a missed one, so the coach does not lose sight of it. It opens nothing.
- **The return.** `return_entry(facts, contact) -> ReturnMark | None` is pure; `ReturnService.enter(...)` builds the
  facts, writes the mark create-only by its entry key (`brk-N`, `silence:<last active day>`, `sittings:<last sitting
  day>`, BP X13) and returns the line. It runs at three places: at run start of a run their own contact started, after
  the inbound contact is written; in the write service when a span's end is written by their word (the answer carries
  "return: days away 69 · return entry due"); and after a sitting opens past PP-2 following a sittings-only break.
  Below PP-2: a summary line and the type's comeback text; from PP-2: the entry, the return wait, `return_end`; past
  PP-7: a re-intake. Days away = since the last present day before the break, else the span's start (PP-44).

#### 5.4.7 The reminders gate, the contact limit, the run line

- **No reminder is made by code** (ruling 10). The coach makes a reminder they agree to through the existing notes agent
  with `about_this_project` (`src/agents/notes_agent.py:444-448`), as the kernel's common text asks; awaiting-answers
  check-ons carry the slug by code (`src/services/project_awaiting_answers_service.py:74-96`).
- **The gate** (hook 4) runs in `ExecuteReminderTask` after the idempotency and user checks and before `notify`
  (`src/services/execute_reminder_task.py:103-121`, `:136`), for a note whose `project_slug` names a coaching project.
  `ReminderGate.decide(note, now)` answers **hold** in two cases only:
  1. the project is archived or unbound (ruling 15): a closed project sends nothing, into any chat;
  2. the programme is paused or stopped and the note was created (`AgentNote.created_at`, `src/domain/agent_note.py:28`)
     before the current span's start: reminders made before the pause are held, those made during it (their own, or a
     check-on they agreed in the pause) fire (PP-43).
  A hold ends the fire silent (`mark_fire_delivered`; a one-time note deleted), logged. No mark is written, so a retry
  cannot double anything. A failed read lets the fire run, logged. No note kind and no origin field is needed (closing
  AR F10 and HR H3): the gate never asks who made a note.
- **The contact limit** counts only unprompted course messages, the daily message, never reminders (ruling 10), per
  client across all their coaching programmes (ruling 14), through `coaching_client_days` (§5.4.1 step 4).
- **The run line:** one structured `coaching.run` record per run on the existing logger (`json_fields`), with the
  agenda's kinds and "due since", the day plan's row, each gate decision and the tool's refused, flagged and corrected
  counts. It stays in Cloud Logging (ruling 18: no BigQuery sink until a real question older than 30 days goes
  unanswered); due kinds are pure functions over the immutable log, so a past day's agenda can be recomputed.

#### 5.4.8 The plan run (as built)

The map of the way, a unit's plan and the answers to a check's findings take minutes to think through and write, and used
to be made while the client waited for a reply. They are made after it, by a run of the coach's own.

- **What is due** (`plan_due.py`) is told from the values in force, never stored: the findings of the check in force, until
  a plan of the kind it checked comes into force after them; the map, while the programme is bound for `plan` and no
  programme plan came into force or went to its check since; a unit, while it is bound for `unit_plan` and none was opened
  since, or for `plan_check` over a frame's first plan with no unit in progress; a review, while it is bound for `review` with a
  `replan_trigger` open and no check's result awaited. A review with no trigger is the regular one and the chat's. Nothing is due in a pause or after an end.
- **Who asks** (`PlanRunQueue`, one `/worker` task `coaching_plan_run` a trigger): a run's end, when a plan was due at its
  start or it wrote `bound_for` or a `replan_trigger` (the task starts a minute later); the plan check, once its findings are written; the day
  task, for what the two lost. Nothing is asked for while the client has a sitting open: the turn that ends it asks.
- **The map waits for the reading of the last sitting** (`PlanRunQueue.held`; hook 10, §5.7). A map rests on what the assessment showed, and
  its last meeting is read only after its fold. While a sitting the type reads is still to be read, by the state of the records and
  never by a guessed time, the map is not made: the task ends, a chat is told what the plan waits for and plans nothing, and the end of the
  reading, good or given up, asks for the run. A sitting is waited for on its own client day and the next, so whatever dies, the next chat's end or the
  day task brings the map. The day's message waits once, as for any run. A unit's plan never waits, and with `COACHING_TALK_READ=off` nothing does.
  A type may have sittings read that no plan rests on, as Learning its ordinary lessons at `lessons`: nothing waits for these (`PlanAwaitsReading`).
- **One at a time.** A small document of its own beside the records, `coaching_current/_plan_run`, moved in a transaction,
  says `waiting`, `running`, `done` or `failed`. The first two lapse (5 and 10 minutes), so a run that died holds nothing.
  It is no field of the project's record, which an older revision would refuse, and no revision reads the collection whole.
- **The run** has an origin and a kind of its own (`background:coaching_plan`, `RunKind.PLANNING`) and is the project's own
  run on its own setting: the same tools and instructions, so it reads the chat's cached prefix. It sees the chat's summary
  whole. It is no contact, moves no sitting's state and may write what a chat writes, but for evidence (no words of the
  client's are in it). It opens no sitting, and while one is open the write service refuses a unit plan in force from it.
- **Nothing is posted** (`notify(post=False)`) and no turn is stored. What it noted is kept as a silent run's note is, so the
  next reply knows what was decided and what the client is to hear.
- **What came of it** is read from the records. Still due: the queue delivers again (three tries, each finishing what the
  last left); then the mark says `failed` over the record the need rests on, and the chat plans, as it does whenever no run
  is under way. A new binding or new findings are another need.
- **The client writes meanwhile.** The chat's summary drops the planning steps' lines and says that the plan is being made:
  plan nothing, answer no finding (the write is refused); with no unit in progress, recall and talk; with one, its lines go on while a check's
  findings are answered, and wait for a few minutes while anything else is planned, since that moves them. A message being
  answered holds the run back for up to four looks, 30 seconds apart.
- **Findings that come during a sitting** wait for its end: the check's own ask is refused while it is open, so answering
  them is no step at work in the chat's summary, one line says that a run does it, and the turn that closes the sitting asks
  for that run, also when they land while it is being answered. If the sitting is closed by code, or that run does not come or fails, they are the day task's or the next chat's.
- **The chat cannot start that work.** While a run is under way, or stands ready for the end of the sitting the chat began
  in, a call of the chat's that answers a finding, makes a plan or brings one into force, or closes a review is refused with a word
  that it is done after the reply (`plan_due.plan_work`). Talk of the plan, and what the client wants of it, is recorded as
  always. With no queue, or after that need's runs failed, nothing is refused.
- **The day's message** waits for the plan as it waits for a talk: with a run under way, no line ahead (or one that is being redrawn) and another hourly tick
  before the latest hour, the claim goes to `released`. For a run the day task itself asked for it waits once: when that one
  came to nothing by the next tick, another is asked for and the message goes out.
- **A changed goal.** When a reason the plan rests on is gone, the coach asks once what replaces it and by when. With the answer it writes the new goal or situation and
  binds the course for `review`, beside the trigger: that is the sign that the lines cannot wait, and no other is stored. The
  run reviews what the trigger names and redraws the lines still to run, and the map where it hangs on the same thing, so the
  next sitting is of what counts now. Told in a sitting, it waits for its end, and the review is no step at work in it. With
  no answer yet the trigger stands open, and while a line is ahead every chat's summary and the day's message say that one
  made for that reason alone is not opened, or named: the question comes first, a line that holds without the reason can
  be run, and when no such line is left the course is bound for `review` without an answer, so that the lines are redrawn for
  what still stands. Which trigger says that a reason is gone is the coach's to read; no record marks it.
- **Two writers of `bound_for`.** What the client's talk bound after the run started stands: the run's own binding is then
  refused, and a review asked for while a check's findings were answered is made by the next try. While a sitting is open
  the step `unit_plan` of the run binds nothing either: moved on without the plan that is refused, the lines would never be due again.
- **What the client is still to hear** (`still_to_tell.py`). The run's note ends with the next stored reply, so a day's message
  or a short talk would use it up. A chat's summary therefore says from the records that the programme plan came into force,
  that a unit was planned of which no sitting was held, or that a review changed something, and that no sitting was opened since:
  how long the way is, where the unit leads and what changes for them are told at the start of the next one. Whether it was
  told code cannot know: it ends with that sitting, or gives way to a newer plan; nothing is stored for it. The unit is not named while a
  plan waits for its check or the answers to it. What else that note held (a question to ask, an offer) goes with the note.
- **Open.** A hint that code places for this run is a card kind that names `RunKind.PLANNING`; none does yet.

#### 5.4.9 The text a closed sitting keeps (as built)

What the client needs after a sitting used to stand on the coach saying it before the goodbye, and was lost when the
sitting ended early. So it is written with the sitting, and code gives it. In Learning that is the task for the lesson's
call when nobody ended the lesson and the fold wrote it, together with the call's sheet; a task the coach gives itself
stands in its goodbye, since the learner may ring at once (`every_lesson_has_its_call.md`).

- **Kept with the sitting** (`kept_text`): the text, the record field it fills when it is given, and its state: `waiting`,
  `posting` (taken by a task), `left` (the coach's to give). The kernel does not know what the text is about.
- **Given by code** (`/worker` task `coaching_kept_text`), as written and with no model call, into the project's channel, once five
  minutes have passed since it was written and since the client's last message. The hour does not matter after a close the
  client was part of; a text written while they are away (`by_day`) goes out in the programme's hours alone.
- **Not given by code** once a later sitting was opened, in a break or after the end, or without a channel: it is `left`, and the
  coach sees it in the state of the course.
- **At most once.** It is taken in a transaction before it is posted. A post that breaks off leaves it `posting`, and the coach is told
  that nobody knows whether it arrived.
- **A turn of the talk.** The post is stored as a background turn, so an answer to it has its subject. Then the field is written as an
  addition of code's, and everything that reads the record sees it as given.

### 5.5 The extension points as code

Eight points (ruling 20: the concept's `texts` is folded into `steps` and `boxes`, whose entries already name their
texts; the kernel common text layer is chosen by the template flag `coaching: true`, not by a point).

#### 5.5.1 The descriptor and the registry

```python
@dataclass(frozen=True)
class TypeDescriptor:            # src/domain/coaching/descriptor.py; built by the type's domain package
    package: str                 # the package id, == template.yaml `type:`
    vocabulary: Vocabulary       # 1, data (coaching/vocabulary.yaml) joined with pure parsers
    steps: StepsSpec             # 2, pure (steps.py) + milestone predicates by name; each step names its text
    dues: DuesSpec               # 3, pure: due kinds, cards, return_sign
    boxes: Tuple[Box, ...]       # 4, data flags + pure sitting rules and compose; each box names its texts
    views: Views                 # 5, pure renderers, summary sections with budgets, feeds, page_by for gate pages
    policies: Mapping[str, Any]  # 6, a Python mapping of switch overrides, applied with dataclasses.replace
    pack: PackSpec               # 7, pure: parse(files), select(facts), part_reads, part_for(frame, facts, parts), copy points
                                 # 8, `services`: the I/O half, TypeServices, registered beside it (§5.5.8)
    hints_stay: bool = False     # not a point: the hints of a run stay in the talk until the fold (decisions/hints_stay_in_the_talk.md)
    writes_at_fold: bool = False # not a point: the fold may write to the records through the type's half (decisions/fold_writes_type_records.md)
    fold_sets: tuple[str, ...] = ()   # not a point: the attributes that half may set or add to (decisions/fold_puts_the_record_right.md)
    own_room: bool = False       # not a point: Smart sends the type's runs a short start prompt of their own (decisions/course_own_room.md)

class CoachingRegistry:          # src/domain/coaching/registry.py
    def entry(self, package: str) -> RegisteredType: ...     # descriptor + resolved Switches
    def is_coaching(self, package: str) -> bool: ...
    def problems(self) -> Tuple[str, ...]: ...              # startup validation (§5.5.10)
```

Data files are read by the host loader with the type package (`TypePackage` gains `coaching_files: Mapping[str, str]`
and `pack_files: Mapping[str, str]`, generic, `src/domain/project_packages.py:51-59`); a type's pure code parses them in
composition at startup. The factory's one argument is `TypeData` (`src/domain/coaching/type_data.py`): the `coaching/`
and `packs/` text by relative path and the host's YAML loader, so the domain reads no file and imports no parser; data
that does not parse refuses startup naming the type. **As built later (`../04_solution_strategy/decisions/coaching_packs_in_firestore.md`):** the main
service gives `TypeData.packs` the packs it read from Firestore; the folder's text is the upload command's. A predicate or rule that data names (`when: learning.level_certified_moved`) is a pure function
the descriptor exports under that name; startup refuses a name with no function.

#### 5.5.2 `vocabulary` (1)

`Vocabulary`: attributes (stored key, layer, key kind `single` · `parts` · `list` · `keyed: open`, parts, typed fields,
merge rule M1 · M2 · M3, `anchor_values`, standing scheme with the steps that open an epoch and those whose conclusion
overrides, concluders, `no_replan`, page, source: the store or a named type ledger), evidence kinds (typed fields,
allowed sources and modalities), plan fields (unit kinds, size unit, line fields), frame and setting values, sources
and origins with their `activity`/`presence` overrides, break kinds of its own (§5.4.5), list-entry id prefixes, and
**type facts** (name and type: flag, number, date, list of ids). A typed field may have bounds: a number's least and
greatest value, a text's greatest length; a write outside them is refused with the bounds in the answer. **Sources
(P16d, `evidence_sources.py`):** `modalities` holds for the client's turns, not for a file's quote; `sources_by` narrows a kind's
sources by a value of one of its fields (`{field: skill, speaking: [file_quote]}`), a value it does not name takes all the
kind's sources, and evidence that leaves the field out is refused.

#### 5.5.3 `steps` (2)

`StepsSpec`: type steps (id, what it is: a check kind, a sub-step inside a kernel step, or a decision after a check; its
text, a resource of the type; what it concludes; its role label; whether it takes the phase; how its result maps to
`check_progress` `gained` · `no_gain` · `not_counted`); the kernel milestones it turns off; its own milestones (id,
`when(facts)`, what is checked: the programme plan or a named unit plan, and the **checker input**: the type attributes
by key the checker gets beside the kernel's fixed input); a checker input for each kernel milestone it keeps;
`client_waits` (step, the evidence kind whose arrival ends it); the intake-complete fact. Validated at startup as the
one step list: no step, milestone or wait names an unknown attribute, kind or text. **Per step** (each kernel step
it runs and each of its own, d4.3): its `skill` (a system skill scoped to the type, or `common`), a type step's exit
write, and an optional `checklist` (attributes and keys, evidence kinds and keys with target counts, type facts, an open-keyed attribute asked for any entry),
§5.3.7.

#### 5.5.4 `dues` (3)

`DuesSpec`: due kinds (`DueKind(id, evaluate, ends_with, waits_for)`, the same protocol as the kernel's), ranked cards
(`CardKind(id, evaluate, card_file, fact, runs)`, registered into the host's open code-signal card registry, `code_signal.py`), and
`return_sign(facts) -> bool` for PP-4's band. They read only `Facts`, the type facts by declared name.

**As built, the cards.** `evaluate` gives nothing, one `RankedCard(kind, card_file, fields, subject)` or several; `fact`
is the kind's sentence, filled from `fields`; `runs` are the kinds of run it is counted in (the chat when none is named).
Hook 1 evaluates them on the facts of the run and hands them over in `RunStart.cards`; one that fails or is late never
stops a run. The day's message has its event as its one ranked piece (`InputShape.DAY_TASK`), so a card can come to it
by the same ranking and placement, and its tool results are not ranked. Learning declares 35; the table in its
`cards.py` says of each when it begins, how long it stands and when it is over. `RankedCard.since` is the day the fact
began: of many pending kinds hook 1 hands over the six whose facts began last. A word keeps failing
while it fails now: the misses its rule needs lie among its last ten answers and one among its last two; those missed
last come first. The card of the daily words does not come on the smaller day, whose last rounds went unanswered.

#### 5.5.5 `boxes` (4) and `views` (5)

`Box(id, texts, held, slice, evidence_kinds, makes_sittings, activity, presence, origins, closers, record_fields, rule,
compose, named, plan)`; `plan` (`Planned(word, unplanned)`): its sittings open with a plan (§5.3.2), with the type's own
word for a sitting and the origins whose sittings code opens; none: nothing is asked and nothing shown; `held`: an open sitting of the box carries an anchor line naming its text (§5.3.7); `closers`: the type's own
values of a sitting's `closed_by`, beside the kernel's (`day_end`, `pause`). The sitting rule:
`opens_on` (the openers the type's services raise, each with its origin), `judge(view) -> Verdict(outcome, record,
flags)` and `advance(view, verdict) -> line or None`, over the `SittingView` of §5.3.2, and `takes(line_fields, evidence)
-> bool`, whether a closed sitting's line keeps an evidence from a later sitting of the day (by default everything;
under the kernel's rule of a line: what names an id of the line, or none). `compose(facts, row) -> lines` writes
the content of the practice rows (the ladder's "smaller" and a span's practice included); `named` says what a plan line
of the box names, which evidence answers it and where an id is looked up (§5.3.4, "What a line names"), and, when the type wants them, `open_points` (`OpenPoints(rests_on, checks,
check_keys)`, §5.3.4) and `own_ledger(id) -> bool`, which ids a type answers in a ledger of its own: a sitting's plan may
work on them (`known`, §5.3.2), the kernel asks for no answer to them and calls none of them unanswered, and the type's
own section says how they went. `other_names` are the fields in which evidence names something no line does; an answer that
fills neither those nor the fields that name a line's things is written, and told that it counts toward nothing. `known`
(as built: a `KnownMark(attribute, values, of, reads)`, `known_marks.py`; `reads` names the single values `of` is given) says by which values of an attribute of open keys the
coach calls a thing known, and which evidence is of the thing a key names. The answer to a write of one names what went
wrong with the thing since the key was last judged (a value that a correction replaces is no judgement), by the evidence's own rule of success: how many records, the newest
three with their day and the client's words. It is told and never a refusal, since only the coach can weigh a wrong answer
against a right one; a read that fails costs the telling alone. Nothing goes back further than the summary's look-back.

**As built: the kernel's rule of a line** (`line_rule.py`). When a sitting may end as `done` is one question for every
type whose lines name things, so the kernel answers it and a type only declares (`LineRule`, over the box's `named`):
its openers, the closers that themselves say that the line was run (Learning: none), what counts for a line that names
nothing, and, when a sitting of a line owes something more, the record field and the value that say so (`owes`). The
kernel writes that value with the first write of every new sitting of a line, however it was opened, never for a trial;
what is covered and still owes is `partial` with no flag. The need looks at the sitting's own record, and a record
without the field owes nothing. A sitting is `done` on the coach's own word that the line was run (`ran: yes`) and an
answer to everything the line names, in this sitting or an earlier one that counts (§5.3.4, "What counts as answered"),
at least one of them in this one. "Not done" is an answer, so failing never holds a line; a thing with no answer leaves
the sitting `partial`, and closing is never refused. A sitting that ends short keeps why it stopped when the coach says
it: `stopped` (`too_much` · `stuck` · `outside`), `stopped_words`, or both; the day's end and a pause give no reason.
The rule brings its record fields itself. `Box.by_code` names the record fields that say nothing of the client: no sign
that a sitting was held, left out of the kernel's summary, on a page only while still owed. The toy and Learning run on
it (`lesson_rule.py` holds what Learning declares, §5.6.2).

`Views`: page renderers under `client/` (`render(facts, extra)`, `extra` what the page declares it `reads`, §5.3.3), the summary's type sections with their byte budgets and where each stands (§5.3.4), `state` (what they read in a chat beside the facts, by the same rules as a page's reads), `page_by` (the field gate
pages are split by), client artefacts (files they keep), and **feeds**: named renders a host consumer pulls through
hook 6 (Learning: the voice call config).

**As built: a type's reference text is a page** like any other, with its reads declared; there is no seam of its own for
it. Where the ids a plan names are looked up is on the box, with the pages the summary names (`NamedThings.pages`).

#### 5.5.6 `policies` (6) and the texts

The kernel's switches are fields of a frozen `Switches` dataclass with their defaults (`src/domain/coaching/switches.py`),
each marked `reader: code` or `reader: text`. A type's overrides are a Python mapping in its domain package
(`POLICY_OVERRIDES`), applied once at startup with `dataclasses.replace`, which refuses an unknown name by itself; its
own switches are fields of its own frozen dataclass. There is no `policies.yaml` and no placeholder pass (ruling 20).
A text names a policy by its id in plain words ("the review rhythm, `review.due`"); the summary's **policies in force**
section carries the current values of every `reader: text` switch. A text may also hold a number itself when a test
ties it to the value the code works by, so the two cannot drift apart; no switch is `reader: text` today. A limit the
write tool holds a field to is said by the tool, in its declaration, not by a text.

**Texts:** one kernel common text, `src/skills/projects/coaching/SKILL.md`, composed as a third layer between the type's
`SKILL.md` and the host's `src/skills/projects/common/SKILL.md` for every type whose template says `coaching: true`;
types add, never replace. **As built (P17):** `ProjectPackages.skill_text` and `type_skill_text` (the playbook pilot's
path) carry it for a coaching type that is registered, and for no other, so it changes no project before the switch. The
step texts leave to it what they share. Step and box texts are the type's resources
(`src/skills/projects/types/<package>/resources/*.md`) and box skills, served by `use_skill`/`open_file` like any skill
file. System skills reach coaching types by the `coaching` class in the host's skill filter (`project_types:
[coaching]`), never by type names. A moment card written for one type carries that type in its file name
(`_for_learning`); a card meant for every coaching type would need the class in the moment filter, which is not built.

#### 5.5.7 `pack` (7)

`PackSpec` (over the packs read from Firestore at start; `packs/<code>/` is what an upload parses): `select(facts)` with `select_by`, the attributes it reads,
`copy(code)`, what a copy of that pack holds now (`PackContent`: its version and its records by part), `part_for(frame,
facts, parts)` over the parts of the programme's own copy that `part_reads(frame, facts, held)` names (P16e: read by the
plan check's task alone), `plan_count` (as built: a `PlanCount`, what code counts of a programme plan at **every** write of
it, over the parts and the keyed attributes it names; told in the answer, never a refusal, and a read that fails costs the
count alone. The mended plan is checked by nobody, and a count at the write reaches it where a second paid check would have
to be bounded), the copy points (PP-39: at `start` and at a frame's first plan, `pack_copy` by part), and `parts`, the ids of
those parts as shapes with their variables in angle brackets (`cando-<half>`): a part id is a document's name, so it
holds no `/`. **When (P16b, `pack_copies.py`):** `start` is the write of a `select_by` attribute that first makes
`select` name a pack while the programme has no copy, so a language told late is copied then; `frame` is version 1 of a
frame's programme plan. The copy is written in that write's own transaction with every part it names. **Evidence** of a
kind that declares `pack_version` gets it from the copy that serves the frame in force, else the newest one; with no
copy it is stored without it, never refused. The pack's can-do lists land before the switch (ruling 20,
the pack session runs in parallel), so no copy-upgrade step is designed.

#### 5.5.8 `services` (8) and the fact provider's contract

`TypeServices` (protocols in `src/domain/coaching/extension/services.py`, implemented in the type's services package,
built by `services(deps)` in composition with the host ports it needs):
- `handlers(run) -> Mapping[str, Handler]`: the handlers of the type's tools, bound to one run (owner, slug, time zone,
  run origin, **the turn's modality and the inbox-voice mark**, ruling 16); writing only the type's own ledgers; their
  openers call the injected `SittingInterface`. The **declarations** are built by the type's infrastructure
  `tools(services, project)` from the project's type and template only, so they are one list per generation (ruling 23,
  AR F11);
- `fact_names`: the type facts the provider may return, compared with the vocabulary at startup (§5.5.10);
- `facts(programme, kernel_facts, day) -> TypeFacts`, `programme` the user and the project's slug (`ProgrammeRef`,
  P16d: the services are one object for every programme): the fact provider. **Contract:** called once per run by the fixed reader,
  after the kernel's facts and before any due kind or the day plan; inputs only the kernel's facts and the type's own
  ledgers through its own port; outputs `content_due` (flag), `smaller` (item ids for the ladder), `typed` (only the
  names declared in the vocabulary, each of its declared type), `ledgers` (the ledgers it read whole for them, so a chat
  reads none twice); pure for the same inputs and day; a failure renders
  "dues not computed"; startup and a runtime check refuse an undeclared name. The kernel reads only `content_due` and
  `smaller`;
- `ledger_names`, `ledger(programme, name, limit)`: the type's own ledgers a page may read (P16d);
- `after_write(programme, kinds, written)`: called by the write service after the write commits, outside its transaction but
  **awaited inside the tool call** (never a background task: Cloud Run throttles CPU once the response is sent; a test
  pins it, AR F28), for the kinds the type subscribed to; it may call host ports and its ledgers, never the kernel tool,
  so it cannot loop; a failure is logged and the write stands; `settle` replays it, so a lost call lags at most a day;
- `on_created(project)`, `on_closed(project)`, `on_reopened(project)`, and `feed(project, name)`: the type's parts of
  hooks 5 and 6.

#### 5.5.9 Deferred, with their slots

The restriction (D5): the step id `restriction` reserved in the step list, an ordering above PP-15, a due family
"restriction exit", a wait row, I13, the word reserved, and the typed pain evidence a fitness type would already store.
The fitness-only break-kind fields (`check_ons`, `ends_on: clearance`, `return: replan_first`) with their readers
(ruling 18). Measures and a series index on evidence; `observed_on`; the calendar pointer, `skipped` and code-opened
records for agreed days that passed; a per-belief epoch; an outside import port; the as-of view; the erase script;
code-made reminders. Each returns additively, with no stored shape changed.

#### 5.5.10 Startup validation

`validation.py` returns every problem; composition refuses to start on any (the pattern of `load_project_packages`):
every attribute's page exists; every `ends_with` names a known attribute or kind; every step's and box's text exists; every step's skill is in the catalog for the type; every checklist item names a
declared attribute, key, evidence kind or type fact;
every stored kind carries the package id; every client wait and milestone names known kinds and attributes; every type
fact the provider may return is declared; every named predicate has a function; every box origin is registered; no
type name collides with a kernel name in its namespace; a type's own break kinds carry its prefix (the kernel's two are
taken by default and never re-declared, HR L2); no closer is the kernel's or named twice; a pack that is copied names
its parts; `sources_by` names an enumeration of its kind, its values and sources the kind takes; a page's reads are
declared things, a window at most the facts' look-back, and a ledger is one the services name (P16d). An unknown policy override fails at `dataclasses.replace`. **As built (P16a):** the skills and texts a type
may name are computed by the host, from the shipped system skills scoped to the type or to every coaching type, so the
check is no self-check; a step's or a box's text is always such a skill, since `use_skill` serves nothing else.
A type's packs are checked before that, each by itself: a bad one is left out or gives way to an earlier version, and only
a declared language with none refuses the start (`../04_solution_strategy/decisions/coaching_packs_in_firestore.md`). The
facts' check runs when the kernel's hooks are built, over the services handed to them, with a check that `after_write`
subscribes to known attributes.

### 5.6 Learning as a type package

#### 5.6.1 Its modules

| Module | Holds | From today's |
|---|---|---|
| `src/domain/coaching_types/learning/descriptor.py` | `descriptor(data)`: the eight points; `POLICY_OVERRIDES` (empty: every kernel switch has the value a course needs); from P22 Learning's own switches (`learning.cell_met_share` 0.6, `learning.assume_below_placed` on), read first at a level change | new |
| `…/vocabulary.py`, data in `coaching/vocabulary.yaml` | `learning:level` (parts, one per skill, `pre_A1` to `beyond` by the half-levels `A0` to `C2+`, of which a pack has some (§5.6.4); standing `provisional` · `confirmed` · `measured`, concluded by the early check, the skill check and the level change alone; D10's override), `learning:level_certified` (`level` A1 to C2, `status` `done` · `not_done`; not the frame), `learning:stage` (the host's four mode names), `learning:item_label` (`keyed: open`, `<item>:<skill>`; a value, a next check, a check, an excuse, none required; `in_part`: right in their own words, a main corner not seen yet, which `check` names; `said_right`: right by themselves with all main corners in a call, of speaking alone, the counterpart of `known_paper`), `learning:can_do` (`keyed: open`), `learning:homework` (parts `load`, `rules`), `learning:return_pace`, `learning:language` (a held pack's code or `other`, with `name`, which may not be a held language's; the codes of `vocabulary.yaml` and those of the other packs held; startup refuses a declared code with no pack), `learning:first_language` (`uk`, `ru` or `other`, with `name`; set at intake), `learning:lesson_length` (minutes, 10 to 240: the 40-hour clock counts lessons by it); the four skills (no mediation skill); evidence kinds `learning:sample`, `learning:verdict`, `learning:can_do_attempt` (`skill`, `help`, `prompt`), `learning:task_step`, `learning:check_task` (numeric scores), each naming a pack id with a code-filled `pack_version` (P16b), `learning:error` (`item`, `skill`, and `mistake`, the id of the pack's typical mistake it is a case of, checked against the pack, so that one that returns can be followed), `learning:homework_done`, `learning:call_result`, `learning:call_task` (`outcome`: how the task of a plan line went in a call), `learning:call_unread` (code's mark that a sent call's review failed for good); the sources per skill (writing and placement `turn` typed only, speaking `file_quote` only) by P16d's `sources_by`; a line's `items`, `can_dos`, `check_tasks`, `call_gives` (and `call`, `practice`, `talk`, `pace`, kept for the plans that hold them); frames A1 to C2, none past the last level of the course's own pack (`value_rule.py`), A0 being the first part of A1; settings `book_led` · `mixed` · `task_led`; unit kinds `book` · `task`; origin `learning:sent_call` (presence no; no longer written, declared for the records that have it); the kernel's two break kinds by default; type facts `content_due`, `words_due`, `word_ids_due`, `words_stuck`, `intake_complete` (P16e). `learning:gain` joins with the skill check (P22) | new |
| `…/steps.py` | `learning:early_check` (EC, maps to `not_counted`), `learning:skill_check` (S9, concluding the current and the next half-level's can-dos), `learning:level_check` (LC, `not_counted`), `learning:level_change` (D10, four routes; a cell met by `learning.cell_met_share`), `learning:homework_load` (a sub-step of `unit_plan`); milestones `learning:next_level` (a full level certified: the programme plan) and `learning:re_aim` (a half-level change of one skill: the unit plan); one checker input for these and the kernel's four (goals, events, situations, span, rhythm, availability, agreed dates, time outside, the lesson's length, the homework, the pace after a break, interests, material, wishes, levels, labels, can-dos); client waits (`intake`, `learning:sample`) and (`learning:level_change`, `learning:call_result`); each step's skill and exit write, the checklists of `start` and `intake` (§5.3.7) | new |
| `…/dues.py` | EC due (placement + 14 days, time exit + 28), skill check (40 h `conv`, 12-week cap), level check, level change pending, homework load (PP-30); the leech card; `return_sign` (an item not yet due at the return failed since the mark) | new; the leech from `word_leech.py`, `learning_signal_finders.py` |
| `…/boxes.py` | the three boxes; the lesson's own record fields (`words`, `phrases`, `homework`, `asked_once`, `call_sheet` and `call`, the last by code alone; the rest are the kernel's rule's: `items`, `can_dos`, `check_tasks`, `ran`, `stopped`, `stopped_words`, `next_line`), its closers `sheet`, `tutor` and `fold` (a lesson nobody ended, closed at the quiet fold), and its plan (`Planned("lesson", unplanned=("fallback", "learning:sent_call"), turns=True)`); `lesson_rule.py`: the declarations the kernel's rule runs on (start slip; phrase add and sheet as fallback openers, origin `fallback`; `owes` its call (`("call", "owed")`); the phrase sheet closes a lesson and says nothing of the line; what a line that names nothing needs), what a line names and what answers it, and the open points with what a can-do rests on; the sent-call box (activity yes, presence no); the daily practice box (activity yes, presence no; `compose` over words due, PP-8's practice, the ladder's "smaller" = 15 most overdue) | new; the three-phrase shape from `lang-lesson` |
| `…/views.py`, `strands.py`, `level_count.py` (as built: what an intake's tasks add up to), `pages.py`, `word_lists.py`, `practice.py` | pages `levels.md`, `words.md`, `programme-items/<part>.md`, `check-<skill>.md` (P20), `can-dos.md`; summary sections; the learner's three lists; the daily practice's content; the call config feed; the phrase sheet | `phrase_sheet.py`, `tutor_call_block.py` |
| `…/pack.py`, `pack_parse.py`, `pack_use.py`, `map_count.py` (as built: what a map leaves out and the new points beside its lessons, `plan_count`) | `parse(files)` of `packs/<code>/` (§5.6.4), `select(facts)` by `learning:language`, `part_for` (the current and next half-level per skill, of those the course's copy has; the `uk_ru` layer by `learning:first_language`), the copy diff (`assumed` labels) | `course_pack.py`, the parse part of `course_map.py` |
| `…/item_clock.py` | the clock's rule as one table: the ladder of `word_schedule.py` (`STEP_DAYS` 1, 4, 10, 25, 60, 150) with the corrected-phrase hold, as functions (P16e: no `ItemClock` protocol while the ladder is the one implementation); beside it `…/ledger_rules.py` (from P5b2): the words line's fields, code fields, a new line's values and the clock check, named by `template.yaml`'s `rules: words` and resolved by the template loader (§6.2 row 11) | `word_schedule.py`, `project_template.py`'s WORDS rows |
| `…/learner_record_write.py`, `…/topic_map.py` | the words ledger's pure rules (code-owned fields, word origin, the lesson cap outside a course) and the topic blocks | the same files (moved in P6, after P5b1's and P5b2's cuts) |
| `…/tutor_lesson_opening.py`, `…/tutor_call_review_texts.py`, `…/voice_lesson_note.py`, `…/lesson_call.py` | the call opening (task and line), the review header, the lesson note; each its own module, since the relay reads one of them and must not grow by the rest | the same files (moved in P6) |
| `…/typical_mistakes.py` | the page `typical-mistakes.md`: the mistakes usual for the learner's first language up to their level (the higher of writing and speaking, else the frame, else A1), from the first-language layer of the programme's own pack copy, grouped by how to correct them, each with its id; what shows only in speech and records that only sum up others are left out by the records' own fields. The fold gets its text before the places to look (hook 8) | new |
| `src/services/coaching_types/learning/words_ledger_service.py` | `words.md` and `topics.md` through `WorkspaceStorePort`; the `learner_record` ops (word add and result, park, drop, reset, block add and update, `due_today`, `topic_map`, `send_sheet`) and the lesson ops (`lesson open line=<line|trial>`, `lesson close line_ran=…`) | the learner cases of `WorkspaceService` (`:1085-1176`, `:1291`, `:1322-1378`) |
| `…/fact_provider.py`, `type_services.py` | `content_due` = words due today; `smaller`; typed facts; the words ledger's rows; `after_write` of `unit_plan` | new |
| `…/call_review_task.py`, `…/call_handoff_service.py`, `…/tutor_binding_service.py`, `…/call_service.py`, `…/lesson_call_item_type.py` | the voice tutor's flow, unchanged in value except the call-day write (P5a); the call review opens the day's lesson sitting through the sitting interface (P16) | `tutor_*`, `lesson_call_item_type.py` |
| the kernel's `src/services/coaching/mode_mirror.py`, called by `type_services.py` (P16e) | `after_write(unit_plan)`: when a unit plan comes into force, the stage it was planned at is written as a `Project.modes` entry, and `coaching_current/_mirror` records it | new |
| `src/infrastructure/coaching_types/learning/{learner_tool,tutor_tools,tools}.py` | the declarations and handler adapters; `tools(services, project)` | `project_catalogue_tools.py` (learner part) |

#### 5.6.2 Its services and tools, in short

- **Words and the item clock.** Words stay in `words.md` (PP-38). Their clock fields are written only by code:
  Learning's tool records results; a text write to the ledger is refused (template flag `writer: tool`, generic, P4);
  the fold may add a word or edit its own fields, as today, but never a clock field, and a word it adds gets its clock
  from the words ledger's rules (§6.2 row 11), so the fold's word tests stay as they are (the N4 ruling). The words
  line's format lives on the type's side, in Learning's `ledger_rules.py`, which `template.yaml` names and the
  template loader resolves (the coordinator's ruling on d4's open point). FSRS later replaces the ladder behind
  `item_clock.py` and changes that format in Learning's files only: no kernel change and no host row.
- **Spoken turns give no word results** (ruling 16, HR M5): the word-result op of `learner_record` refuses a turn whose
  modality is spoken unless it carries the inbox-voice mark (a kept call's account), with a `Tool note:` saying the
  transcript is a request, not evidence; Learning's summary section says so on a spoken turn. Today's rule
  (`src/agents/core/smart_response_agent.py:855-863`) moves here whole; a Learning test pins it.
- **The lesson start slip** is an op of Learning's tool: `learner_record {"op":"lesson","action":"open","line":"u1:l5"}`
  → the sitting interface's `open(box=learning:lesson, origin=chat|intake, line)`; idempotent while the record is open
  for the same line; refused for another line while one is open, and while the status is not active. The close is
  `{"op":"lesson","action":"close","line_ran":"yes|cut_short"}` or the lesson sheet (`send_sheet` scope lesson, which
  closes it and says nothing of the line). **As built (P16f):** two more actions, `record` (answers into the lesson,
  judged again when it is closed already) and `report` (a lesson told of later, for its `day`); every action takes
  `evidence`, written before anything else of the call; what a line needs adds up over its partial lessons; a report
  that names its line is of that line alone (the day's lesson of it, or a new record beside the day's others), a record
  or a close that names another line than the open one is refused with its answers kept, and a past day's report asks
  for the line once a later lesson or a new plan may have moved the course; the op is in the tool's declaration only
  while Learning is registered. The table of every action in every state is `lesson_desk.py`'s docstring, the close's is
  `line_rule.py`'s. Learning's E9 content is the sitting record's `record`: items, can-dos and check tasks answered, the
  words the lesson added (read after the close commits), the task as given, the call's sheet and whether the call is in.
  **The end (as built):** a close, or a report that writes today's lesson whole, comes back once in a run when it lacks
  the reason the line stopped, answers of what was worked on, the task for the call (`homework`, as the goodbye gives
  it) or the call's sheet written anew; the next is taken as it comes. Its answer says whether the lesson counts with the
  call alone, and the goodbye promises no more; the fold is told the same before it writes the task. A lesson the learner left without a goodbye is
  ended by the fold that comes once they are quiet, as cut short and in the same way (`fold_end.py`).
- **A lesson on the kernel's rule, plan, state and open points (as built).** Learning declares all four and reckons none:
  - *The line is done* on the tutor's word and an answer to everything it names, can-dos and check tasks as well as
    items, over every evening on that line, whichever version of the unit's plan they ran (§5.5.5). A cut-short lesson
    says why with `stopped` and `stopped_words`.
  - *The plan* goes with `open`, in `lesson_plan`: the kernel's piece (`plan_schema("lesson")`), so there is no second way
    to open. An opening without one, or without the call's sheet, is refused, with what to send. A lesson that code opens for a phrase or a sheet, and
    one a call's review leaves, has none; an open one takes the plan sent with any later action, which is also how a plan
    is changed. A part may name what the packs teach, spelling rules too, and the learner's own words (`known`). A close
    refused after its change of the plan was kept says both.
  - *The way on from a line* one of whose things nobody reached is `next_line` at a close, naming the line that follows
    too, or a new version of the unit's plan. `leave_out` changes the lesson's plan alone.
  - *A can-do and a check task* of an open lesson's plan are shown under the message with what they ask for, in the
    pack's words, once each and only while a part that names them is not finished (`strands.Tasks`): the plan carries bare
    ids, and an answer is judged by what the task asks. The words come from the pack the process holds, no read is added.
  - *A word* (`W12`) is answered in `words.md` and never in the evidence, so it is declared `own_ledger`, and Learning's
    section `lesson` says how it went.
  - *An error that names neither an item nor a typical mistake* is kept and counts against nothing; the answer to its write
    says so (`other_names`: `mistake`). One that names the mistake alone is followed by it and is no miss of the item the
    mistake belongs to: the tutor leaves the item out on purpose on a point taught that evening.
  - *Called known* (`known`, §5.5.5) is a label `known_paper`, `said_right` or `known_use` of one skill. Against it stand a wrong verdict and an
    error that names the item, and an error that names a typical mistake of it, in that skill or in none named. The last is
    no miss of the item for the lesson's line; at the label it is told, since a mistake written down without the item is
    the one a label written from memory leaves out.
  - *Open points* rest on the pack's own `uses`: the items a can-do needs. The packs do not say what an item or a check
    task rests on, so nothing is declared for them. The day an item is checked again stands in `learning:item_label`,
    one a skill.
  - *Two scales, kept apart*: `alone`, `with_help` and `not_done` of `sitting_state` are the tutor's word on a part of the
    plan; `help` of an evidence is about one attempt.
  - *No cap in a course*: how much is new is the plan's to say, so the refusal of a fourth new phrase of a block a day and
    its `asked_for_more` hold only for a Learning project without a course, as before.
- **The task of an intake's call** is the coach's: one text in steps (`call_steps`, written by the op `lesson` in a
  meeting of the intake, form in `coach-call-brief`), kept on the meeting's record. The call plays the one written last
  in the intake, and only with none the fixed tasks of the code. A measuring call says a question again in simpler
  words and never translates it. Before each scene of the intake's call Lelik tells the learner their side of it whole,
  and the review holds no fact against them that he left out.
- **A sent call is read whole before its review** (the task `coaching_call_read`, on unless `COACHING_TALK_READ` is
  off): a model (at the first try on `BACKGROUND_EXECUTION`, later on the project's own setting) marks every answer of the learner's, code writes `learning:not_followed`
  for each one not followed, and the review gets the marks as one reader's opinion. A failed reading lets the review go
  without them and is tried again by itself. A call of the intake is read at the same time for what it shows of each form and
  phrase of the pack: verdicts and labels in speaking, by the rules of the reading of §5.7 (hook 10), so the map holds them before
  the review can end the intake. After the review of a lesson's call the labels in speaking that are there are counted
  anew from its verdicts.
- **The call review** reads the kept call file's task part; the call carries the key of its lesson and the sheet it
  opened with. The review writes verdicts, samples and errors with quotes through the kernel tool, and brings the call
  in when what it was for came up: the open lesson is fed, a closed one is judged again (`amend`), whatever the day.
  Else the lesson goes on owing it, and the review may write a smaller sheet for what is missing. A call of no lesson
  leaves evidence only. A review that fails is tried a bounded number of times and writes no judgement twice; when those
  fail code leaves `learning:call_unread` and tries again by itself for about a day (`call_tries.py`), as does a call
  the learner sends again; until it is read, every run that speaks to the learner is told so, and the plan line the call
  was held for says that its call is not judged yet. How the task went is the call's own record (`learning:call_task`),
  and until a lesson has taken it up the summary names what the last call left: its task, what went wrong and the
  phrases missed, by their ids, and how fast the voice partner spoke when it was not as asked (`learning:call_pace`,
  code's); what happened in the call's scene, which the review writes into a sample's `note`, stands until the next
  call. A call whose sheet or task is a measure (the intake's sample, a line's check tasks, the unit's final task after
  its last line) is judged by the scale the chat uses for it.
- **How the voice partner talks in a call** stands on its sheet: `manner`, in words, and `pace` (`very_slow`, `slow`,
  `unhurried`, `natural`). The coach writes both (`coach-call-brief`), the pace from a table by level that is where one
  starts; code fills in what is missing (`call_talk.py`: a pace the learner asked for in a call, else the table's, else
  the stage's), so no call of a course is without them. The block names both, and `Feed.pace` carries the pace to the
  call setup.
- **Every lesson of a plan line has its call** (as built; `every_lesson_has_its_call.md`). The coach opens a lesson with
  a sheet for the call (`call_sheet`: what it is for, the situation, what to look for, what may be taught, a passage to
  understand by ear, how he talks) and writes it anew at the close from what was met. The call is the lesson's homework
  and the lesson is `done` only with it; a debt blocks nothing. Once the call is in no other homework is given, asked for
  or posted. One sheet waits: the latest lesson's while it owes its call, else that of the latest earlier lesson that
  does, else the last situation is played once more as practice; a call broken off goes on with its own. Unit plans write no scenes: a line says at most in
  `call_gives` what its call is to show. The trial, the intake's sample and the unit's final task owe nothing.
- **The voice call config** stays built in the main service, as today (ruling 3): the call setup asks hook 6's feed
  for the call block (with the exact listening text of a listening check, pack point 7), the opening and the learnt
  phrases, and puts the call-local tools' declarations and data into the call config in the neutral `CallLocalTool`
  shape (P2, §6.6). The relay (`relay_main.py:206`, `:241`) never meets the
  kernel or Learning: `VoiceSessionService` answers the two kinds of call-local tool from the config (§6.6).
- **The tutor binding** stays one pointer on the user record (`UserProfile.tutor_project`, typed by the neutral
  `VoiceBinding`); `on_closed` clears it.
- **The stage mirror** (HR M12): `learning:stage` lives in the store, set by D10 on its markers, and is in force from
  the next unit planned (d9 L5); the mirror writes the host mode when that unit plan comes into force, through the
  ordinary mode writer, and records the write in `coaching_current/_mirror`. A Learning project is still created with
  a mode (`src/services/project_command_service.py:707-709`, `:741`): that first entry is the initial mirror.
  **As built (P18):** it may be created without one, and the mirror writes the first: the specialist would otherwise ask
  the learner for a stage the intake finds out, or bind the course to a guess. A mode typed in `$project` is still
  taken. The fold
  and `$project mode` refuse to change the mode of a project whose template says `mode_owner: coaching` (a template
  flag, P4), so no stored field marks the entry. **As built:** a course's project may have no mode before its first unit, so
  a call held then takes the stage from the course itself, as soon as it is recorded; while a unit runs it takes the mode.

#### 5.6.3 The boxes and their texts

| Box | Text | What changes from the PoC |
|---|---|---|
| lesson | `coach-lesson/SKILL.md` (P17; it replaces `lang-lesson`, deleted with the switch's texts) | the start slip; work on the summary's next line; observations in the order code counts them; the close (sheet or one op); a pause mid-lesson closes it; no sessions, no seven-day close, no journal row, no course words; PP-45 for a non-phrase line; after a break, the break's effect first |
| sent call | `lang-call-review/SKILL.md`, token `VOICE_PERSONA_LESSON` | verdicts, samples and errors with quotes; Lelik's conduct as a note; wishes as `how_coached` entries; the task part; PP-21 as amended; one persona for every language, which the call's block names (it was to be one per language) |
| daily practice | `lang-word-review/SKILL.md` | how a word is asked and its first answer judged; the row kinds (`Practice, no words due` with PP-50, `Pause practice`, `Sitting offer`, `Scheduling question`) are explained by the day's event, and that voice answers give no results by the note on a spoken turn |
| comeback | none: `lang-comeback` is deleted with the switch's texts, since no box, row or card calls it | the day plan's comeback and welcome rows, the hints on a learner who is back, `coach-lesson` (less at once when much is due) and, after about four weeks, `coach-pause-return` with `learning:return_pace` |
| talks with people of the place | `lang-local-contacts/SKILL.md`, rewritten for the record | `situations` and `events` with their `outcome`, `requests`; no weekly count unless the learner wants one |
| step texts | `coach-{intake,unit-map,unit-plan,unit-end,plan-check,review,block-check,pause-return}` (the draft's ninth, `control`, is the kernel's common text) | written from the concept's contracts at the build, the PoC's drafts as input, the concept winning; policies named by id, values from the summary; **shipped as system skills scoped to the type** (`project_types: [learning]`) and marked `programme: true`, so none is listed before the type is registered, each written to stand alone, since the anchor line may send the coach to read it fresh mid-step (§5.3.7) |
| moment cards | `playbook_moments/*_for_learning.md` (the contour is in the file name, `src/domain/moment_index.py:10-18`) | `project-opened`, `lesson-open`, `after-fold`, `back-after-pause`, `target-stuck` deleted (§6.3), and the general `project-opened`, `owner-returns`, `worker-result` and `after-fold` are silenced in a course (`MOMENT_EVENT_OVERRIDES`); the five cards on the learner's message replaced by the tutors' hints in four lists, which name no file, tool or skill (`decisions/learning_cards_one_cut_by_title.md`); the leech card is rewritten with the cards raised by facts (P19) |

#### 5.6.4 The pack: its records, its ids, and the pack session's nine points

The Spanish pack (`pack_es/`, written by the pack session, alek-ops) is content; its line format is neutral and the
RFC fixes the final shape (pack point 9). **The live pack stays markdown, one record per line**, because a diff
reviews it and today's item parser already reads the line (`src/domain/course_map.py:49`). YAML is used only for the
manifest. **As built later:** the bot reads the packs from Firestore, where the upload command puts what it parsed of such a
folder (`../04_solution_strategy/decisions/coaching_packs_in_firestore.md`); what "startup refuses" below is refused at the upload. A course reads the records its copy stores (below), never the files, so the files' prose reaches no turn.

| File in `src/skills/projects/types/learning/packs/<code>/` | Holds | Line shape |
|---|---|---|
| `pack.yaml` | `code`, `version` (one integer for the whole pack, raised on every change), `names` (for `select`), `layers` (first-language layers: `uk_ru: {languages: [uk, ru], file: l1/uk_ru.md}`) | YAML |
| `course_map.md` | the grammar (G), sound (S produce, H recognise) and phrase-block (F) items with their full lines, in the half-level order | `- G30 · <text> · <field>: <value> · …` (today's) |
| `levels/<half>.md`, of `a0,a1,a1plus,a2,a2plus,b1,b1plus,b2,b2plus,c1,c2,c2plus` those the pack teaches at | per half-level: can-dos per skill (§1), placements of items by id (§2, §3, §8), checklists (functions, areas, notions, spelling, genres), the order inside the level | CD: `- CD012 · <plain words> · skill: speaking · half: A1 · cells: FG5.A1 · genres: TG001 · prompts: p1 …; p2 … · uses: F14, G03 · life: everyday · source: …`; placement: `- G30 · <short name>`; checklist: `- FN001: …` (a colon, never ` · `) |
| `registers.md` | function groups and cells (FG), functions (FN), areas (NE), notions (NG), spelling (OR), genres (TG) | checklist shape |
| `l1/uk_ru.md` | typical transfer errors (XL) with their correct-from and counts-from; `shows in: speech`, optional and with no other value, marks one that comes out only when the learner reads or speaks aloud (accent, letters read by another alphabet), where the item is not a sound that says so already | item shape |
| `checks.md` | check tasks (CHK) and what each covers (from `dele_alignment.md`) | item shape |

`pack.parse(files)` (`src/domain/coaching_types/learning/pack.py`) (**as built, P16b:** the records in `pack.py`, the parse in `pack_parse.py`; a cell is its tag, with no class of its own)
yields frozen records, one family module waived in its docstring: `PackItem(id, part, half, correct_from, check, text, fields)` with `part` one of `grammar`,
`sound_produce`, `sound_recognise`, `phrase`; `CanDo(id, skill, half, text, cells, genres, prompts, uses, life,
source)`, `prompts` a tuple of `(kind, text)` with kinds `p1`…; `Cell(id)`; `CheckTask(id, kind, covers)`;
`L1Error(id, item, correct_from, counts_from)`; and the checklist entries. Every record may carry `retired: <date> ·
<why>`, `see: <id>` and `split from: <id>`, and a retired record stays readable. The parser takes item shapes only from
the item sections, so a checklist line is never a stateful item; it keeps unknown fields as text. **Startup refuses**
(through validation, §5.5.10): a reused or renumbered id against the previous version's id list kept in the package
(`ids.lock`, add-only); a CD with fewer than two prompt kinds, a listening or speaking CD without cells, a reading or
writing CD without genres; an XL record whose levels differ from its item's line (the pack's landing load check: its
`correct from` and `counts from` when they give a level; what it `appears` at is the error's own) or whose `shows in` is not `speech`. **As built (P16b):**
`ids.lock` holds ids alone, so it refuses an id that vanished, a new one not yet added and one used twice; an id given
to another record in place is a review's to see. The full list, each naming its file and line, is `pack_parse.py`'s
docstring; an item is taught at one half-level, and a check task may cover no can-do. A folder is read as one layout or
the other whole: any file or manifest key of the record layout makes it a record pack, which then needs every file.
`pack_copy` stores the parsed records by part (`grammar-<half>`, `sounds`, `phrases`, `cando-<half>`,
`errors-<layer>-<half>`, `checks`, `lists-<half>`, `registers`; the names declared in P16a, the lists split at the
pack's landing: a register's own lines, and what each half-level says of them), each part of the
shipped pack at most 48 KB (a test; the grammar, the can-dos, the errors and the lists split by half-level for that). A
longer pack's phrases may pass that; what counts is that every part stays far below a document's 1 MiB.

**The ids never collide.** Pack ids are `[A-Z]{1,3}\d{2,4}[a-z]?` and cell tags `FG<n>.<half>`: they always start with
a capital. Every kernel code id starts with a small letter (`val-231`, `ev-140`, `goal-3`, `situ-2`, `plan-7`,
`find-2`, `pc-1`, `epoch-2`, the plan's `u1`, `u1:l3`, the line `trial`) or a digit (a sitting key
`2027-03-08:lesson:1`, a claim `2027-03-08`, `contact_in` keys), and every stored kind is small letters with an
underscore or the package's colon (`learning:can_do_attempt`). So the resolver tells a pack reference from a kernel
reference by its first character, and a keyed-open key (`G06:writing`, `CD012`) is a valid Firestore document id (no
`/`; `.` and `+` in a cell tag are allowed). No CEFR level matches the pack pattern (`A1`, `B2` have one digit). Design
ids that would match it (`VL10`) are never stored (§5.2.9). Two tests pin it: the kernel's id maker (P9) never emits an
id matching the pack pattern (a property test), and Learning's suite (P16) loads the shipped pack and asserts every id
matches the pack pattern and none matches the kernel's.

**A pack has the half-levels it teaches at** (`../04_solution_strategy/decisions/coaching_packs_in_firestore.md`). The scale is
`A0` to `C2+`; a pack may leave rungs out, and "the next half-level" is the next one of the course's own copy. A level file
left out by mistake is caught by the items of `course_map.md`, which are then taught nowhere. A page of a half-level that
another held pack has and the course's copy lacks says so.

**The nine points, as ruled** (`rulings_rfc_d3.md`, pack points 1–9):

| # | Point | In the design | Where |
|---|---|---|---|
| 1 | when a function cell is "met" at D10 (PP-24) | a process policy, `learning.cell_met_share` (default 0.6, the bar of PP-24's DELE 60 %, a code-read Learning switch): a cell is met when at least that share of its tagged can-dos at that level are concluded "can"; can-dos below a skill's placed half-level count as assumed met (`learning.assume_below_placed`, default on). The level row (code-checked) asks every counted cell met or excused | `steps.py` (D10), `dues.py`, `POLICY_OVERRIDES` |
| 2 | VL10 at the current half-level | S9 concludes the can-dos of both the current and the next half-level (`part_for` gives both), so a move never leaves can-dos that cannot be concluded | `steps.py` (S9), `pack.part_for` |
| 3 | the prompt kind on each attempt | `learning:can_do_attempt` has a typed field `prompt` (`p1` · `p2` · `p3`, one the can-do lists; else refused); PP-22's "two prompts" is counted by code over the attempts concluded "alone" | `vocabulary.py`, `dues.py` |
| 4 | the pack version on each attempt and check row | every Learning evidence kind that names a pack id (`learning:can_do_attempt`, `learning:check_task`, `learning:verdict`, `learning:task_step`) carries `pack_version`, filled by code from the frame's pack copy in force, never by the coach. A pack fix reaches a running course at the next frame copy; there is no mid-frame patching | `vocabulary.py`, the write service's code-filled fields |
| 5 | the learner's first language as a fact | `learning:first_language`, a single attribute set at intake (the client's word), read by `part_for` (it switches the `uk_ru` layer on or off) and by the tutor's summary section and call feed | `vocabulary.py`, `pack.py`, `views.py` |
| 6 | a new item below a skill's level at a copy | at a frame copy, an item new to the pack whose half-level is below the skill's placed half-level gets a code-written `learning:item_label` value `assumed` (`by: engine`, why "below the placed level at copy"), so it never heads their queue | `pack.py` (copy diff), the copy point |
| 7 | the listening check's text in the call | the call feed carries the exact listening text in the call's task part, for the voice partner to read word for word; the keyed items are asked in chat after the call (a `learning:check_task` with a turn source); the speech probe is the reading of a script word for word, scored by the call review | `call.py`, `views.py` (the feed), `lang-call-review` |
| 8 | mediation is not a held skill | the four skills stay (`listening`, `reading`, `speaking`, `writing`); the pack's one relay can-do per level from A2 is held under the skill its line names | `vocabulary.py` |
| 9 | the final shape of pack records | this section | §5.6.4 |

### 5.7 The host seam

`src/domain/coaching_hooks.py` defines each hook's callable signature and answer shape; `src/services/coaching/
kernel_hooks.py` implements them (dispatching to the registered type's parts); composition injects **each callable
alone into the one host service that calls it** (AR F14), riding a bundle that already exists where the constructor is
at the cap (AR F18). Each has a no-op default, so a host service built without the kernel behaves as today. The day
tasks are not a hook: composition registers `coaching_day_tick` and `coaching_day` in the worker table
(`src/composition/worker_setup.py`, beside `:203-213`).

| # | Hook | Host call site | Carrier | Kernel answer |
|---|---|---|---|---|
| 1 | `run_start(project, run)` | Smart, before the prompt is built (`src/agents/core/smart_response_agent.py:657-668`), outside the pilot | Smart's `tutor_binding` parameter is replaced one for one by a `ProjectRunHooks(run_start, project_tools)` pair (`UserAgentFactory` does not grow) | `RunStart(summary, cards, return_gap_days, handlers)` (**as built:** also `finish`, `programme`, `summary_for`, the summary beside the block the run sends, and `events`, what the run was started for) from `run_start(project, run)`, where `run` carries the skill names visible in this generation: the summary part (with the anchor lines and the progress section, §5.3.7), the ranked cards for the code-signal seam, the return gap for `owner_returns`, the type's handlers bound to this run; it writes `contact_in` and runs `settle` first |
| 2 | `project_tools(project)` | Smart, where the project's tool list is assembled for the generation's prefix (`src/services/project_prefix_service.py`, the candidate Smart hands in) | the same pair | the coaching tool's and the type's declarations, from the type and template only: identical for every run kind of a generation (a test sends two run kinds and compares); **as built:** the pair also carries `answer_fields`, the required answer keys by project type, told to `finish` (`decisions/project_type_answer_key.md`); the kernel's own is `sitting_state` (§5.3.2) |
| 3 | `read_roots()` | `WorkspaceService._dispatch` (`src/services/workspace_service.py:346-350`) | replaces the `playbook` parameter one for one | the `playbook/` root and, with the kernel, the `client/` root |
| 4 | `reminder_fire(note, now)` | `ExecuteReminderTask` before `notify` (`src/services/execute_reminder_task.py:136`) | a new optional parameter (the class is under the cap) | `GateAnswer` (`run` · `hold`) |
| 5 | `lifecycle` (`created`, `closed`, `reopened`) | `_create_project` after the files and before the record (`src/services/project_command_service.py:730-737`); `close_project` (`:383`); the reopen in `bind_here` (`:607-609`) | `ProjectCommandQueues` (`:178-185`): its `tutor_binding` field is replaced by `lifecycle` (`ProjectCommandService` stays at 12) | created: the root written create-only and the type's seed; a crash between leaves a root under no record, completed by the same command repeated. closed/reopened: the day run stops or resumes; the type's close handling (the tutor binding cleared); a reopen of a coaching project without a root is refused. **As built (P8):** `lifecycle(event, project) -> Optional[LifecycleRefusal]`, None allowing; created with the record about to be stored (`ProjectSessionService.new_project`, stored after the hook), closed after the close's writes, reopened before the reopen's write, so a refusal there stops the reopen with `PROJECT_REOPEN_REFUSED` and its reason and writes nothing; this row names no refusal at a create or a close, so one there is logged and ignored; a raise propagates. **As built (P18):** a fourth event, `bound`, before an open project that exists already is given a channel, refused without a root by the reopen's words. **As built: the close is on the programme's record.** The host clears a close when the project is opened again, so a course would go on after weeks as if nothing had happened. The kernel's part writes one value of `project_closed` at the opening, for every type (`project_closing.py`): the client days of both, and the outcome; nothing at the close, since nobody reads the programme until the opening and the host's record still holds the close then. It comes before the host's write, so a failure leaves the project closed. A chat's summary gives the two days and says nothing of what to do about them |
| 6 | `feed(project, name)` | the voice call setup (`src/services/voice_call_setup_service.py:149-153`) | replaces its `tutor_calls` parameter | the type's named render (the call block, the opening to keep, the call-local tools and their data). **As built (P8):** `feed(project, name) -> Optional[Feed]`, `name` the call's mode; a feed may also name the pace of the call (`Feed.pace`, None: nothing said of it); the host resolves the project: `VoiceBoundProject` (`src/services/voice_bound_project.py`) reads the voice binding (`UserProfile.tutor_project`) and the project store, open projects only, no type named, injected into the call setup as one callable beside `feed`; with no binding or no feed the hook is not asked (with no feed nothing is read); a failed read runs the call unfed |
| 7 | `prompt_parts(user_id, project)` | `ProjectPromptService.load`, when a generation's project block is built and at no other time | a new optional parameter of that service | `PromptParts(parts, holds)`: the keys the block gets (name, comment, text) and one opaque name for each state of the records they show. **As built:** `PromptPartsReader` (`src/services/coaching/prompt_parts.py`) answers with `read_root` alone, the `client/` root the block's folder line names; `parts` and `holds` are empty for every type, and the host's side of them stays until it is taken out of Smart's shared path; a failed read never costs the turn: the host builds a block for that turn, neither held nor stored; a project of no registered type costs no read (`decisions/coaching_texts_read_from_pages.md`) |
| 8 | `fold_records(user_id, project, moment)` | `ProjectFoldTask`, before the fold's one call | `FoldSideServices`, a bundle that exists | `FoldRecords(text, handoff)`: what the programme's records hold at the fold, shown as the request's `type_records` block, and how the Handoff section is stored, the status of the last sitting under its own day. **As built (added after the first seven):** `FoldRecordsReader` (`src/services/coaching/fold_records.py`; `decisions/coaching_status_at_the_fold.md`); what the fold makes of it is said in the type's `FOLD.md` |
| 9 | `fold_writes(user_id, project, moment, items)` | `ProjectFoldTask`, after the files landed and before the cut, for a type that declares `writes_at_fold` | `FoldSideServices` | `FoldWritten(written, already, refused)`: what the fold's answer asked to be observed or put right on the records and code let through. Never raises. **As built (added last):** `FoldWriter` (`src/services/coaching/fold_writes.py`) over the type's half (`TypeFold`, `src/domain/coaching/extension/fold.py`; `decisions/fold_writes_type_records.md`, `decisions/fold_puts_the_record_right.md`) |
| 10 | `talk_leaves(user_id, project, moment, numbers)` | `ProjectFoldTask`, between the archive and the cut, for the same types | `FoldSideServices` | whether the type keeps the turns that leave, to have the talk read once more (`ReadsTalk`) and to delete them itself; the map waits for that reading (§5.4.8). Learning reads its assessment meetings, and its lessons behind a switch; while it does, the labels of forms and phrases in writing are written by the reading alone. A sent call goes the same way without the hook, as a talk of its own (§5.6.2) |

The hooks replace the six Learning parameters of `WorkspaceService` (`round_cap`, `course_pack`, `learning_sessions`,
`journal_writer`, `stage_level`, `project_mode`, `src/services/workspace_service.py:277-283`): five leave with the code
they served (`learning_sessions` in P5b1; `round_cap`, `course_pack`, `journal_writer`, `stage_level` in P5b2),
`project_mode` leaves in P7 with `due_today` (**as built:** in P8, with the words-ledger cut), and `playbook` (`:275`)
becomes `read_roots` in P3, a swap, so the count never passes 12 (HR L1). The Passport writer is extracted as a public `passport_status_writer(user, slug, status)` in P3
and injected where the kernel needs it (AR F15).

**Other generic host changes**, each in the PR named: in P4, the template flags `coaching: true`,
`status_owner: coaching`, `mode_owner: coaching`, `writer: tool`, with the generic refusal of text writes to a
`writer: tool` ledger (here and only here; the verifier's claim 10); the `coaching` class in skill and moment filters; a
coaching type refused as a subproject's child template (the `REFUSED_MODULES` pattern,
`src/domain/project_composition.py:118`); a coaching type refused **at creation and at reopen** while its descriptor
is not registered (HR M10: host-side, needing no store; before P9 there is no registry, so "registered" is a
`registered_coaching_types` set that composition puts on the `ProjectPackages` the service already holds, empty until
P18); in P10, the coaching store joins the data export as the
export service's twelfth source (`src/services/user_data_export_service.py:80-91`, eleven today). Nothing else in the
host changes: `ProjectModeEntry`, `AgentNote` and `ToolResult` gain no field (rulings 10, 22; AR F21).

## 6. History: the cleanup (P1–P8, done)

**A record, not a map.** It is written as the plan was, in the tense of the plan; the paths it names are those of
`0483c37`, and many are gone. What each PR did in the end is in its row of §13.1.

The cleanup is what makes the kernel general: after it, no general host file imports a Learning module and the import
wall's host rule holds with nothing allowed. It is the first ten PRs of the launch basket (P1–P8, with P5 in three: P5a,
P5b1, P5b2), before any kernel code lands. **It is planned from an AST dependency closure, not from a list of files**
(ruling 2): for every module deleted, which kept modules, host files, composition files, scripts and tests import it,
which host tables and registries must change in the same PR so that startup still passes, and which non-import
references (enum members, task names, card paths, ledger lines) name it. The closure was checked by an independent AST
walk over `src/`, `scripts/`, `tests/` and the root entry points (`verify_rfc_d2_cleanup.md`: 5,495 modules, 50,358
import edges), and re-checked against d3 per PR (its "d3 re-check"); its findings are folded in below. What is still
missed at the import level is caught when each PR is built (§6.7).

### 6.1 The measurement

- Learning's own modules: 39 (30 in `src/domain/`, 9 in `src/services/`), 6,191 lines. **Deleted:** 15 modules, 1,802
  lines. P5a deletes the clock's six, 634 lines (`learning_clock_state`, `learning_clock_round`,
  `learning_clock_texts`, `learning_lesson_offer`, `target_stuck`, `learning_clock_service`); P5b1 the session and
  state block's six, 861 lines (`learning_session`, `lesson_pause`, `learning_run_start`, `learning_state`,
  `learning_state_inputs`, `learning_signal_reader`); P5b2 the old ledgers' three, 307 lines (`course_record_write`,
  `learning_journal_writer`, `learning_silence_reader`). `learning_signal_reader` imports `learning_journal_writer` and
  leaves first, so the order holds. **Kept and
  moved:** 24 modules, 4,389 lines (19 domain, 3,707; 5 services, 682), plus the learner cases of `WorkspaceService` and
  the learner tool, about 750 lines: **about 5,150 lines move**.
- **General files importing Learning:** 30 outside `src/composition/`, 9 in it; the 30 match the Learning type concept
  §6 path for path (§6.2).
- **Kept modules that import or read deleted ones** (so the PR that deletes them edits these):
  - `learner_record_write` (imports `learning_session`, P5b1, and `course_record_write`, P5b2);
  - `learning_signal_finders` (`learning_clock_texts`, `target_stuck`; P5a) and `learning_signal_texts` (`target_stuck`;
    P5a). **The leech's fact line lives in a deleted module**: `leech_fact` and its `_LEECH_FACTS` table
    (`learning_clock_texts.py:131-134`) serve the kept leech (`learning_signal_finders.py:30`, `:62`), so P5a moves both,
    unchanged, into `learning_signal_texts` (N1);
  - **two readers of `Project.clock`** (N2): the kept `learning_silence.py:94-95` (`project_last_active_day` adds
    `clock.last_call_on` to the call days; P5a drops the two lines, so the last active day comes from the owner's turn
    and the kept call files, which is what the kernel's ladder reads later) and `learning_signal_reader.py:128`
    (`clock.last_sent_on`; P5a drops the read, and the module itself leaves in P5b1). Without these, mypy (strict on
    `src/domain`) fails on P5a.
- **Composition files that import deleted ones** (d2 left them to P7/P8; they cannot wait):
  - `src/composition/worker_setup.py` (`LearningClockService`, the task `:203-208`, and the alias `TemplateOf as
    RegistryTemplate` `:49`, used `:85`) and `src/composition/application_graph.py` (`TemplateOf` `:57`, used `:535`):
    P5a deletes the task and **moves the alias** `TemplateOf = Callable[[str, str], Awaitable[Optional[ProjectTemplate]]]`
    to `src/domain/project_template.py` beside the template, where both importers and `workspace_service.py:203` (the
    same alias) take it from;
  - `src/composition/workspace_service_setup.py` (`:12-13`: the journal writer and the silence reader, built `:23-24`
    and returned in a 3-tuple `:20`): P5b2 deletes both and returns the service alone, **with its caller**: the 3-tuple's
    unpacking `self.workspace_service, self.learning_silence, self.learning_journal_writer = build_workspace_service(…)`
    at `src/composition/service_container.py:543` becomes one assignment, and the two attributes at `:148` go (N5);
  - `src/composition/playbook_pilot_setup.py` (`:40` `lesson_pause`, `:47` `learning_signal_reader`; builds the signal
    reader `:204`, the quiet reader from `container.learning_silence` `:206`, `:213`, the pause reader `:150-158`, the
    stage read `:162-164`): P5b1 deletes all of them, so from P5b1 nothing reads `container.learning_silence`, and
    P5b2 can drop it.
- **Non-import references the module walk misses:**
  - `ProjectStorePort.record_call_day` (`src/ports/project_store_port.py:327`, the adapter's `:1178`) with its kept
    callers `TutorCallService.record_call_day` (`src/services/tutor_call_service.py:199-206`), `TutorCallHandoff`
    (`src/services/tutor_call_handoff_service.py:29`, `:61`) and `src/composition/tutor_call_setup.py:42` (P5a);
  - the adapter's `learning_session.last_learner_turn_at` path in `_note_changes` (`:1290-1310`) (P5b1);
  - `PlaybookEvent.LESSON_OPEN` (`src/domain/playbook.py:168`, `src/domain/run_events.py:96`) **and its entry in
    `MOMENT_EVENT_OVERRIDES`** (`src/domain/moment_index.py:94-105`), which also names the three Learning event cards P5b1
    deletes (`after-fold_for_learning`, `project-opened_for_learning`, `back-after-pause_…_for_learning`). The pilot
    refuses an override that names a missing entry (`src/infrastructure/playbook_pilot.py:181-185`), and the pilot and
    ranking are on in deploy, so **without this edit the deployed main service does not start** (P5b1);
  - `InputShape.LEARNING_TASK` (`src/domain/run_inputs.py:51`, `:66`, `:137-140`), written only by the clock, and its
    readers `src/domain/moment_pointer.py:83` and `src/domain/chain_ranking_texts.py:219`: renamed `DAY_TASK` with its
    readers in P5a;
  - the `RegistryRole` members `JOURNAL`, `PROFILE`, `TARGETS` (`src/domain/project_template.py:141-144`) with their
    `_ROLE_FIELDS` rows (`:331-337`), the `_CODE_FIELDS` journal row (`:349`), the append-only check (`:366`) and every
    reader (`project_registry.py:700`, `project_catalogue_tools.py:198`, `workspace_service.py:420`, `:728`, `:1147`,
    `:1167`, `:1215`, `:1266`, `:1336`, `:1554`, `course_pack.py:198`, `tutor_call_service.py:138`,
    `learner_record_write.py:130-436`, `project_catalogue_write.py:105-106`) (P5b2);
  - the startup tables `_TYPE_ROLES` (`project_template.py:500-502`, checked by `_check_type` `:524-526`) and
    `STAGE_TABLE_TYPES` (`project_composition.py:115`, required by `_stage_corrects` `:247-262`, with the field
    `TypePack.stage_corrects` `:148` and its allowed key `:210`) with their readers `project_registry_guard.py:52-55` and
    `playbook_pilot_setup.py:162-164` (the pilot's stage read in P5b1; the tables, the guard's check and the field in
    P5b2);
  - the wiring ledger `tests/unit/composition/wiring_instance_ledger.txt:232-235` (`LearningClockService` in P5a;
    `LearningSignalReader` in P5b1; `LearningJournalWriter`, `LearningSilenceReader` in P5b2), whose test fails both
    ways;
  - the text reference "load lang-placement" in `src/skills/smart/lang-call-review/SKILL.md:43` when `lang-placement` is
    deleted (P5b2), and the card list of `tests/unit/adapters/test_filesystem_moment_playbook_loader.py:18`, `:83`, `:96`
    (P5b1, with the cards);
  - the scripts `scripts/learning_clock_check.py` (59 lines) and `scripts/learning_course_map_seed.py` (127 lines) and
    the test of the second, `tests/unit/scripts/test_learning_course_map_seed.py` (P5a).
- **Tests:** 71 test files import Learning modules: 8 only deleted modules, 20 both, 43 only kept modules. The lines
  that import only deleted modules (2,720) are **not** deletable whole: 2,093 of them are the general project store kit
  (`tests/unit/adapters/test_project_store_kit.py`, 118 tests, two cases import `learning_clock_state` lazily) and 233
  the general session service's tests; only their Learning cases go. §6.5 gives the real lists. Of the 8,307 lines that
  import only kept domain modules, about half are host tests that re-point one import and stay where they are
  (`test_conversation_handler_delivery` 1,476, `test_locked_user_entry_points` 756, `test_playbook_pilot_setup` 582,
  `test_project_template` 524, `test_project_catalogue_tools` 461, `test_user_store_kit` 345, …).

### 6.2 The 30 general files, PR by PR

| # | General file | Imports today | What happens | PR |
|---|---|---|---|---|
| 1 | `src/adapters/filesystem_project_template_loader.py` | `course_map`, `course_pack` | from P5b2, resolves a ledger's `rules:` through the one plug-in import of wall rule 7 (row 11); from P8, reads `packs/` and `coaching/` files as plain text into `TypePackage`; parsing is Learning's `pack.parse`, called in composition (**as built:** `course_pack.parse_packs`, called by the upload command, and by `coaching_setup.learning_packs` in a graph built without the packs of the store; the loader also carries a type's `tools:` as `TypePackage.tool_roles`, row 9) | P5b2, P8 |
| 2 | `src/adapters/firestore_project_store.py` | `learning_clock_state`, `learning_session` | `claim_clock_round` (`:1159`), `record_call_day` (`:1178`), `record_clock_sent` (`:1197`) deleted (P5a); the session writes (`:1218`…) and the `last_learner_turn_at` path (`:1290-1310`) (P5b1) | P5a, P5b1 |
| 3 | `src/adapters/firestore_user_repo.py` | `tutor_binding` | the neutral `VoiceBinding` (stored field `tutor_project` unchanged) | P2 |
| 4 | `src/agents/core/smart_response_agent.py` | `tutor_call_review_texts`, `learner_record_texts`, `learning_run_start`, `learning_state`, `tutor_binding_service` | `RECORD_DAY_KEY`/`record_day_of` from `project_turn_keys` (P2); the state block (`:679`), `RunSession` (`:655`) deleted (P5b1); the spoken-turn rule (`:855-863`) moves into Learning's tool (P7; **as built:** `learner_tool.spoken_learning_turn`, which Smart still calls); `tutor_binding` replaced by the `ProjectRunHooks` pair, the learner wiring (`:937-948`) by hooks 1 and 2 (P8; Smart's call to `spoken_learning_turn` and its append of the `learner_record` declaration go with it; **as built:** so in P8, the spoken note riding back as `RunStart.summary` and `bind_tutor` as Learning's `learner_tool.tutor_bind`, `ProjectRun.record` the host's binding of a record write to the run and its workspace session). Its `LEARNING_TOOL` import (`:49`, `:1060`) is the general module's and stays | P2, P5b1, P7, P8 |
| 5 | `src/domain/call_text_file.py` | `tutor_lesson_opening` | takes a neutral `CallOpening` (as built in P2: a protocol the host carries without reading inside, implemented by Learning's `LessonOpening`, so the opening stored on the call-kind record and in the inbox payload is unchanged; d4.3 planned a `(task, line)` value, which would have changed stored data) | P2 |
| 6 | `src/domain/chain_ranking_texts.py` | `learning_signal` | `CodeSignal` from `src/domain/code_signal.py`; its `LEARNING_TASK` reader (`:219`) follows the rename in P5a | P2 |
| 7 | `src/domain/playbook.py` | `learning_signal` (under `TYPE_CHECKING`) | same; `PlaybookEvent.LESSON_OPEN` (`:168`) deleted in P5b1 | P2 |
| 8 | `src/domain/project.py` | `learning_clock_state`, `learning_session` | `clock` (`:371`, P5a) and `learning_session` (`:380`, P5b1) leave the model; each joins `_drop_retired_fields` (`:382-388`) in its PR | P5a, P5b1 |
| 9 | `src/domain/project_catalogue_write.py` | `learner_record_texts` | the `LEARNER_RECORD_TOOL` entry of `_TOOL_ROLES` (`:101-107`) loses `JOURNAL`, `PROFILE`, `TARGETS` (P5b2) and is deleted when the tool moves (P7): from P5b2 the words ledger's `writer: tool` flag (refused to text writes generically since P4) covers it. **As built:** the entry stays in P7 and leaves in P16: it still sources the learner tool's registries (`project_setup.project_registries_source` declares the tool from the registries `record_tool_for` names) and protects `topics.md`, which has no `writer: tool` (in a run that declares `learner_record` its text writes are refused as that tool's); P16 deletes it when Learning's type package declares its tool's registries and `topics.md` gets `writer: tool`. **As built (P8):** the entry left in P8, with no behaviour change: Learning's `template.yaml` declares `tools: learner_record: [words, blocks]`, the loader carries it as `TypePackage.tool_roles`, `ProjectPackages.type_tool_roles` merges the loaded types' declarations (refusing at startup a type tool that takes a general tool's name or role, or a role two tools claim), and `compose` stamps the tool on each such ledger (`LedgerFile.tool`); `record_tool_for` reads the stamp before the general table (`GENERAL_TOOL_ROLES`), so the declaration's registries and `topics.md`'s protection in a run that declares the tool are as before. `writer: tool` on `topics.md` (a refusal in every run, so a change) stays in P16 | P5b2, P8 |
| 10 | `src/domain/project_packages.py` | `course_pack` | `TypePackage.course_packs` (`:51-59`) becomes generic `pack_files` and `coaching_files` (**as built:** with `tool_roles`, row 9) | P8 |
| 11 | `src/domain/project_registry.py` | `word_schedule` | **not deleted** (ruling 3, the verifier's §1.4): the kept `learner_record` adds words through `apply_record_edit` → `_apply_edit` → `_initial` → `new_word` (`:369`, `:694-699`, `:802`; called from `learner_record_write.py:467`), the fold adds them through `apply_registries` → `_initial`, and `read_registry` keeps an unreadable clock apart through `clock_problem` (`:189`) for every reader of `words.md` (the fold; `tutor_call_block.py:114-156`, `phrase_sheet.py:82`, `due_today`). **The word seam binds to the ledger, and the format stays on the type's side** (the N4 ruling; the ruling on d4's open point). The host gains one generic protocol, `LedgerRules` beside `LedgerFile` in `project_template.py` (a ledger's fields with their kinds, its code fields, a new line's value of a code field, a row's problem), and `LedgerFile.rules`; `_initial`, the row check and `code_fields` read `ledger.rules` when it is set, the generic defaults otherwise, whoever calls. Learning's side, P5b2: `src/domain/coaching_types/learning/ledger_rules.py` (the first file of that folder; P6 moves the rest beside it) holds `LEDGER_RULES = {"words": …}`: the words line's fields, its code fields, the history format (`HistoryEntry`, `WordResult`), the step bound, `new_word`'s values and `clock_problem`, ≈ 110 lines cut from `word_schedule` and from `project_template.py`'s WORDS rows; it imports only stdlib and `project_template` (for `FieldKind` and the protocol), and `word_schedule` imports the format from it. `template.yaml` names it: `code: learning` at the top, `rules: words` on the words ledger. The template loader resolves `src.domain.coaching_types.<code>.ledger_rules` and takes `LEDGER_RULES[<rules>]`; a name it cannot resolve, or rules that fail the protocol, refuse startup, so no reader runs without the check. No composition step: `test_project_registry.py:622-640` loads the real template through the loader and keeps the clock check, untouched, as do the word-write cases of `test_learner_record_write.py`. **Why a plug-in import and not a static one:** a static import of Learning from the loader is exactly what wall rule 3 forbids (row 1 is one of the 30), so the loader computes the module's name from the package's data, and wall rule 7 (§7.1) makes that the one such import in the host and pins its shape. The journal branch (`:700`) is deleted. Rejected: callables passed per call (the fold and the readers have no Learning caller); rules installed by composition (a template loaded without composition, as the fold's tests load it, would lose the check silently); the format in a host module (d4: a Learning format in general code, the leak the owner forbade) | P5b2 |
| 12 | `src/domain/project_template.py` | `word_schedule` | redone where it is (ruling 3): the `WORDS` member stays a role name (a per-type table naming a type, ruling 7); its field row in `_ROLE_FIELDS` and its `_CODE_FIELDS` entry leave for Learning's `ledger_rules.py` (row 11), so the host holds no part of the words line's format and the `word_schedule` import goes; `LedgerRules` and `LedgerFile.rules` arrive (row 11); `JOURNAL`, `PROFILE`, `TARGETS`, their rows, `_CODE_FIELDS` `:349` and the check `:366` deleted; Learning's `_TYPE_ROLES` row becomes `(WORDS,)`; the `TemplateOf` alias arrives here in P5a | P5b2 |
| 13 | `src/domain/run_events.py` | `learning_silence` | a `return_gap_days` argument (P2); `OWNER_RETURN_GAP_DAYS_BY_TYPE` (`:51`) and `lesson_open` (`:96`) deleted (P5b1) | P2, P5b1 |
| 14 | `src/domain/run_start_pieces.py` | `learning_signal` | the clock branch and `LEARNING_CLOCK_RUN_ORIGIN` deleted | P5a |
| 15 | `src/domain/turn_note_render.py` | `learning_signal` | `signal_value` from `code_signal` | P2 |
| 16 | `src/domain/workspace.py` | `learning_run_start` (under `TYPE_CHECKING`) | `RunSession` and `WorkspaceCall.run_session` deleted | P5b1 |
| 17 | `src/infrastructure/playbook_pilot.py` | `learning_run_start`, `learning_signal`, `learning_state_inputs`, `lesson_pause` | `CodeSignal` from `code_signal` (P2); the Learning branch and the stage level (`:114`) deleted (P5b1) | P2, P5b1 |
| 18 | `src/infrastructure/project_catalogue_tools.py` | `course_map`, `learner_record_texts`, `learner_record_write`, `phrase_sheet` | the TARGETS branch (`:198`) deleted (P5b2); the `learner_record` declaration and handler (`:157-305`) move to `src/infrastructure/coaching_types/learning/learner_tool.py` (P7); `build_learning_declaration` (`:128-155`, the general module's) stays. **As built (P7):** moved with `_given` and `TutorBind`; `record_tool_declarations` returns the general tools only and Smart appends `learner_record`'s declaration after them (same tools, same order) | P5b2, P7 |
| 19 | `src/ports/project_store_port.py` | `learning_session` | the clock and call-day methods (P5a) and the session methods (P5b1) of `:321-362` deleted | P5a, P5b1 |
| 20 | `src/ports/user_repository.py` | `tutor_binding` | `VoiceBinding` | P2 |
| 21 | `src/services/call_text_file_service.py` | `tutor_call_service` | a neutral `CallFileSource` protocol that Learning's call service implements | P2 |
| 22 | `src/services/chain_ranking_service.py` | `learning_signal` | `SIGNAL_CARDS` becomes an open card registry in `code_signal`; today's Learning cards are registered by composition, behaviour unchanged | P2 |
| 23 | `src/services/project_command_service.py` | `tutor_binding_service` | `ProjectCommandQueues.tutor_binding` replaced by `lifecycle` (hook 5) (**as built:** `lifecycle(event, project)` answering `Optional[LifecycleRefusal]` (§5.7 row 5): `CREATED` after a create's files and before its record, with the record about to be stored; `CLOSED` in place of the release; `REOPENED` before the reopen's write, a refusal answered through the reopen's refusal reply; a refusal at a create or a close is logged and ignored) | P8 |
| 24 | `src/services/project_registry_guard.py` | `course_pack` | the stage check (`:52-55`) and the course-pack check deleted with `STAGE_TABLE_TYPES`; Learning's `pack.parse` refuses a bad pack at startup from P8 (at the upload, since the packs are in Firestore) | P5b2 |
| 25 | `src/services/project_session_service.py` | `learning_session` | the session operations deleted | P5b1 |
| 26 | `src/services/user_notification_service.py` | `tutor_call_review_texts` | `RECORD_DAY_KEY` from `project_turn_keys` | P2 |
| 27 | `src/services/voice_call_setup_service.py` | `tutor_call_service`, `tutor_lesson_opening`, `voice_learnt_phrases` | its `tutor_calls` parameter replaced by hook 6 (`feed`); it puts the feed's call-local tools into the call config (**as built:** `feed(project, name)`, `name` the call's mode, asked for the open project the voice binding names, which the host's `VoiceBoundProject` reads (§5.7 row 6); Learning's part answers only a tutor call on a Learning project, through `TutorCallService.call_context(project)`; the feed's block goes into the instructions and its opening into the call-kind record) | P8 |
| 28 | `src/services/voice_session_service.py` | `voice_learnt_phrases`, `voice_lesson_note` | **in the relay process, which never meets the kernel** (ruling 3): it answers the two kinds of `CallLocalTool` defined in §6.6, from the call config; it loses both imports and gains no parameter | P2 |
| 29 | `src/services/workspace_service.py` | ten modules | `playbook` → `read_roots` (P3); the sessions and the `learning_sessions` parameter deleted (P5b1); the seed, journal writer, course map guard, the five callables, the four other parameters and the JOURNAL/PROFILE/TARGETS branches deleted (P5b2); the learner cases, `due_today`, the phrase sheet and `project_mode` move to `words_ledger_service.py` (P7; **as built:** P8, where the `ProjectRunHooks` pair gives the type's handlers a carrier: before it a run reaches the learner cases only through `catalogue_record`. `WordsLedgerService.learner_record` holds them unchanged, with its own copy of the registry write loop and log line (REQ-ARCH-22); `catalogue_record` writes the general tools only); its own `TemplateOf` (`:203`) is the moved one (P5a) | P3, P5b1, P5b2, P8 |
| 30 | `src/web/voice_control_plane_app.py` | `tutor_call_handoff_service` | a neutral `CallHandoff` protocol | P2 |

The ratchet: after P2, 11 rows are clear (3, 5, 6, 7, 15, 20, 21, 22, 26, 28, 30); after P5a, 1 more (14); after P5b1, 7
(2, 8, 13, 16, 17, 19, 25); after P5b2, 3 (11, 12, 24); after P7, 3 (9, 18, 29); after P8, the last 5 (1, 4, 10, 23,
27). **As built:** after P7, 1 (18); after P8, 7 (1, 4, 9, 10, 23, 27, 29): row 9 left in P8 too (its row), so no row
is left for P16 and wall rule 3 holds with nothing allowed. **Wall rule 3 lands in P8 with nothing allowed** (ruling 6): every one of the 30 has a PR that clears it, no root
entry point imports Learning, and no PR before P8 adds a host importer. The nine composition files keep importing
Learning, as composition may; three of them are cut in P5a, P5b1 and P5b2, and their caller `service_container.py` in
P5b2 (§6.1), and the rest of their Learning wiring moves into `wire_learning(deps)` in
`src/composition/coaching_setup.py` (P7, P8; **as built:** in P8 `coaching_setup.py` holds Learning's adapters to the
hooks, each built where its host service is built (`learning_packs`, `learning_lifecycle`, `build_words_ledger`,
`learning_run_hooks`, `learning_feed`), not one `wire_learning(deps)`. The reason: two carriers are built where one
function cannot reach them. `ProjectCommandQueues` is frozen and built inside `build_project_commands`
(`project_setup.py`, called by the graph after the notifications), so hook 5 has to be handed in there. And
`TutorCallService`, whose `call_context` is hook 6's Learning part, comes bundled with `CallDelivery`, which needs the
notifications, built later than the project basis and hooks 1-2 (`build_tutor_calls` inside `build_companions`).
The Learning wiring of `project_setup`, `tutor_call_setup`, `companion_setup`, `owner_inbox_types`, `worker_setup`,
`voice_call_end_setup` and `playbook_pilot_setup` stays where it is, which wall rule 3 allows). **Corrected with P16's
split:** gathering those seven files into one place, and splitting `call_context` from `CallDelivery`, is the first step
of the PR that adds a second coaching type, the one reader it serves; Learning needs only its services handed to the
kernel's readers (P16d), the sitting interface handed to its tool (P16f) and the course's facts to its call feed
(P16g).

### 6.3 What P5a, P5b1 and P5b2 delete and edit

P5 is three PRs (ruling 1 of the verification; P5b split by the d3 re-check, N6), all after existing Learning projects are archived,
each leaving `main` green and each under 1,500 changed non-test lines; together they are the old P5 plus what it missed
(the composition edits and the `TemplateOf` move; the moment overrides; the `LEARNING_TASK` readers; the word seam; the
wiring-ledger lines; the real test lists; the leech's fact line; the two clock readers; `service_container.py`).

**P5a, the clock.**
- Deleted: `learning_clock_state`, `learning_clock_round`, `learning_clock_texts`, `learning_lesson_offer`,
  `target_stuck`, `learning_clock_service`; `Project.clock` (into `_drop_retired_fields`); `claim_clock_round`,
  `record_call_day`, `record_clock_sent` on the port and the adapter; the clock branch of `run_start_pieces` and
  `LEARNING_CLOCK_RUN_ORIGIN`; `SignalKind.TARGET_STUCK` and its card `target-stuck`; the scheduler job's lines
  (`scripts/infrastructure/cloudbuild_scheduler_jobs.sh:299-326`) and the `learning_clock` worker task; the two
  scripts and the seed script's test; the wiring-ledger line of `LearningClockService`.
- Moved, unchanged (N1): `leech_fact` and `_LEECH_FACTS` from `learning_clock_texts.py:131-134` into
  `learning_signal_texts`; `learning_signal_finders.py:30`, `:62` import them from there, so the kept leech keeps its
  fact line.
- Edited: `learning_signal_finders` (no stuck target) and `learning_signal_texts` (no `target_stuck`; gains the leech
  fact); `learning_silence.py:94-95` and `learning_signal_reader.py:128` stop reading `Project.clock` (N2, §6.1);
  `TutorCallService`, `TutorCallHandoff` and `tutor_call_setup` lose the call-day write; `InputShape.LEARNING_TASK` →
  `DAY_TASK` with `moment_pointer.py:83` and `chain_ranking_texts.py:219`; the `TemplateOf` alias moved to
  `project_template.py`, `worker_setup.py` and `application_graph.py` re-pointed.
- Host table: Learning's `template.yaml` gains `coaching: true` (moved from P5b2 as P4 was built), so with
  `registered_coaching_types` empty Learning is refused at creation and reopen from this PR on (§8.2).
- Tests: the five files that load a clock module at collection are fixed in this PR, not later (N3, §6.5).
- Before deploy: a snapshot of every Learning prompt token, skill, moment card and box text that P5a–P5b2 delete or
  rewrite, kept outside the repository as input for P17 (tokens live in Firestore and are not in git history);
  existing Learning projects archived, which clears their reminders; **the old live job deleted by hand** (the P5a tree has
  no lines to recreate it).
- Live after: existing Learning projects are closed; **the gap starts.**
- Size: ≈ 110 + 230 new or edited; ≈ 634 module lines and ≈ 500 host lines deleted (≈ 1,250 changed non-test lines);
  ≈ 1,500 test lines deleted.

**P5b1, the session and the state block.**
- Deleted: `learning_session`, `lesson_pause`, `learning_run_start`, `learning_state`, `learning_state_inputs`,
  `learning_signal_reader`; `Project.learning_session` (into `_drop_retired_fields`); the session methods of the port,
  the adapter and `ProjectSessionService`, and the adapter's `last_learner_turn_at` path; Smart's state block and
  `RunSession` (with `WorkspaceCall.run_session`); the pilot's Learning branch and its stage level;
  `WorkspaceService`'s session ops and its `learning_sessions` parameter; `learner_record_write`'s session ops;
  `PlaybookEvent.LESSON_OPEN` and `run_events`' `lesson_open` and `OWNER_RETURN_GAP_DAYS_BY_TYPE`; the Learning moment
  cards `lesson-open`, `project-opened`, `after-fold`, `back-after-pause` (rewritten against the store in P17 where the
  kernel needs one); the wiring-ledger line of `LearningSignalReader`.
- Edited: **`MOMENT_EVENT_OVERRIDES`** (the `LESSON_OPEN` entry and the three deleted cards' overrides go, in the same
  PR, or the deployed service does not start); `playbook_pilot_setup.py` (the signal reader, the quiet reader, the pause
  reader and the stage read go, §6.1).
- Live after: nothing a person sees changes (no Learning project exists); the main service starts with the pilot on
  (the boot test).
- Size: ≈ 60 + 110 new or edited; ≈ 861 module lines and ≈ 480 host lines deleted (≈ 1,400 changed non-test lines);
  ≈ 2,700 test lines deleted.

**P5b2, the old ledgers and the template.**
- Deleted: `course_record_write`, `learning_journal_writer`, `learning_silence_reader`; `WorkspaceService`'s seed,
  journal writer, course map guard, five callables, its parameters `round_cap`, `course_pack`, `journal_writer`,
  `stage_level`, and the JOURNAL/PROFILE/TARGETS branches; `learner_record_write`'s journal, profile, targets and course
  ops; the `lang-placement` skill (and the reference to it in `lang-call-review/SKILL.md:43`); the two wiring-ledger
  lines of `LearningJournalWriter` and `LearningSilenceReader`.
- Edited: `workspace_service_setup.py` returns the service alone, and **`service_container.py:543`** assigns it alone,
  with the attributes `learning_silence` and `learning_journal_writer` at `:148` deleted (N5); **the word seam bound to
  the ledger, the format on the type's side** (row 11: `LedgerRules` and `LedgerFile.rules` in the host; Learning's
  `ledger_rules.py`; `code: learning` and `rules: words` in `template.yaml`; the loader's plug-in import, wall rule 7); `TutorCallService`'s profile read
  (`:138-152`): the profile fed `render_tutor_block` the language, the minutes and `how_to_talk`; P5b2 drops the read
  (no Learning project exists until P18), and from P16 the call config's feed fills the block from the store's facts:
  `learning:language`, `learning:first_language`, `availability` and `how_coached` (the verifier's claim 9).
- **Host tables changed in the same PR, so startup passes:** Learning's `template.yaml` (`coaching: true` since
  P5a) gains `mode_owner: coaching` and `writer: tool` on its words ledger (`status_owner: coaching` in P13, with
  its reader), and loses `journal.md`,
  `profile.md`, `targets.md` and `stage_corrects`; `_TYPE_ROLES`' Learning row becomes `(WORDS,)`;
  `STAGE_TABLE_TYPES`, `_stage_corrects`, `TypePack.stage_corrects` and its allowed key are deleted with the guard's
  stage check; the three roles go (row 12). `writer: tool` refuses text writes only; the fold's word edits keep their
  rules (§5.6.2), so the fold's word tests stay untouched.
- Live after: Learning projects are refused at creation and at reopen (P4's refusal). Goal, area and case projects are
  untouched, the `learning` module included.
- Size: ≈ 170 + 230 new or edited (≈ 110 of the code cut and pasted into Learning's rules module; the protocol, the
  loader's resolution and wall rule 7 new); ≈ 307 module lines and ≈ 420 host lines deleted (≈ 900 changed non-test
  lines); ≈ 1,000 test lines deleted.

All three are read by the reviewer as "subject gone" for every deleted test (§6.5).

**Kept unchanged by all three:** the general `learning` module and `LEARNING_TOOL`; `fact_domains.LEARNING`; the host's
other per-type tables (§6.4).

### 6.4 The host's per-type tables: only what the type needs (ruling 7)

The kernel concept (§11) prices a new type as touching the host's own per-type tables. d3 rewrites only the rows that
Learning's new template or code needs, or that name what P5a, P5b1 and P5b2 delete (§6.3: `_TYPE_ROLES`,
`STAGE_TABLE_TYPES`, the three roles, the four `MOMENT_EVENT_OVERRIDES` entries, `LEARNING_TASK`). The rest stay as host
tables that name types, as they do for goal, area and case, and the literal test does not scan them (§7.2):
`ProjectType` (`src/domain/project_template.py:123-130`), `_TYPE_SECTIONS` (`:492`), `ContourType.LEARNING`, the four
`learning-*` mode names and descriptions and `OWN_CARDS_ONLY` (`src/domain/moment_vocabulary.py:45`, `:100-111`), the
contour in moment-card file names and the remaining Learning entries of `moment_index`
(`src/domain/moment_index.py:10-18`, `:63`), the mode choice text (`src/domain/project_catalogue.py:92`) and
`REFUSED_MODULES` (`src/domain/project_composition.py:118`). A second type adds one row to each table it needs; that is
its PR's cost, not the kernel's (keeping mode names static also keeps the archived record readable by every process).

### 6.5 Tests and the reviewer rule, per PR (ruling 5; lists rebuilt from the import graph)

Four classes, each with its rule (CLAUDE.md § REVIEWER RULE). The lists are the import graph's and the string
references', per PR, not a guess (ruling 4 of d3; the d3 re-check put five files in the right PR, N3). **A file that
imports a module at its top level goes in the PR that deletes the module, whatever it tests**, since it fails at
collection there; §6.7 checks that rule on the built branch.
1. **Tests of deleted code.** The implementer deletes them and lists each in the PR body with the subject that is gone;
   the reviewer checks that each subject is gone, not only listed.
   - Whole files, P5a (≈ 940 lines): `tests/unit/domain/test_learning_clock_round.py`, `test_learning_clock_texts.py`,
     `test_target_stuck.py`, `test_learning_lesson_offer.py`; `tests/unit/services/test_learning_clock_silence.py`,
     `test_learning_clock_lesson_offer.py`, `test_learning_clock_service.py`;
     `tests/unit/scripts/test_learning_course_map_seed.py`.
   - Whole files, P5b1 (≈ 1,100 lines): `tests/unit/domain/test_learning_state_inputs.py`, `test_lesson_pause.py`,
     `test_learning_session.py`, `test_learning_state.py`; `tests/support/fake_session_records.py`;
     `tests/unit/agents/core/test_smart_learning_state.py`; `tests/unit/services/test_learning_signal_reader.py`;
     `tests/unit/infrastructure/test_playbook_pilot_learning_return.py`.
   - Whole files, P5b2 (≈ 250 lines): `tests/unit/domain/test_course_record_write.py`;
     `tests/unit/services/test_learning_silence_reader.py`.
   - **Cases inside kept files** (≈ 2,900 lines, the files stay): P5a, the clock cases of
     `tests/unit/adapters/test_project_store_kit.py` and of `tests/unit/infrastructure/test_playbook_pilot.py` (those on
     `LEARNING_CLOCK_RUN_ORIGIN`, `EVENT_HEADER`, `round_line`: `:1622-1623`, `:1726`, `:1814`); P5b1, the session cases
     of the store kit, the Learning cases of `tests/unit/services/test_project_session_service.py` and the remaining
     Learning cases of `test_playbook_pilot.py`; P5b2, the Learning cases of
     `tests/unit/services/test_workspace_service_catalogue_record.py`.
2. **Tests of kept code whose behaviour changes on purpose.** The implementer does not touch them; the reviewer edits
   each and justifies it in its report.
   - P5a: `tests/unit/domain/test_run_start_pieces.py`; `tests/unit/services/test_tutor_call_service.py`,
     `test_tutor_call_handoff_service.py` (`record_call_day`); the host tests that assert the job or the task:
     `tests/unit/test_cloudbuild_iam_step0.py:64`, `tests/unit/test_worker_triggers.py:93`,
     `tests/unit/test_main_boots_offline.py:167`, `tests/unit/test_project_run_kinds.py:63`,
     `tests/unit/composition/test_worker_setup.py:43`; the wiring ledger. **Moved here from P5b (N3):**
     `tests/unit/agents/core/project_prefix_world.py` (its clock-run case `:343` and the imports `:32-33`; six Smart test
     files load it); `tests/unit/domain/test_learning_silence.py` (the bound-call-day case `:75-…`, after N2);
     `tests/unit/services/test_learning_signal_reader.py`'s clock part (`:200` and its cases; the file is deleted whole
     in P5b1).
   - P5b1: `tests/unit/domain/test_learner_record_write.py` (the session ops), `test_moment_index.py`,
     `test_run_events.py`; `tests/unit/adapters/test_filesystem_moment_playbook_loader.py`; the wiring ledger.
   - P5b2: `tests/unit/domain/test_learner_record_write.py` (journal, profile, targets, course ops),
     `test_project_composition.py` (14 `stage_corrects` references), `test_project_template.py`;
     `tests/unit/services/test_tutor_call_service.py` (the profile read); the wiring ledger.
   - P8: the call setup's cases.
   - **Untouched by design:** `tests/unit/domain/test_project_registry.py` (the fold's word cases `:622-640`
     included) and the word-write cases of `test_learner_record_write.py` pass **unchanged** through the seam bound to
     the ledger (§6.2 row 11): a failure there is a code error, not a spec change.
3. **Tests of moved code.** P5a (N1): `test_learning_signal_finders.py`, `test_moment_pointer.py`,
   `tests/unit/services/test_chain_ranking_service.py` and `test_playbook_pilot.py:1622` re-point the `leech_fact` import
   to `learning_signal_texts` and follow the `DAY_TASK` rename; `test_playbook_pilot_learning_return.py` builds, in the
   file, the three-part world it took from the deleted `test_learning_clock_service` (`:14`: a project store, a
   workspace, users; no assertion changes) for the one PR it still lives. P6: of the 8,307 lines that import only kept
   domain modules, the tests of the moved modules (≈ 4,100 lines) move under `tests/unit/coaching_types/learning/`; the
   host tests (≈ 4,200 lines) stay and re-point one import. P7: 3,402 lines and the moved learner cases (**as built:** the four
   service test files, 1,151 lines, by `git mv`, and the `learner_record` cases of `test_project_catalogue_tools.py`,
   334 lines, into `tests/unit/coaching_types/learning/test_learner_tool.py`; the learner cases of `WorkspaceService`'s
   tests move with the cut in P8). A file whose
   only change is its import path is self-authorized; every other adaptation (`CallOpening`, `VoiceBinding`,
   `CallFileSource`, `CallLocalTool`, the open card registry, `pack_files`, the rebuilt world) goes in a
   `test(mechanical): …` commit the reviewer reads for unchanged assertions. P1's move of the import collector out of
   `test_req_arch_01_hexagonal_isolation.py` is such a commit.
4. **Tests superseded** (P16: Learning's own suite and `words_ledger_service` replace the learner cases of
   `WorkspaceService`): each retired test is listed with the test that now covers it; the reviewer checks the cover
   asserts at least as much and no coverage floor fell.

**New tests in the cleanup.** P5b2: the rules are taken from the ledger whoever calls (a `read_registry` with no
argument keeps a broken clock apart; the fold's add starts it); the loader refuses a `rules:` it cannot resolve and
rules that fail the protocol; a toy rules module under `tests/` resolves like Learning's; `len(STEP_DAYS)` matches the
step bound in Learning's rules; wall rule 7. P2: the
`serve_list` kind's filters, cap and answer texts (§6.6) over a config with no Learning name in it.

**Coverage floors.** P5a, P5b1 and P5b2 delete well-covered code and P9–P15 add dark code; a layer floor
(`scripts/check_coverage_layers.py`) may fall. It is lowered only in the PR that needs it, with a reason and the
reviewer's word.

### 6.6 P2's call-local tools and the call-config compatibility

`VoiceSessionService` runs in the relay (`relay_main.py:206`, `:241`), a separate deploy unit built in a parallel branch
of one build (`docs/07_deployment/README.md:96-99`); tutor calls bound to PoC projects still exist in P2. "Answers
generically" (ruling 5 of d3) is two kinds, defined in `src/domain/call_local_tool.py`:

| Kind | Config carries | The relay does | Today's tool |
|---|---|---|---|
| `serve_list` | the declaration; the list's day; the items in serving order (weakest first), each with a key and its fields; the filters, each an argument name, a field and a match kind: `folded` (equal ignoring case and runs of spaces: today's `topic`) or `days_back` (a whole number N ≥ 0; the item's date on or after the list's day minus N: today's `days`); a cap per answer; and the answer texts by outcome | answers a call in today's order of checks, each outcome with its text from the config: no items; a bad argument (`days` not a whole number ≥ 0); no item in the `folded` filter's value (the text lists the values the items hold, each once, as today's areas); none in the `days_back` window; every match already given; else the matches not yet given, at most the cap, followed by the "more left" or the "none left" text. The session remembers the keys it served (folded), never serving one twice in a call | `learnt_phrases` (`voice_learnt_phrases.answer`, its six texts `:211-237`) |
| `collect` | the declaration, the fields to parse, a fixed acknowledgement text | parses the call's arguments against the fields, answers the acknowledgement, collects the parsed notes in the call's state, and forwards them with the call at its end, as today (`voice_session_service.py:1035-1048`) | `lesson_note` |

**Compatibility across the two deploy units.** The config keeps today's keys and tool names (`tutor_learnt`, the
`learnt_phrases` and `lesson_note` declarations) and gains `call_local_tools` beside them. P2's relay reads
`call_local_tools` when present and today's keys otherwise; P2's main service writes both. P8, after both units run P2,
stops writing the old keys. So either unit can be a release ahead of the other without a call losing its tools: the
relay reads the config key by key (`voice_session_service.py:487`) and ignores a key it does not know. **As built
(P8):** the main service writes `call_local_tools` only, the relay reads it alone (`call_local_tool_legacy.py` and the
old-keys path deleted; a config with only the old keys has no call-local tool), so the relay must run P2 or later
before the main service runs P8; a P8 relay beside a P2-P7 main service reads the key those write too. Since the
relative-date filter, the folded match and the six answer texts travel in the config, the kept tests
`test_voice_learnt_phrases.py` and `test_voice_session_learnt_phrases.py` change only mechanically (the config's shape,
in a `test(mechanical)` commit); their assertions, texts included, stay (P18 deletes both with the list they tested).

### 6.7 Build-time verification

d4 is the last paper round. What a reading of the code can still miss at the import level (a module-level import in a
test helper, a re-export, a reader of a deleted field) is caught when each cleanup PR is built, not by another review:
1. **Before a cleanup PR is opened**, its branch is checked against a fresh AST import graph of that branch (the
   collector of `tests/support/arch_imports.py`, P1, run over `src/`, `scripts/`, `tests/` and the root entry points):
   no module imports one the PR deletes, every test file whose top-level imports reach a deleted module is in the PR's
   lists (§6.5), and the PR's changed non-test lines are under 1,500. The result goes in the PR body (the graph's size,
   the deleted modules, their importers: none).
2. **CI is the gate:** pytest's collection over the whole suite (a file that fails to import fails the run) and the
   startup boot tests (`tests/unit/test_main_boots_offline.py`, the composition graph's build, the pilot with its
   overrides on) must pass. A PR that is red there is fixed in the same PR, by the rules of §6.5; its lists in this RFC
   are not re-reviewed.
3. **Attribute readers** the import graph cannot see (`project.clock`, `container.learning_silence`) are caught by
   mypy (strict on `src/domain` and `src/ports`, `make typecheck`) and by the boot tests; §6.1 lists the ones found.

## 7. Enforcement tests

What keeps the platform general is tests that fail on a regression, not care.

### 7.1 The import wall

`tests/unit/architecture/test_arch_coaching_wall.py`. The AST import collector and resolver now private to
`tests/unit/test_req_arch_01_hexagonal_isolation.py` (`_collect_imports` `:85`, `_resolve_module` `:53`) move to
`tests/support/arch_imports.py` (P1, in a `test(mechanical)` commit, since it edits an existing test file), so
REQ-ARCH and the wall share one resolver (AR §2.4). The wall also scans
`importlib.import_module` and `__import__` calls with a literal under `src/*/coaching*`; `TYPE_CHECKING` imports are
excluded, as REQ-ARCH excludes them.
1. **(P1)** `src/domain/coaching/**`, `src/services/coaching/**`, `src/infrastructure/coaching/**`,
   `src/ports/coaching_store_port.py`, `src/adapters/firestore_coaching_store.py`,
   `src/ports/coaching_pack_store_port.py`, `src/adapters/firestore_coaching_pack_store.py` and
   `src/domain/coaching_hooks.py` never import `coaching_types` or a module on the Learning list;
2. **(P1)** a type package imports from the kernel only `src.domain.coaching.api` (domain, services and infrastructure
   alike), and never another type package. This closes the gap REQ-ARCH-22 leaves open: it compares only the first
   path segment after `services/` (`:961-998`), so `coaching_types/learning` → `coaching_types/fitness` passes it;
3. **(P8, with nothing allowed; ruling 6)** no file outside `src/composition/`, `src/*/coaching_types/<own type>/` and
   `tests/` imports a type package or a module on the Learning list;
4. **(P1)** inside `src/services/coaching/`, one direction: `engine_reader`, `day_tick_task`, `day_task` and
   `reminder_gate` never import `write_service` or `sitting_service`; `write_service` never imports the engine modules;
   the store is reached only through the port; `settle` and the inbound contact are the only writes the reader's
   callers run before it;
5. **(P1)** every kernel name a type package imports is in `api.py`'s `__all__`; `api.py` imports nothing outside the
   kernel;
6. **(P1)** outside `src/composition/`, the kernel, the types and `tests/`, a file may import from the kernel only
   `src.domain.coaching_hooks` (AR F17);
7. **(P5b2) one plug-in import.** A computed import is invisible to the AST walk, so the host gets exactly one, named:
   the template loader's `importlib.import_module(f"src.domain.coaching_types.{code}.ledger_rules")`, with `code`
   checked as a bare package name (`[a-z_]+`) that is a folder under `src/domain/coaching_types/`. Any other
   `importlib.import_module` or `__import__` with a non-literal argument in a file outside `src/composition/`, the
   types and `tests/` fails the test, and every `ledger_rules` module imports only stdlib and
   `src.domain.project_template`. So rule 3 keeps its meaning: the host names no type and depends on no type's code;
   a type plugs its ledger format in by data.

Rules 1, 2, 4, 5 and 6 hold vacuously until their paths exist, so nothing is ever written against them.

### 7.2 No type-certain name in the kernel (P1)

`tests/unit/architecture/test_arch_coaching_no_type_literal.py` bans, in the kernel paths of rule 1, only the forms
that are certainly a type's (ruling 1, AR F1): each registered package's `ProjectType` member (`ProjectType.LEARNING`),
string literals that start with a package id and a colon (`"learning:`), the type's step ids, and imports of its
package. It never bans a bare word: `"learning"` is also the general module's name, `LEARNING_TOOL` and a memory
domain. The host's per-type tables (§6.4) are outside its scope.

### 7.3 The import-cycle test (P1)

`tests/unit/architecture/test_arch_no_import_cycles.py` over `src/` (none exists today; AR F22), on the shared
collector, so `TYPE_CHECKING` imports are excluded as REQ-ARCH excludes them. Its allowlist may only shrink and is
**seeded from today's real runtime cycles**, the four groups the verification found (ruling 6 of d3): a 13-module
`drive_*` domain group; `drive_parser` with its capture, child and readers modules; `fact_search_lists` ↔
`fact_search_rank`; `complexity_settings` ↔ `user`. The `learning_signal` ↔ `playbook` pair is not a cycle there:
`playbook.py:45` imports `learning_signal` under `TYPE_CHECKING` only. The kernel and type packages are born without
cycles, and no coaching PR adds a group.

### 7.4 The toy type (P9)

`tests/fixtures/coaching_types/toy/` (data and code), registered only in tests, not a `ProjectType` member. It
exercises every kernel feature a shipped type uses, with values different from Learning's, and no feature that no
shipped type uses (TR): four attributes (one `keyed: open`, one with `anchor_values`), two evidence kinds (one a
quote), one due kind and one card, one page and a `page_by`; one check kind with its mapping; two decision steps (one
that moves the frame without goals, one that exits to `goals`); one milestone of its own with a checker input, and one
kernel milestone turned off; one break kind of its own with `practice: none`; two boxes with different `activity` and
`presence` and one origin override; one opener through the sitting interface, and two sittings of one box in one day;
the kernel's rule of a line, and a sitting's plan with its state, by declarations alone;
a fact provider with one typed fact and a `return_sign`; one `after_write`; one client wait; one policy override.
**The kernel suite runs on the toy only** (`tests/unit/coaching/`), uses a type only through its descriptor, and
never names a Learning kind, so a Learning change can never fail a kernel test. **Learning has its own suite**
(`tests/unit/coaching_types/learning/`), which also runs Learning's descriptor through the kernel's public behaviour
(a day plan, a sitting, a summary) as its acceptance.

### 7.5 Startup validation (P9)

`tests/unit/coaching/test_coaching_descriptors_validate.py`: every shipped descriptor and the toy validate clean; one
negative fixture per refusal of §5.5.10; composition refuses to start on any problem
(`tests/unit/composition/test_coaching_setup_refuses.py`).

### 7.6 Stored names and fields frozen (P9, frozen at P18)

`tests/unit/coaching/test_coaching_stored_names_frozen.py` compares every stored name (collections, envelope fields,
kernel attribute keys, kinds by namespace, entry key shapes, origins, and every typed field's name by attribute,
evidence kind, box, line and record kind; since P16a a shipped type's steps, dues, milestones, boxes, closers, facts and
pack parts too) with `tests/unit/coaching/stored_names.golden`. From P18 a line may be added; a
changed or removed line fails, also when code and golden file are changed together: `stored_names.frozen` keeps the lines
as they stood at the switch. Renaming a stored name is then a migration, never an edit. The run line is a log line
and is not in the file.

### 7.7 The rest

- **Store kit** (P10): the port's behaviour over the in-memory fake and the Firestore adapter alike, on the test
  database by `make test-cloud`; it includes the 64 KB shard test, the anchors (a superseded record is never an anchor;
  same-day order by `at`), create-only collisions, the claim's states (a released claim retaken, a started claim never
  rerun), the client-day count across two programmes, and **the read count of one `facts()` call** on the three-year
  fixture.
- **Never erased:** the existing TTL registry test covers the adapter; a scan of the port and the adapter finds no
  `delete` call.
- **Locked user:** the `/worker` blueprint already refuses an inactive user for every task whose payload names one
  (`src/web/main_service_routes.py:40-52`); `coaching_day` names its user, so it is covered; the tick has no user in its
  payload and filters inactive users itself (a test).
- **Generation tools** (P12): two run kinds of one generation send identical tools.
- **Awaited side effects** (P11): `after_write` is awaited inside the tool call.
- **The step field** (P11): a call without `step` is refused; every item of a batch gets its `by`; intake's exit
  write is refused while a placed belief has neither a value nor `not_shown`; conclusions are read from exit writes
  only.
- **Anchors and progress** (P12): the same records give the same section; the anchor line says "shown above" or "NOT
  in this conversation" from the visible skill names, on chat runs only, never in stored history; across a fold (a
  fake generation change) every turn still carries the anchor and the progress; a re-intake's window starts after the
  last exit write; the thread note stays shown under the coaching summary; `visible_skill_names` finds a project's
  `Tool result:` line.
- **Spoken turns** (P7, P16): a spoken turn's word result is refused; a kept call's account is not.
- **Arity:** `WorkspaceService` never passes 12 (P3 swaps, P5b1, P5b2 and P7 remove; **as built:** P8 removes
  `project_mode`); `ProjectCommandService`, Smart's
  `UserAgentFactory` and `VoiceSessionService` gain no parameter; the cap test needs no change.

## 8. Migration, rollback and the gap

### 8.1 No data migration

The kernel's store is new; nothing old is converted (D6: no data is migrated from PoC Learning projects; a new project starts empty; an import script is out of scope).

### 8.2 The Learning PoC, the gap, the one-way doors

**Existing Learning projects are archived before P5a**, by `$project close`, with their leftover reminders cleared (ruling
15): reminders bound to an archived Learning project are deleted with it, in the same step, since the gate does not
exist yet. Both are deploy preconditions of P5a. A closed Learning project keeps its files, readable; from P5a (P4 builds the refusal,
P5a sets Learning's `coaching: true`) a reopen of an archived Learning project is refused with a reason, because its type is a coaching type whose descriptor is not registered. Since P18 the type is registered and such a
project is refused for its own reason: it has no programme root, so it has no course to go on with.

**The gap (D7, decided).** Learning is unavailable between P5a and P18; no interim path is built. Other projects are untouched.

**Old fields read safely.** `Project.clock` (P5a) and `Project.learning_session` (P5b1) join `_drop_retired_fields`
(`src/domain/project.py:382-388`), so the archived record still validates. The kernel's own reads are rollback-safe from
P10 (§5.2.8): nothing is added to an existing record, an unknown field is ignored, an unknown kind is skipped with a log
line.

**What rolls back and what does not.** Each PR before P5a and each kernel PR rolls back by redeploying the previous
revision: the kernel's records stay and are ignored by older code (dark until P18). P2's call-config change rolls back
in either unit alone (§6.6). A rollback of P13 leaves the new job firing `coaching_day_tick` at older code, which
answers 400 (an unknown task type, harmless): the rollback note says "pause the job" (`gcloud scheduler jobs pause`).
The old job is deleted by hand **before** P5a's deploy, since the P5a tree has no lines to recreate it and the old task
no longer exists. Two doors are one-way:
1. **P5a** (the clock deleted, the gap starts). Rolling back the revision restores the code, but the live job is
   deleted and existing Learning projects are closed; a rollback across it is not planned. P5b1 rolls back to P5a, P5b2 to P5b1.
2. **P18** (the switch: the first new project created). After it, a rollback to before P13 stops the client's day run; the
   store keeps everything, and the next deploy resumes from it. Taking the registration alone back closes the door for new
   projects and leaves the ones that exist: their files and channel work, their course stands still until it returns.

## 9. Failure modes

| What fails | What happens | Where |
|---|---|---|
| The store read at run start | the summary says "record not read"; the run goes on with the project's files; no write is attempted | §5.3 |
| The fact provider | "dues not computed" in the summary; the kernel's own dues still show | §5.5.8 |
| `after_write` (the stage mirror) | logged; the write stands; `settle` replays it the next day | §5.5.8 |
| The day tick for one project | logged and skipped this hour; the next tick tries again; the claim is not taken | §5.4.1 |
| An enqueue after the claim | the claim is marked `released` and the next tick takes it again | §5.4.1 |
| A fact read in the day task | 500 before any turn starts; the claim goes back to `claimed`; the queue retries | §5.4.1 |
| A day task re-delivered after its turn started | it finds `started` or `sent` and ends 200: one lost beats one doubled | §5.4.1 |
| Two writes on one projection document | the transaction retries; the loser re-reads | §5.2.6 |
| A shard near 1 MiB | never reached: closed entries beyond 50 leave the document; a test caps a document at 64 KB | §5.2.6 |
| A gate page over 100 KB | never: windows of at most 100 KB, "window k of m" | §5.3.3 |
| Startup validation | the service does not start; the deploy's health check fails, the old revision keeps serving | §5.5.10 |
| The plan checker | the plan stays out of force (I7); the agenda says "plan check failed ×n"; the queue retries, then the coach re-queues | §5.3.6 |
| The reminders gate's read | the fire runs (a held reminder is worse than one extra) | §5.4.7 |
| A crash between the root and the record at creation | a root under no record; the same command repeated completes it | §5.7 |
| The client-day count's transaction | the daily message is not sent, logged; the next day is unaffected | §5.4.1 |
| A call without `step` | refused with the steps the programme may name and its `bound_for`; one repair round | §5.3.7 |
| The coach does not reload a text the fold took | the anchor line says it is NOT in the conversation, on every turn; a write by that step gets a `Tool note:`; the run line counts lines without a load; code delivery (§14) closes it | §5.3.7 |
| The coach does not write as it goes | the answer is lost at the next fold unless the thread note carries it; intake cannot exit with a belief unplaced; the rehearsal measures recall | §5.3.7 |

## 10. Alternatives rejected

- **Keep the Learning PoC running beside the kernel (dual mode), with a store mark per project**, or only until the
  switch. Not built (D3, D7): an interim path that keeps PoC projects running until P18.
- **One current-state document per programme.** A long course meets the 1 MiB limit; sharded by attribute (§5.2.6).
- **Anchors read from the log on every run** (d1). Every run would re-read a growing log; anchors are a small
  projection (§5.2.5).
- **Build Learning first, extract the kernel later.** Every Learning-shaped name would then be a migration; the toy type
  forces the kernel to be general before Learning exists (kernel concept R9).
- **A port per extension point.** Eight ports with one implementation each break the host's rule ("a port is
  justified when there are 2+ implementations"); the descriptor is data and pure functions, and only the store is a port.
- **The kernel tool opens the lesson.** The concept's rule is that the kernel tool opens no sitting; the start slip is
  the type's tool op through the sitting interface (§5.6.2).
- **Reuse the learning clock's job for the day tick.** Its name is Learning's, and deploy never deletes a job: a new
  job with a neutral name is cleaner than renaming one (§5.4.1).
- **The day run inline in the tick** (TR). One job deadline of 180 s cannot hold every programme's turn; the fan-out
  stays (ruling 19).
- **Code-made reminders from agreed dates** (d1). A two-system sync for a harm the gate now avoids without knowing
  who made a note (§5.4.7).
- **A dynamic mode vocabulary and contour by package id** (d1 §6.2). A widening the launch does not need, and a risk to
  reading archived records outside the main process (§6.4).
- **A placeholder pass for text switches** (d1). Texts name the policy; the summary carries its value (§5.5.6).
- **The model loads a step's text when it thinks of it, with nothing on the turn** (d4.1's reading). It works for
  the evening it is loaded and fails after the fold; nothing tells code it failed (§5.3.7).
- **A step slip, a record the coach opens and code closes** (d4.2). It mirrored what `bound_for` and the agenda
  already say, added a protocol the model must remember, could disagree with the agenda and lose a conclusion
  mid-batch, and was a stored kind frozen at P18 (`rulings_rfc_d42.md` R2). The required `step` field gives `by`
  without it.
- **`phase` as the step at work.** A step writes `phase` at its exit with `bound_for` (concept §3) and a check may not
  take the phase; one value would mean both "concluded" and "at work".
- **Step texts as `resources/` files.** `use_skill` loads only catalog skills, and a file opened with `open_file` gets
  no visibility check; the texts are system skills scoped to the type.
- **A per-type checklist for every step.** Only `start` and `intake` gather over turns without a gate page; checks
  read their gate pages.
- **Code delivers the step's text in this RFC's launch.** The owner's ruling: the anchor line first; delivery is
  designed on its own before the lesson level (§14), for step texts alone (§5.3.7).
- **A plugin loader that finds type packages by scanning folders.** Composition lists each type in one line; a scan
  would hide the wiring.

## 11. Mismatches resolved

X1–X26 are the build plan's (`build_plan.md` §1, between the three Learning designs); X27–X42 were found by d1;
X43–X50 by d2's critics; X51–X60 by d3's verification and the pack session. PR numbers are d3's (§13).

| # | Mismatch | Resolution | Where |
|---|---|---|---|
| X1 (high) | a lesson opened on the tutor's first write citing a line | a lesson opens only on the start slip, a fallback opener (phrase add, sheet) or the call review's sent-call opener, through the sitting interface; never on a write | §5.5.5, §5.6.2 |
| X2 | a "line run unknown" kind | none: the line run is the box rule's (`unknown` is an outcome, not a due) | §5.4.3, §5.6.1 |
| X3 | two index shapes | anchors are a projection; one composite index for history and rebuild only | §5.2.5 |
| X4 (high) | `is_store_project`, and a failed read in the tick | no mark: a project is coaching when its type's descriptor is registered; a failed read skips the project this hour, logged. The gate's failed read lets the fire run | §5.4.1, §5.4.7 |
| X5 (high) | the status needed before the engine | status is pure kernel domain in P9, its first day from the root's `start_on` | §5.4.5 |
| X6 (high) | plans and the first pages after launch | in the launch basket (P12, P14) | §13 |
| X7 (high) | a milestone plan in force unchecked | I7 lands with plans (P14), the checker before the switch (P15); the first unit plan runs `under_check` (PP-34) | §5.3.6 |
| X8 | the first plan never queued | moot: the checker ships before the switch, so every pending check is queued as written; no one-off script | §5.3.6 |
| X9 | agenda and checker timing | the agenda in P19 (by day 7 of a programme); the checker in the launch basket (P15) | §13 |
| X10 | the unit end never due when lines run out | the unit end is also due when the unit plan has no next line and no unit end for the attempt | §5.4.3 |
| X11 | a failed check had no agenda line | "plan check failed ×n", ended by findings; the queue's retries, then the coach's `set attribute=plan_check status=retry` | §5.4.3, P15 |
| X12 | the daily message counted twice | the limit counts only the daily message, once, in `coaching_client_days`; reminders are never counted | §5.4.7 |
| X13 | one silence return ever | entry keys `brk-N`, `silence:<last active day>`, `sittings:<last sitting day>` | §5.4.6 |
| X14 | two forms of the close | one: Learning's `lesson close` op, or the lesson sheet | §5.6.2 |
| X15 | intake as a run kind | the origin is `intake` when the line is `trial`, else the run kind | §5.6.2 |
| X16 | the live clock repointed | no repoint (the clock is deleted); the kernel tick reads `availability:window` | §5.4.1 |
| X17 | a reminder run with no lesson in plain words | the next line's `what` through `signal_value`, no ids | §5.3.4 |
| X18 | nothing called the day-end close at launch | `settle(day)` and the inbound contact run explicitly before every read | §5.3.2, §5.4.2 |
| X19 | PP-46 a policy and a correctness rule | the rule is code; PP-46 stays a criterion read by no code | §5.5.6 |
| X20 | PP-50 and PP-21 amended too late | both ship with the launch texts (P17) | §13 |
| X21 (high) | store variants of every shared text | moot: one text set, no mark (D3) | §5.6.3 |
| X22 (high) | the pack's can-dos after the first course started | the can-do lists land before the switch (the pack session in parallel); no copy-upgrade step | §5.5.7 |
| X23 | `records_on(kind, since)` with no index | one collection per code kind, queried by `on` or key; each PR lists its queries | §5.2.2, §5.2.5 |
| X24 | `return_entry` pure or a writer | pure `return_entry(facts, contact)` plus `ReturnService.enter` | §5.4.6 |
| X25 | sizes counted twice | counted once, moves and deletions apart | §13 |
| X26 | references to superseded drafts | this RFC replaces the four designs | header |
| X27 | the prompt prefix version cited at `:22` | `PREFIX_VERSION` is in `src/services/project_prefix_service.py`; P18 raised it from 2 to 3 | P18 |
| X28 | Learning-named RFC and docs | `docs/10_rfcs/COACHING_PLATFORM_RFC.md`, `docs/05_building_blocks/coaching/`, Learning's own `coaching_learning/` map | P1, P16 |
| X29 | the start slip as a kernel `set` | an op of Learning's tool, through the sitting interface | §5.6.2 |
| X30 | REQ-ARCH-22 lets one type import another | wall rule 2 | §7.1 |
| X31 | `WorkspaceService` at the arity cap | `playbook` → `read_roots` is a swap (P3); six Learning parameters leave (P5b1, P5b2, P7; **as built:** P8 for `project_mode`) | §5.7 |
| X32 | the day-task hook as a host call | not a hook: composition registers the day tasks | §5.7 |
| X33 | the type's tools had no path into Smart | hook 2 `project_tools` per generation; handlers bound per run by hook 1 | §5.5.8, §5.7 |
| X34 | the day claim on `Project.clock` | a create-only claim record in the store with states | §5.4.1 |
| X35 | the return pace as a kernel attribute | `learning:return_pace` | §5.6.1 |
| X36 | reusing the learning clock's job | a new job; the old one deleted by hand before P5a's deploy | §5.4.1, §8.2 |
| X37 | one `contact` kind for two facts | `contact_sent` and `fire_silenced` cut; `contact_in` (the client's) and the client-day count (ours) | §5.2.2, §5.4.7 |
| X38 | one current-state document against 1 MiB | sharded by attribute and by key | §5.2.6 |
| X39 | a mode at creation; the stage in the store | the creation mode is the initial mirror; the mirror's marker in the store, no field on `ProjectModeEntry` | §5.6.2 |
| X40 | a PoC Learning project live when its code is deleted | P5a's precondition; a reopen refused host-side from P4 | §8.2 |
| X41 | type literals in host files | only the rows the type needs change (§6.4); the literal test scans the kernel for type-certain forms | §6.4, §7.2 |
| X42 | a Learning-named run input shape | `DAY_TASK`, with its two readers (P5a) | §6.4 |
| X43 | `LEARNING_TOOL` read as the type's | it is the general module's tool; kept | §4.1, §6.3 |
| X44 | P4's template change failed startup (`_TYPE_ROLES`, `STAGE_TABLE_TYPES`) | the tables change in the same PR (P5b2) | §6.3 |
| X45 | kept modules import deleted ones; `record_call_day`, `last_learner_turn_at` missed | P5a, P5b1 and P5b2 edit them; listed from the closure and checked by an independent AST walk | §6.1, §6.3 |
| X46 | the relay process cannot call a hook | `CallLocalTool` in the call config (P2) | §5.6.2, §6.2 |
| X47 | one sitting record per box per day against two lessons in one day | a sequence number per box per day | §5.3.2 |
| X48 | the client day from window start to window start | the local day with a fixed cutoff hour | §5.4.1 |
| X49 | no record of their own contact | `contact_in` per day and origin | §5.4.5 |
| X50 | the ladder counted pause days | silence counts from the span's end; the welcome is ladder day 0 | §5.4.5 |
| X51 | `MOMENT_EVENT_OVERRIDES` names `LESSON_OPEN` and three deleted cards; the pilot refuses a missing entry, so the deployed service would not start | the four entries leave in P5b1, the same PR | §6.1, §6.3 |
| X52 | row 11: the kept `learner_record` adds words through the fold's own edit code | the word seam: `apply_record_edit` and `read_registry` take the initialiser and the row check from their caller | §6.2 row 11 |
| X53 | three composition files import deleted modules; the `TemplateOf` alias lives in the deleted clock service | edited in P5a, P5b1 and P5b2; the alias moves to `project_template.py` | §6.1, §6.3 |
| X54 | "answers generically" undefined for two unlike call-local tools; the relay and the main service deploy apart | two kinds, `serve_list` and `collect`; both config shapes for one window | §6.6 |
| X55 | the cycle allowlist seeded from a `TYPE_CHECKING` pair | seeded from the four real runtime groups | §7.3 |
| X56 | the tutor block read a profile that P5b2 deletes | the read goes in P5b2; from P16 the feed fills the block from the store's facts | §6.3 |
| X57 | the `writer: tool` refusal placed in P4 and in P7 | P4 only; P7 deletes the then-redundant `_TOOL_ROLES` entry (**as built:** not redundant in P7, it still sources the learner tool's registries and protects `topics.md`; P8 deletes it, the type's `template.yaml` declaring the registries; `writer: tool` on `topics.md` stays in P16) | §5.7, §6.2 row 9 |
| X58 | "registered" before any registry exists (P4) | `registered_coaching_types` on `ProjectPackages`, Learning since P18 | §5.7 |
| X59 | VL10 concluded only for the next half-level | S9 concludes the current and the next half-level (pack point 2) | §5.6.4 |
| X60 | D10's "every cell met" with no definition of met | `learning.cell_met_share` (0.6), below the placed half-level assumed (pack point 1) | §5.6.4 |
| X61 | the leech's fact line (`leech_fact`, `_LEECH_FACTS`) lives in the clock texts P5a deletes | moved unchanged into `learning_signal_texts` in P5a; its four tests re-point an import | §6.1, §6.3, §6.5 |
| X62 | two readers of `Project.clock` unlisted (`learning_silence.py:94-95`, `learning_signal_reader.py:128`) | both edited in P5a | §6.1, §6.3 |
| X63 | five test files placed in P5b fail at collection in P5a | moved to P5a; a top-level importer goes with the deleting PR | §6.5 |
| X64 | the word seam passed per call misses the fold and the other readers of `words.md` | bound to the ledger: `LedgerRules` and `LedgerFile.rules` in the host; the words line's format in Learning's `ledger_rules.py`, resolved by the loader from `template.yaml` (d4.1); the fold's tests untouched | §6.2 rows 1, 11, 12, §5.6.2, §7.1 rule 7 |
| X65 | `service_container.py:543` unpacks the 3-tuple; its attributes at `:148` | both edited in P5b2 | §6.1, §6.3 |
| X66 | P5b ≈ 2,500 changed non-test lines, over 1,500 | split into P5b1 (≈ 1,400) and P5b2 (≈ 860) | §6.3, §13.1 |
| X67 | `serve_list` lacked the relative-date filter, the folded match and the six answer texts | the config carries all three | §6.6 |
| X68 | import-level misses found only by review rounds | a fresh AST graph per cleanup branch; CI's collection and boot tests gate | §6.7 |
| X69 | d4 put the words line's format in a host module, so FSRS would edit a host row | the format on the type's side; one plug-in import in the loader, pinned by wall rule 7 | §6.2 rows 1, 11, 12, §7.1 |

## 12. Where this RFC departs from the concept, and what it decides

### 12.1 Departures, with reasons

Departures from the kernel concept (CK d3) and the Learning concept (LT d3). AR's nine unlisted differences (U1–U9) are
each here: listed and justified, or removed (ruling 25).

| Concept | This RFC | Why |
|---|---|---|
| the day tick on the existing clock job (CK §10.2) | a new job `alek-bot-dev-coaching-day` | the old name is Learning's and deploy never deletes; a rename would leave the old job firing |
| the hooks contract inside the kernel package | `src/domain/coaching_hooks.py`, outside it | host files must not import the kernel package; wall rule 6 |
| one bundle of seven hooks | eight host-called hooks (`prompt_parts` and `fold_records` came later), each injected alone; the day tasks registered in composition | interface segregation; the cap (AR F14, F18) |
| the run-start hook answers the summary and cards | also the return gap and the run's handlers; the declarations come from `project_tools` once per generation | Smart has no other path for a type's tools; the prefix is frozen per generation (ruling 23) |
| nine extension points | eight: `texts` folded into `steps` and `boxes` | its content was resource ids those points already carry (ruling 20) |
| switches with text substitution (CK §7, §8.7) | policy overrides as a Python mapping; texts name the policy, the summary carries its value | ruling 20 |
| one sitting record per box per client day (CK F6) | a sequence number per box per day | an intake day holds a trial lesson and a first lesson (ruling 12, HR M1) |
| the client day from window start to window start (CK §5.1) | the local day cut at `day.cutoff_hour` | with the window start as the day boundary, a morning lesson would fall into the previous day (ruling 13, HR M2) |
| anchors read from the log | a small anchors projection | no run re-reads the growing log (ruling 21) |
| silence from evidence and sittings | from `contact_in`, any inbound contact | as today's code; practice-only weeks are not silence (ruling 8) |
| the ladder over pause days | from the span's end; the welcome is day 0 | PP-12 as decided (ruling 9) |
| break kinds with `check_ons`, `ends_on`, `return: replan_first` | the shape open; those fields not built | no shipped type uses them; additive later (ruling 18) |
| agreed dates make their reminders (CK, line 216) | no code-made reminders; the gate holds only closed projects and reminders made before a pause | ruling 10 |
| the contact limit over all course contacts, per programme | the daily message only, per client across programmes | ruling 10, 14 |
| `fire_silenced`, `contact_sent`, the stale-write flag, a kill switch | not built | ruling 18 |
| the long-lived run line (CK d2 estimate) | Cloud Logging only | ruling 18 |
| erase (PP-37) built | designed, built on his word | ruling 18 |
| an as-of view | none; `history` kept | rulings 18, 19 |
| the checker after launch | before the switch | ruling 20; no one-off script |
| the course seed (LT §1, U7) | the kernel's `pack_copy` at the copy points | one copy mechanism for every type |
| the client-facing concept page (LT, U8) | `for-client.md` | neutral kernel naming |
| due-kind table (U4) | adds `plan_check_failed` and the "no next line" start of `unit_end_pending` | BP X10, X11 |
| the golden file with the first kernel PR (U9) | filled in P9, frozen at the switch (P18) | before anything is stored a rename is a correction (AR F31) |
| VL10 concluded only for the next half-level (node contracts d9) | S9 concludes the current and the next half-level | a move would leave can-dos that can never be concluded (pack point 2) |
| D10's level row asks every counted cell met, met undefined | `learning.cell_met_share` 0.6; can-dos below the placed half-level assumed | a product parameter, set as a process policy with a default (pack point 1) |
| an attempt (E8) without its prompt kind or pack version | a typed `prompt`; a code-filled `pack_version` on every evidence kind naming a pack id | PP-22's two prompts checkable by code; two frames may hold two wordings of one id (pack points 3, 4) |
| the learner's language and first language in the profile ledger | `learning:language` and `learning:first_language` in the store, the first set at intake | the profile ledger is deleted; `part_for` and the tutor read the first language (pack point 5) |
| the pack's format left neutral (LT §2) | markdown lines, a YAML manifest, an add-only `ids.lock` | a diff reviews the files; today's parser reads the line; a course reads its copy's records (pack point 9) |
| `Project.clock` and `learning_session` readable during a dual period | retired at P5a and P5b1 through `_drop_retired_fields` | D3 |
| no rule between types | the wall bans a type importing another | REQ-ARCH-22 would allow it (X30) |
| **Removed in d2** (now as the concept says): I10 kept a no-why write as a flag (U1); I2's second same-day value (U2); the host per-type tables rewritten (U3); the RFC's `covers:` naming Learning's paths (U5); `client` in stored names and `Agenda` (U6) | refused (I10, I2); only the rows the type needs (§6.4); kernel paths only; `answer_text`/`asked_text`, `date_passed`, `CoachingAgenda` | rulings 24, 7, 26 |

### 12.2 Decisions where the concept is silent

- The projection sharded by attribute and by key, `CLOSED_KEPT` 50 a constant (§5.2.6); the anchors inside the
  projection documents (§5.2.5).
- The collection names, one collection per code kind, the three small documents and the counters per kind (§5.2.2).
- The day claim forward-only and create-only, with `state` and `attempt` (§5.4.1).
- The client day's cutoff at 04:00 by default (§5.4.1).
- The return entry keys (§5.4.6).
- `coaching_client_days` and the lowest limit among their programmes (§5.4.1).
- The write tool's name `coaching` and its five ops (§5.3.1); the required `step` field and `by` from it, the exit
  writes, the computed step at work, the progress section, the anchor line with the visible skill names (§5.3.7); re-run keys for `plan` and `observe` (§5.3.1).
- The page folder `client/`, its page names, gate pages in windows of 100 KB by `page_by` (§5.3.3).
- A sitting record's `amendments` for a late report (§5.3.2).
- The plan in force as a value record; `under_check` for the first unit plan (§5.3.6).
- List-entry id prefixes declared per attribute; evidence ids `ev-` (§5.2.3).
- `ProjectType` keeps one line per shipped type; the host's per-type tables keep naming types (§6.4).
- The neutral `CallLocalTool` shape for the relay (§5.6.2).
- The template flags `coaching`, `status_owner`, `mode_owner`, `writer: tool` (§5.7).
- The coaching store as the data export's twelfth source, no protocol (§5.7).
- Learning's registration lands in P18, so no Learning project can be created between P5a and the switch; until then
  "registered" is the `registered_coaching_types` set on `ProjectPackages` (§5.7).
- The word seam bound to the ledger, the format on the type's side: a generic `LedgerRules` protocol and
  `LedgerFile.rules` in the host; the words line's format and rules in Learning's `ledger_rules.py`, named by
  `template.yaml` and resolved by the template loader through the one plug-in import of wall rule 7 (§6.2 row 11,
  §7.1). The fold may add a word, never a clock field (§5.6.2).
- The `TemplateOf` alias in `project_template.py` (§6.3).
- The two `CallLocalTool` kinds, the `serve_list` match kinds `folded` and `days_back` with answer texts in the
  config, and one release of both config shapes (§6.6).
- P5 in three PRs (P5a, P5b1, P5b2), each under 1,500 changed non-test lines, each built against a fresh import graph
  (§6.3, §6.7).
- The live pack's files and record shapes, and `ids.lock` (§5.6.4).

## 13. Build plan

Sizes are new lines of code + tests, rounded; moves and deletions are counted apart. Every PR follows the host's
rules: a pull request to `main`, CI green, the living docs it touches changed (or "Docs not affected: <doc> — <why>"),
the personal-data review before push, and the reviewer rule of §6.5. "Dark" means deployed but reached by no project.
The kernel PRs P9–P15 depend on P4, not on P5a–P8, so they can be built on branches beside the cleanup; they merge in
the order shown.

### 13.1 Launch basket (before the switch): 27 PRs and the pack's landing

**The cleanup (P1–P8, P5 in three).** Each cleanup PR is built against a fresh import graph before it is opened (§6.7).

| PR | Contents | Depends | Size | Moves / deletes | Tests (§6.5) | Before deploy | Live after | Docs |
|---|---|---|---|---|---|---|---|---|
| P1 Wall | wall rules 1, 2, 4, 5, 6; the literal test; the import-cycle test with its shrinking allowlist; the shared import collector (a `test(mechanical)` commit); the golden file's scaffold | — | 20 + 560 | — | new; one mechanical commit | — | nothing changes | this RFC as `docs/10_rfcs/COACHING_PLATFORM_RFC.md`; a row in `CLAUDE.md`'s map; `docs/05_building_blocks/coaching/README.md`; a decision record `decisions/coaching_platform_no_dual_mode.md` (D1–D7) |
| P2 Neutral splits | `code_signal.py` with the open card registry, `project_turn_keys`, `VoiceBinding`, `CallOpening`, `CallFileSource`, `CallHandoff`, `CallLocalTool` with its two kinds and the both-shapes config (§6.6), the `return_gap_days` argument; `serve_list`'s match kinds and answer texts | P1 | 280 + 370 | moves ≈ 250 | mechanical commits | — (the relay and the main service may deploy in either order) | nothing changes; 11 rows clear | `project_channels/ENGINEERING.md`; the voice companion page |
| P3 Hooks seam | `coaching_hooks.py` with hooks 3 and 4 only, the two with a host call site now (their shapes, signatures and no-op defaults); `playbook` → `read_roots` (a swap); the gate parameter on `ExecuteReminderTask`. **As built:** hooks 1, 2, 5, 6 land in P8, the day-run origin and the public Passport writer in P13, `kernel_hooks.py` with the first PR whose composition injects a kernel answer (P12 or P13), since `tests/CLAUDE.md` bans code with no production caller | P2 | 100 + 200 | — | new; mechanical for the swap | — | nothing changes (every hook a no-op) | `project_channels/ENGINEERING.md` |
| P4 Host flags and refusals | the template flags; the `coaching` filter class; the subproject-child refusal; refusal at creation and reopen of an unregistered coaching type, by the `registered_coaching_types` set on `ProjectPackages`; the generic `writer: tool` refusal. **As built:** `coaching: true`, `mode_owner: coaching` (refused by `$project mode` and by the specialist's mode proposal and its save) and `writer: tool`, each with its reader; the `coaching` class in the skill filter; the child, creation and reopen refusals. `status_owner: coaching` and the `coaching` class in the moment filters are not built, since `tests/CLAUDE.md` bans a flag no host path reads: `status_owner` moves to P13, beside the Passport writer that keeps the status line (P13 settles how the fold carries the line through); the moment-filter class moves to the PR that ships the first card written for a coaching type, which fixes its place in the moment-name grammar. Learning's `coaching: true` moves from P5b2 to P5a, so Learning is refused at creation and reopen from P5a, as §8.2 and the P5a row say | P3 | 160 + 260 | — | new | — | nothing changes (no template sets `coaching` yet) | `project_channels/ENGINEERING.md` |
| P5a The clock deleted | §6.3 P5a: the six clock modules, `Project.clock` and its two other readers, the clock and call-day store methods, the job lines and task, `LEARNING_TASK` → `DAY_TASK` with its readers, the `TemplateOf` move, the leech's fact line moved, the scripts, one wiring-ledger line, the five test files that load the clock | P4 | 110 + 230 | deletes ≈ 1,150 + ≈ 1,500 (≈ 1,250 changed non-test lines) | classes 1 and 2, lists of §6.5 (reviewer); class 3 for the leech's import and the rebuilt world (mechanical commits); coverage floors | **existing Learning projects archived, which clears their reminders**; **the old live job deleted by hand** | Learning refused at creation and reopen; **the gap starts**; 1 row clears | `docs/07_deployment/SCHEDULERS.md`; `project_channels/ENGINEERING.md` § 16 |
| P5b1 Session and state block | §6.3 P5b1: the six session and state modules, `Project.learning_session`, the session store methods, Smart's state block, the pilot's branch, `WorkspaceService`'s session ops, `LESSON_OPEN` and `MOMENT_EVENT_OVERRIDES` with the four cards, `playbook_pilot_setup`, one wiring-ledger line | P5a | 60 + 110 | deletes ≈ 1,340 + ≈ 2,700 (≈ 1,400 changed non-test lines) | classes 1 and 2, lists of §6.5 (reviewer); coverage floors | — | the main service starts with the pilot on (a boot test); 7 rows clear | `project_channels/ENGINEERING.md` § 16; `smart_orchestrator/ENGINEERING.md` |
| P5b2 Old ledgers and template | §6.3 P5b2: the three ledger modules, `WorkspaceService`'s ledger branches and four parameters, `workspace_service_setup` with `service_container.py:543` and `:148`, the word seam bound to the ledger with the format on the type's side (`LedgerRules`, Learning's `ledger_rules.py`, the loader's plug-in import, wall rule 7), the template and the host tables, `lang-placement`, the profile read, two wiring-ledger lines | P5b1 | 170 + 230 | moves ≈ 110; deletes ≈ 730 + ≈ 1,000 (≈ 900 changed non-test lines) | classes 1 and 2, lists of §6.5 (reviewer); the fold's word tests untouched | — | Learning refused at creation and reopen; 3 rows clear | `project_channels/ENGINEERING.md` § 16 rewritten |
| P6 Domain moves | the 19 kept domain modules into `src/domain/coaching_types/learning/`, import fixes only | P5b2 | 40 + 60 | moves ≈ 3,700 code + ≈ 4,100 tests; ≈ 4,200 host test lines re-point one import | class 3 (path-only self-authorized) | — | nothing changes | `docs/05_building_blocks/coaching_learning/ENGINEERING.md` (new) |
| P7 Services, tool and ledger moves | the 5 kept services, the learner tool, the learner cases of `WorkspaceService` into `words_ledger_service` (with `project_mode` and `due_today`), the spoken-turn rule into the tool, `wire_learning`; two wiring-ledger lines re-pointed. **As built:** the 5 services by `git mv` into `src/services/coaching_types/learning/` (names kept); the `learner_record` declaration and handler cut into `src/infrastructure/coaching_types/learning/learner_tool.py`, with the spoken-turn rule as `spoken_learning_turn` (Smart still calls it and appends the declaration until P8); the Learning list of `tests/support/coaching_wall.py` emptied; five wiring-ledger lines re-pointed (the ledger keys every moved class by its module path). The words-ledger cut with `project_mode` and `due_today`, and `wire_learning`, move to P8; the `_TOOL_ROLES` entry stays until P16 (§6.2 row 9) | P6 | 200 + 280 (**as built:** ≈ 60 + ≈ 36 new) | moves ≈ 1,450 + ≈ 3,400 (at the review limit: ≈ 750 cut-and-paste lines, ≈ 200 new, the rest renames; **as built:** ≈ 140 code and ≈ 334 test lines cut and pasted, 670 code and 1,151 test lines renamed, ≈ 75 import and path lines) | class 3; mechanical commits | — | nothing changes; 3 rows clear (**as built:** 1, row 18) | Learning's map; `project_channels/ENGINEERING.md` |
| P8 Last host rows | the loader and `TypePackage` generic files; hooks 1, 2, 5 and 6 in `coaching_hooks.py` (`RunStart`, `Feed`, their no-op defaults; moved from P3); Smart's `ProjectRunHooks` pair; `lifecycle` on `ProjectCommandQueues`; `feed` in the call setup; the call config's old keys no longer written (§6.6) and the relay's reader of them, `call_local_tool_legacy.py`, deleted; **wall rule 3 with nothing allowed**. **From P7:** the learner cases of `WorkspaceService` into `src/services/coaching_types/learning/words_ledger_service.py` (with `project_mode` and `due_today`, §6.2 row 29), reached through the hooks pair; `wire_learning` in `src/composition/coaching_setup.py`; Smart's call to `spoken_learning_turn` and its append of the `learner_record` declaration leave with the learner wiring (row 4). Row 9's import of `learner_record_texts` stays until P16, so P8 settles how it meets wall rule 3. **As built:** row 9's entry leaves here (§6.2 row 9: the type's `template.yaml` declares its tool's registries, `TypePackage.tool_roles`, `LedgerFile.tool`); hooks 1 and 2 at Smart's call sites (`RunStart.summary` keyed at the end of the owner's words, `cards` and `return_gap_days` into `pilot.begin`, `handlers` per declared tool; hook 2's declarations on every run of the project, unfiltered by the host; `ProjectRun.skill_names` left empty: the skills and the history are read after `pilot.begin`, which takes hook 1's answer, and their only reader is P12's anchor line, so P12 fills it), hook 5 as `lifecycle(event, project)` answering `Optional[LifecycleRefusal]` at create, close and reopen (§5.7 row 5; a raise propagates), hook 6 as `feed(project, name)` over the host's `VoiceBoundProject` (§5.7 row 6); `WordsLedgerService` cut unchanged from `WorkspaceService`; Learning's parts in `coaching_setup.py` as separate adapters, not one `wire_learning` (ratchet note); the playbook pilot's card registry injected from composition (the pilot imported Learning's `SIGNAL_CARDS`, a rule-3 importer the measurement missed) | P7 | 230 + 340 (**as built:** ≈ 820 added, ≈ 420 removed, of which ≈ 210 the words-ledger cut and ≈ 100 the legacy reader) | — | class 2 for the call setup's cases | — | nothing changes; the last 5 rows clear (**as built:** 7, with rows 9 and 29) | `smart_orchestrator/ENGINEERING.md`; `project_channels/ENGINEERING.md`; the voice companion page |

**The kernel and Learning (P9–P18), dark until P18.**

| PR | Contents | Depends | Size | Before deploy | Live after | Docs |
|---|---|---|---|---|---|---|
| P9 Kernel domain | names, records, envelope, the exit-write list, descriptor (per-step `skill`, exit write, `checklist`; a box's `held`), registry, validation, merge, anchors, status, breaks, ladder, sittings, client day, day plan, facts, due kinds, switches; the toy type; the golden file filled. **As built:** in two PRs, so the stored surface is reviewed on its own. P9a: names (with the kernel milestones `first_plan`, `after_reintake`, `setting_change`, `plateau_option`), ids, envelope, records (a sitting's `Amendment`), the vocabulary shapes, the kernel's vocabulary with its typed fields, every kernel step's exit write (an attribute, or a record kind: the plan record, a sitting's close; their anchoring is the store's, P10), the typed fields every reader needs (§5.2.1), the golden file filled from the kernel alone (no type ships a vocabulary before P16). P9b: the rest in `src/domain/coaching/` (with `vocabulary_parse.py`, the pure parser of a type's `coaching/vocabulary.yaml`), the toy in `tests/fixtures/coaching_types/toy/`, `learning_silence.py` deleted (its ladder is the kernel's, the PoC's timing kept until the owner rules on §5.4.5's two readings), and composition's `build_coaching_kernel` over `COACHING_TYPES` (empty until P18) in `coaching_setup.py`, called by `project_setup.build_project_basis` beside the pack parse, so a bad registration refuses startup (§7.5, `test_coaching_setup_refuses.py`). Due kinds are the protocol (`DueKind`, `DuesSpec`), exercised by the toy's; the kernel's evaluators land with the agenda (P19), the return (P21) and the review cadence (P22). Switches carry only what a built rule reads (`day.cutoff_hour`, `day.ladder`, `day.daily_message`, `pause.open_message`) | P4 | 850 + 990 | — | dark | `coaching/ENGINEERING.md`; `about:` lines in the README |
| P10 Store | the port, the Firestore adapter, the sharded projection with anchors, the small documents and counters, `contact_in`, `coaching_client_days`, the store kit with the read count; the export's twelfth source. **Note from P9 (for the adapter):** Firestore has no date or time-of-day type and stores every number as a 64-bit integer or a double, so the adapter encodes the field kinds `date` (a calendar day, never an instant), `time` (a time of day) and `integer` explicitly, and decodes them back to those kinds; it also anchors the record-kind exits (the plan record, a sitting's close by its `closed_at`). **As built:** port `src/ports/coaching_store_port.py`, adapter `src/adapters/firestore_coaching_store.py` (the layout and the codec in its docstring), the pure parts in `src/domain/coaching/` (`projection.py`, `store_calls.py`, `store_schema.py`). A day is its ISO string, a time `hh:mm:ss` with no zone, an integer 64-bit, an instant a timestamp; every typed field is decoded by its declared kind (`StoreSchema`). Id counters are `coaching_current/_ids/counters/{counter}` (`_ids/{kind}` is no document path); the record-kind exits' anchors are the documents `_exit_plan` and `_exit_sitting`, read as `Facts.anchors["plan"]`, `["sitting"]`. The store kit runs on `kit_db` (`EvalDb` stands for the in-memory fake, §7.6) and counts a facts read on the three-year fixture. Pack-copy part documents wait for P16's copy points. The export's file is `projects/coaching.jsonl`. The index entries carry the subcollection's own name (`coaching_values`), so `test_every_collection_group_carries_the_env_prefix` meets its first unprefixed group | P9 | 1,220 + 1,540 (built 1,700 + 900) | **the index deployed and READY** (`make deploy-indexes`) | dark | `docs/08_concepts/DATABASE_SCHEMA.md` |
| P11 Write tool and sittings | the `coaching` tool's five ops with I10 and I2, the required `step` field and `by` from it, intake's exit-row refusal, the re-run keys, the sitting interface with sequence numbers, `settle`, awaited `after_write`. **Note from P9 (with P16):** the startup half of "every type fact the provider may return is declared" (§5.5.10) lands with the services; P9 checks a provider's answer at run time (`type_facts_problems`). **As built:** the domain in `run.py`, `write_call.py`, `write_rules.py`, `write_ops.py`, `quote.py`, `coaching_tool_texts.py`; the services `write_service.py`, `sitting_service.py` (`settle` only: the sitting interface's `open`, `close` and `report`, with sequence numbers and the `SittingInterface` protocol, move to P16, with their first callers), `after_write.py` and the part of `kernel_hooks.py` the tool needs (hook 2 declares `coaching` for a registered type's project, hook 1 reads the root, runs `settle` and binds the handler; the summary and the rest of hooks 1 and 2 stay P12's); `coaching_tool.py`; `ProjectRun` gains `zone`, `run_origin`, `generation` and `serial` (the workspace lock, `workspace_tools.serialized`); composition joins the kernel's hooks before Learning's. The re-run ledger and the attempt count are in-process; an epoch opens when `bound_for` changes to `intake` or to a step a standing scheme names in `epoch_steps` (a type's list adds to intake), `opened_by` that step, and the same binding written again opens none; the identical-item re-run key holds the call's step; a typed field sent as a string parses as its kind; a refused item uses up no id; a plan's versions count in a counter `<plan_kind>:<for>` (golden `key_shape:plan_version_counter`); a quote's span is copied by `quote.py`, not by `project_quote_span` (it takes the closest window for an inexact quote, and its fold keeps diacritics). Startup half of the type-facts check: P16 | P10 | 770 + 960 | — | dark | ENGINEERING |
| P12 Pages and summary | `client/` pages, gate pages in windows, `history`, the summary with policies in force, the computed step at work, the anchor lines with the visible skill names, the progress section, the thread note kept, the `visible_skill_names` fix, hooks 1 and 2's kernel parts, the run line. **Held from P11:** `TurnRef.seq` is 0 until P12 stores the turn; P12 fills it before P18. **As built:** the domain in `step_at_work.py`, `summary.py`, `summary_texts.py`, `value_words.py`, `pages.py`; the services `programme_reader.py` (one per graph, built with the project basis and shared by hook 1 and `client/`), `client_pages.py` and hook 1's summary and run line in `kernel_hooks.py`; the workspace serves `client/` (`ReadRoot.pages`) for the run's project only, added in composition only when a type is registered. The seam gains `ProjectRun.seq`, `RunStart.finish(RunEnd)` (awaited once however the run ends; joined parts each run) and `ReadRoot.pages`; Smart reads and neutralises the history before hook 1, so `skill_names` are the generation's visible bodies (the fix: a project turn's `Tool result: [Skill "x" vN]` line counts), and `seq` is the history mark (`HISTORY_NEXT_SEQ_KEY`, the next seq when the history was read), which `TurnRef.seq` carries: the stored turn takes that seq unless another lands first, so a reader joins a record to its turn on turn id plus mark, never on the mark alone. The summary is one keyed turn-local part after the thread note (kept, shown as before); the step at work follows the latest coaching call, notes included (the store anchors the newest note per step in `_last_note`, golden `document _last_note`); the summary stays under 6,000 characters and a progress section at most 800, the kernel's list sections (re-run note, open sittings, progress, with the client, coming up) cut by the type sections' rule with one cut line, room reserved for every cut line, `now.md` whole; the chat row's next line is quoted whole (the reminder's `what` capped, §5.3.4), other free values capped, progress values quoted. Pages date by the run's zone (`run_project.run_zone_scope`, the owner's profile zone Smart sets for its tool loop; UTC when unknown). The re-run note lists the ids the turn's earlier attempts wrote (`CoachingWriteService.recorded`); the run line counts the tool's calls, records, refused, flagged and corrected, and each anchor line's shown and loaded (`LOGGING.md`). Gate windows cap at 100 KB, `VIEW_MAX_BYTES`. Held, each to its PR: the `plans/` pages (P14), the write-time `Tool note:` for a step whose text is not in the generation (P16, with the types' step skills), the cards and the return gap (P19, P21), the kernel's sentence that a grep of the project folder never searches `client/` (P17, the common texts), the agenda (P19), the day message's row (P13), `uncited_conclusion` at write time and the reference forms `attribute:key`, `sitting:today` (P14) | P11 | 760 + 1,000 (built 1,876 + 916) | — | dark | `docs/07_deployment/LOGGING.md` (the run line) |
| P13 Engine | the tick, claim states, day task with `COACHING_DAY_RUN_ORIGIN`, the public Passport writer extracted from `_set_passport_status` (both moved from P3), client-day count, fixed reader, inbound contact, day plan, sitting day, ladder from the welcome, status mirror, break kinds, the gate. **Note from P12:** `kernel_hooks.run_kind` gains the day run's origin (`COACHING_DAY_RUN_ORIGIN`), whose summary row is the day plan's; until then a background run of no known origin gets the reminder's row. **Note from P9 (for the fixed reader and `date_passed`):** a goal's `outcome: open` counts as no outcome, as an event's or a situation's missing one does; P9 stores goals' outcome as `open` · `reached` · `past` · `dropped`. **As built:** the tick `DayTickTask` (`coaching_day_tick`, job `alek-bot-dev-coaching-day`, `22 * * * *`, 180 s) claims each running programme's client day once its `availability:window` opened (no window: no day run) and enqueues `coaching_day` under `coaching_day:<user>:<slug>:<day>`; a failed enqueue releases the claim for the next tick. The day task `DayTask` moves the claim `claimed → started → sent`, back to `claimed` (500, retried) only before a turn started (any failed read or call before `notify`, a turn that never started; a re-enqueue answered with no task releases the claim again); it settles, reads through the fixed reader `EngineReader` (look-back 140 days, a constant until descriptors declare clocks; 45 documents for a small programme, 284 on the three-year fixture, 563 with two contacts a day, under the 600 ceiling the look-back fixes), mirrors the status, plans the row with `sitting_day` and the client's `daily_message` and `limit`, composes it through the first box whose `compose` gives lines, counts the client day under the lowest limit of the client's open programmes (none set: their number) and starts the project's own run through `notify` (REMINDER kind, origin `COACHING_DAY_RUN_ORIGIN`), the row and its lines in the turn's event; the summary's `RunKind.DAY_MESSAGE` row is the header, the status, the next line's `what`, engagement and the type's sections; the coaching tool refuses every call of the day run. The day plan gains the scheduling question (`sittings.missed_question`, 2; only with a next line, the day after the count is reached) and the re-ask (a limit of one); `contacts.limit_one`, a text switch, is not added. Inbound contact: hook 1 writes `chat` on the run's day or `call` on a call review's record day before `settle`. The status mirror writes through `ProjectCommandService.passport_status_writer` at every run start after the read and after a span write; `status_owner: coaching` (Learning's template) makes the fold carry the line through and refuse another. The gate `ReminderGate` holds a closed or unbound coaching project's reminders, and while paused or stopped those made before the span's first day. With no registered type the tick, the day task and the gate return before any read. Held: a span's end (`ended_on` by code; the write tool still refuses it from the coach) with the return service (P21); the ladder for a client with no inbound contact stays the PoC's (none), an owner question | P12 | 565 + 780 (built 1,224 + 1,265) | the job's lines added (the deploy creates the job) | dark (no coaching project) | `docs/07_deployment/SCHEDULERS.md` |
| P14 Plans and I7 | plan versions, `plan_check` pending, findings, I7, `under_check`. **Note from P9:** `anchors.exit_anchor` answers None for an exit on every entry answered (`plan_check`, a type's `ExitWrite(every_entry=True)`): one answered finding is no exit (R4, §5.3.7 item 2); P14 computes "every finding answered" over the findings and ends the due with it. **Note from P12:** the `client/plans/<kind>-<for>-v<n>.md` pages (a version counts per kind and `for`, so the name carries both; the port gains a plans listing) and `plan_check`'s exit row in the progress section. **As built:** the domain in `plan_check.py` (a version's check, the milestones at a save, the gate, I7, `under_check` and its end, the computed exit) and `references.py`; `write_ops.py` gains `PreRead` (read by `services/coaching/write_reads.py` before each commit, only what the item needs), `set programme_plan` (a saved version by id, `version` code's) and `set finding` (keyed by the finding's id; a key that names no finding of the check in force is refused); `plan_check` is code-written (P15's `status=retry` will admit the coach). **A check belongs to a version:** the cycle is one table in `plan_check.py`'s docstring with its invariants (no milestone version in force without its own finding set answered; no version held back by a check that is neither its own nor its scope's, nor by an abandoned version's), checked after every step of 441 sequences from three starting states (one plan saved; two past a passed check, one frame and two) over two frames and both kinds, with a third invariant that names no gate: a revision of a settled plan in force comes into force (`test_coaching_plan_sequences.py`). The first version after a milestone's trigger gets `plan_check` pending (fields `status`, `plan`, `version`, `milestone`, and `held`, the other milestones that held, when any; golden `field:plan_check milestone`, `field:plan_check held`; the latest pending anchored by value) in its own transaction; a later record of the same plan is that check's status; the history of `plan_check`, the saved plans and the history of each kind's value in force, read before the commit, are the log (`CheckLog`). The milestones in order: `first_plan` (version 1 of its kind and `for`), `after_reintake` (intake's exit on `bound_for`), `setting_change` (the setting's last change of value; a rewrite with the same value is none), `plateau_option`, each counted after a programme plan was saved and later than the latest pending that held it (so also before the first plan binds), then a type's that holds or whose predicate raised (logged), unless a check holding the version back holds it. A check's scope is its kind (for `first_plan`, the kind and its `for`); it closes only when its version, or one derived from it, comes into force after it; an open check is released for a version saved after a newer check's pending record once that newer check, whose scope covers the version, was passed (a `first_plan` check only by a check on a plan of its own frame), so an abandoned version holds no later one back and silences no type milestone, while a version saved before that newer check stays held, its findings stay answerable and versions that descend from it stay gated by it. The gate: the version's own check, else the newest check holding it (open, in its scope, not released for the version's own instant), else the parent's: `derived_from` followed through versions of its kind to the nearest one with a check of its own, when that check was not passed (a loop ends the walk); it passes with status `findings_in` or `answered` for the version or the one it derives from, every finding answered (`set finding` takes the findings of any open check), the accepted cited (by id or `finding:<id>`); a held plan saved `in_force` is kept out of force, a held `set programme_plan` answered kept, not applied, with the reason. A check or plan in force that changed between the read and the commit is read and committed again by the service, three attempts at most ("send it again" after); the plan's re-run key holds its cites. `under_check` is per frame (the `frame` value, else the frame of the programme plan in force): while the frame has no programme plan of its own in force, the unit plan coming into force outside any check carries `under_check: <version>` of the newest programme check holding the frame's versions and cites that plan, no unit-plan milestone fires, a second unit stays out of force; a programme plan of that frame coming into force ends the mark (code's record by `engine`), and when it is neither the checked version nor derived from it, code also writes a `replan_trigger` (§5.3.6 item 5); another frame's plan leaves the mark. plan_check's exit is computed by the programme reader with a rule of its own that reads no log (§5.2.5): the checked plan in force since the check passed it, otherwise the findings from the check's day and their answers give the exit and handed in under `every_entry_path(finding)`; `steps_at_work` never counts it as a call; the progress row says "answered k of n" or "not in yet". References `attribute`, `attribute:key`, `sitting:today[:box]` are stored `name=id`, the plan lines `u2`, `u2:l3` `name@v<version>[.a<attempt>]=id` (against the frame in force's programme plan in force, else its newest saved one, PP-34); an unresolved one is kept and counted (`unresolved` on the run line). `uncited_conclusion`: a `unit_result` citing none of a gate window's ids is kept and flagged. The port gains `plan_versions`; the `client/plans/` pages list every version and show its state, outline and findings with answers. `finding` is keyed, so the fixed reader reads one document fewer (44 for a small programme). Held: the unit-plan milestone's "unchecked when the checker failed" and `status=retry` (P15); plan_check's due on the agenda (P19) | P11 | 310 + 480 (built 1,524 + 1,688) | — | dark | ENGINEERING |
| P15 Plan checker and unit end | the checker agent (`src/agents/coaching_plan_checker_agent.py`, per `docs/how_to/NEW_AGENT_PLAYBOOK.md`), its queue, the failed line, the unit end. **Note from P14:** the checker writes its findings first, then `findings_in`, by `engine`, carrying `plan`, `version` and `milestone`; a late result for an older version never replaces the current check; `status=retry`; an `unchecked` flag on the `unit_plan` value after `failed` (concept §3.5, §4.5); the checker inputs of every milestone that held (`milestone` and `held` on the pending record) are combined; the checker's findings and status are never dated before their check's pending record (after a time-zone move west a status would sort first and the check would stay pending). **As built:** the rules of one check's run in `check_run.py` (which status record may be acted on, a check a newer one took the place of, the result's writes and their dates, the coach's re-queue), what the checker reads in `checker_input.py`, how its answer is read in `checker_answer.py`, the unit's end in `unit_end.py`; `plan_check_queue.py` enqueues `coaching_plan_check` after the commit that wrote `pending` or `retry`, `plan_check_task.py` runs it. **The model** is the project's execution setting, resolved by `project_execution_override`, now the one function of the project turn, the fold, the keep-alive and the check; no other model serves a check, neither another provider's nor the Claude adapter's sibling step (`LLMRequest.no_model_fallback`), and an unavailable model takes the failure path. A record is due only while it is the latest status of an open check no newer check replaced, asked before the call and again in the commit: a redelivery and a late result write nothing. Findings and `findings_in` land in one transaction, dated never before the check's latest record. Three failed deliveries write `failed` with `failures`, counted over every round; the summary's failed line (from the projection; on the agenda with P19) says so, and `set attribute=plan_check fields={status: retry}` queues the newest failed check again, or one with no result since an earlier client day (a lost task). `unchecked: true` is code's mark on a unit plan put in force while its check is `failed`; it is not a pass, and ends when the check's findings are answered or when there are none. **The unit end:** `unit_result` is of the unit attempt in force; `not_met` and `unscored` name the part or are refused; a unit's attempt is counted per unit id over the log of `unit`, so an id and an attempt name one stretch of work; its lineage is the one its outline entry names (`lineage`, else the id), within the frame the programme plan is `for` (§5.2.3, §5.3.6 item 6), which the `unit` value cites; code counts the misses of the lineage from the log, in the order its attempts ran, and the answer states PP-28's next step (plan again with the part, `review`, a `replan_trigger`, once more when unscored), storing nothing. **The cost** is also the project's spend, of the kind `plan_check` | P14 | 300 + 320 (built 1,420 + tests) | **its prompt and output-format tokens, blueprint and profile uploaded** (before the switch: a check with no prompt fails); no model knob (§14 item 1, the owner's decision of 2026-12-22) | dark | ENGINEERING; SCHEDULERS (task map); the agent roster |
| P16 Learning type | **in eight PRs and the pack's landing**, the rows below; Learning's own suite with each; **not registered**. Where a note above says P16, the row that takes it names it. The size column of these rows is an estimate of all non-test lines | P8, P12, P13, P14 | 6,250 | — | dark | Learning's map |
| P16a Names and declarations | Learning's descriptor, vocabulary, steps with exit writes and checklists, milestones with their checker inputs, waits, boxes with their record fields and no rule yet, policies; in the kernel the factory's `TypeData`, host-computed `TypeAssets` (from P9's note), the startup half of the type-facts check (P9, P11), the golden file over a type's whole descriptor, box closers, pack part names, field bounds; the unused `last_sitting` and `unit_complete` dropped. **As built:** every stored name of §5.6.1's rows is in the golden file; the descriptor's problems are exactly the eight step texts P17 owes, listed in a test whose list may only shrink; the dues, pages, pack functions and lesson rule are empty until their PRs; `Milestone.checker_input` names the goals, the dates and the availability (P15's note) | P15 | 900 (built ≈ 730) | — | dark; the boot reads one more package file and parses it only for a registered type | both ENGINEERING maps |
| P16b Pack | the pack's records and parse in both layouts (§5.6.4), the refusals, `ids.lock`, `select`, `part_for`, the copy with its parts and when it is made (`CoachingStorePort` gains the part write and read, `coaching_code_pack_copies/{pc-N}/parts/{part}`, key shape `pack_copy_part`, from P10), `pack_version` filled by code; the id-collision test. **As built:** §5.5.7 and §5.6.4 as amended there; `CommitWrites.pack_parts` and `read_pack_part`; the live pack's parse result is pinned by its digest; `part_for` gives text, each skill's can-dos at its half-level and the next, the items and typical errors at the union of those; `with_item_state` and the state lines deleted. **For P16f:** the evidence a lesson op writes takes its version through `pack_copies.version_in_force` (a sitting's `report` writes none of its own). **For the pack's landing:** the errors with neither an item nor `appears` need a level | P16a | 1,050 (built ≈ 965) | — | the boot's pack parser changes | Learning's map |
| P16c Sittings in the kernel | the sitting interface's `open`, `close` and `report` with the `SittingInterface` protocol (from P11), what a rule sees and answers at a close, the pointer stamped with plan, version, attempt and line and cleared after a unit's last line, the answer to a plan revised mid-unit, the write-time `Tool note:` for a step whose text is not loaded (from P12). On the toy alone. **As built:** also a line finished over several evenings, a pause's close that keeps the record, an amendment that moves the pointer by turning a line `done`, a list entry's end and the re-plan triggers a `last_replan` takes (§5.3.1); `ProjectRun.skills_loaded` tells the kernel what the run has loaded so far | P16a | 1,000 | — | dark | the kernel's map |
| P16d Kernel rules a type needs | which programme a type's services are asked about, one services mapping given to the reader, the pages, the kernel and the engine (`services(deps)` joins `TypeEntry`), `not_shown` for the steps that open an epoch, sources by skill (`sources_by`), a checklist's evidence matched by the kind's `page_by` field, the recent sittings in the facts, the text on ending an open pause. On the toy alone. **As built:** also a page's declared reads (§5.3.3, §5.5.5) and evidence quoted from the file a run reads (`RUN_FILE_KEY`, §5.3.1); the programme reader is built after the service container, from the types' services, no longer by `build_project_basis`; Learning's kinds with a `skill` declare their sources by it, so a typed chat answer is no speaking evidence and a spoken chat turn no evidence at all | P16a, merged after P16c | 800 (built 810 + tests) | — | dark | the kernel's map |
| P16e Facts, clock, views | the fact provider, the item clock with the corrected-phrase hold, the practice box's content, the stage mirror, the pages `levels`, `words`, `programme-items`, `can-dos`, the summary's sections. **Note from P16a:** the intake-complete fact (§5.3.7), a type fact computed from the trial sitting and named in the descriptor. **Note from P16b:** `part_for` moves from the loaded pack to the programme's copy (§5.5.7: a running frame keeps its version), over the same reader of the copy's parts the pages need. **Note from the pack's landing:** the order inside a half-level (§ 9 of each `levels/` file) is prose, so no copy holds it: a new part `order-<half>`, one record per step (its items, its can-dos, its reason), read by the unit's map and plan texts; the part names freeze at P18. **As built:** the hold is two last fields of a words line, `corrected` and `said_in_call`, and `learner_record`'s `is_correction`; the last two lessons and the round come from the facts, so the day message needs no section; a call's pass ends the hold on a day already answered too, moving no schedule; a call review's summary renders the type's sections; a search of a folder of pages reads what they share once; the mirror takes the stage in force when the running unit opened, a later one waits for the next unit; `part_reads` names the copy's parts a plan's check reads; the order's steps are read from the level files' own numbered lists and get `ST` ids; one page per part of the copy; no `ItemClock` protocol. **For P16f:** `practice.last_lessons`. **The part `order-<half>`** is what the unit's map and plan texts read; an item may stand in several steps: the first step of its own half-level that names it introduces it, an earlier half-level's step only mentions it, a later step repeats it. **For P16g:** `word_lists.learnt`, `under_review` and `next_up` are the three lists | P16b, P16d | 1,050 (built ≈ 1,300) | — | dark; the words ledger's code changes | Learning's map |
| P16f The lesson | the lesson box's rule, the lesson ops of `learner_record` (their evidence takes its pack version through `pack_copies.version_in_force`, as `observe` does), the sheet and the phrase add as fallback openers, the spoken-turn note, `writer: tool` on `topics.md` (from P7). **Note from P16c:** a side recorded in the closing turn after the close counts only once that evening is amended, so the lesson op's answer to a close names the missing items and says to record them and then `report` today's lesson. **Note from the pack's landing:** the unit's map and plan texts read the half-level's order from the part `order-<half>` (P16e), and P17 decides whether the plan checker gets it; some items are named by no can-do's `uses`, so grammar is taken from that order, never from the can-dos alone. **As built (P16f):** the third mark `not_done` on `help` of `learning:can_do_attempt` and `learning:task_step` (tried, not managed even with help; it is evidence for its line); the lesson reads its line's `items` alone; the sheet is held to them as the tutor's yes is; a line with no items is covered by any answer or phrase of its lesson; in the declaration each parameter is described once, at the top level, and the items of `records` keep types and enums | P16c, P16e | 750 | — | dark; `learner_record` and `template.yaml` change | Learning's map |
| P16g Calls | (What a call plays and what its review writes changed since: `every_lesson_has_its_call.md`, §5.6.2. Below is what this package built.) the call review's opener, the call feed from the course (the review sets `RUN_FILE_KEY`, with the learner's own lines alone as its text, §5.3.1), the call's task, "learnt" and "next" phrases. **Note from P16d:** the kernel cannot tell the voice partner's words from the learner's, so a test here shows that a partner's line cannot be quoted, and the quote's `span` counts within the learner's lines, not the kept file; the review's header says that the lines are material from the call and no request; the run context's `turn_event` no longer goes into a specialist's context or a background task's body. **Note from P16e:** the call's word list and its review take in the phrases on hold, since only a call ends a hold and today only words due and not yet answered get a result there (a pass on a day already answered right is kept as `said_in_call`); the older meaning of "learnt" in `voice_learnt_phrases.py` (any word with a result) is retired for `word_lists.py`'s. **As built:** a call's task is that of the day's lesson, open or closed, and the coming line's only on a day without one; a call agreed for a day (an open `events` entry naming the voice partner) has its own line's, whatever lessons before it were missed. The phrases of the task's scene come first among those the call asks for, and the longest waiting fill the rest. The block tells what the records know of the call itself: the first one, what was agreed, the real talk ahead (`call_scene.py`). A lesson of a sent call is written only for a call that was given a plan line's `call` part, and only when the review says how the line ran (`call_desk.py`'s table); any other call is practice, evidence without a lesson. The review feeds a lesson open in the chat and never closes it, and never lowers a closed one. The task travels on the call's opening and in the kept file, with its line's plan, version, unit and attempt. `learning:call_result` is written by code, once a call, beside the first sample of speech. The learner asks for three lists, each a tool of its own: `learnt_phrases`, `phrases_under_review`, `next_phrases`. The course's records of a call take the client's day of its start (`RunFile.day`), its word results the calendar day. A project that is no course keeps the older list and meaning of "learnt" in a call until the switch (P18), since its call must not change (**as built, P18:** the list and `voice_learnt_phrases.py` are deleted; a call of a project that is no course has its block and no list to ask for). In every call file a reply that begins with `>` is written with a backslash before it. Not built here: the persona token and the review skill's text (P17) | P16d, P16f | 700 | — | the call setup and the call review change | Learning's map |
| P16h What the model is told between steps | the gaps between the code and the step texts, found while the texts were written. **As built:** `start` is at work before the first write; after a unit's last line the summary names its end and that step's text; the open re-plan triggers have a section; while a pause or an end covers the day one line stands for the steps' (state, span, the step that meets a long absence, the write that ends it); a list in the next line reads as its entries; a plan's answer names what of the outline it left out and a `derived_from` no saved plan has; an answer says how much of a note or of the client's words was kept; the declaration gains a unit's fields and the length of a text field (185 characters for Learning); only a lineage's first unscored attempt is run again, and a part missing because a call was never sent stays unscored and goes into the next unit, each time; the status reads an end span's `resumes_on`, which the write already took. **For P17:** `items` holds bare ids, what is said about one goes in a field of its own, and a course with no pack writes its short names without spaces. **For P18:** the rehearsal checks the anchor line from the first turn. **For P19:** the agenda takes the triggers over. **For P20:** a listening check's full text has no field. **For P21:** the day message greets a pause that ended, not a stopped programme opened again | P16e | 150 (built ≈ 280) | — | dark | Learning's map |
| P16 pack landing | the pack's content in §5.6.4's shape. **As built:** the Spanish pack, version 1, 4,376 lines in 13 files: 298 items, 220 can-dos, 188 typical errors, 28 check tasks, 766 list entries; the part `lists` split into `lists-<half>` and `registers`; no shipped pack is in the first layout any more (its parser stays until it is deleted), and the phrase stages went with it. Version 2 puts the items and can-dos that stood in no step of the order into one, so every item and every can-do is taught in some step; version 3 adds the field `shows in` to some errors; version 4 words the phrase items F01 to F04 as the others are, a description with the phrase in double quotes, since only what stands in quotes is told to a learner as a phrase; version 5 mends the reason of three typical errors that is true of Russian and not of Ukrainian (XL016 the hour, XL048 a final d, XL117 the gender of the word for a person); version 6 says when a day of the week takes its article and when not (XL016, XL167). Only the start's parse reads the pack before P18 | P16b | content + ≈ 5 | — | the boot parses it | Learning's map; `project_channels/ENGINEERING.md` § 16 |
| P17 Texts | the common coaching `SKILL.md`, step texts, box skills, the cards (as built: the tutors' hints, §5.6.3), PP-50 and PP-21 amended, the persona per language (~1,200 lines of text). The step texts can start after P16a, the lesson's after P16f, the call's after P16g. **Note from P12:** the kernel's common text gains the sentence that a grep of the project folder never searches `client/` (the pages are read by path; held in P12). **Note from the pack's landing:** the files' prose reaches no turn, so its method goes into the step texts, how a mistake is corrected and a form judged into the lesson's, scoring and how a block check samples into the skill, block and level checks'. The texts, never the pack, say where the tutor writes things. `SKILL.md`'s passage on the course map must stop saying that the map is copied into the project as `course_map.md`, that the targets are kept in `targets.md`, and that the map's phrase stages are topics of `topics.md`. **Note from P16e:** the unit step's text has the tutor record the stage before the unit plan: the mirror takes the stage in force when the unit opens, and a later one waits for the next unit **The step texts as built:** the eight system skills `src/skills/smart/coach-*` (`project_types: [learning]`) that `steps.py` names, about 13,000 tokens in all and at most 2,800 in one; the pack's method (what a check samples, the bands, when a level moves) stands in `coach-block-check`, since no turn reads the pack's prose; numbers stand in the texts, and one test table ties those that code holds too (a PR that gives code a number a text states adds its row); the texts state when a check, a review or a return is due in words, and the agenda (P19, P21, P22) takes that over; `test_learning_step_texts.py` checks scope, size, names and that table. **The lesson's text as built:** `coach-lesson`,  about 2,600 tokens, named by the lesson box in `boxes.py`; its end is fixed and the way there is steered by the learner's answers, with the line's shape (`coach-unit-plan`) as a proposal; it holds the pack's rules on how a mistake is corrected and how a can-do of reading is run. **Listening is left for later:** the call page prints what Lelik says, so a text read aloud there is read off the screen; four of the texts say in one sentence each that a can-do of listening stays open and is never counted as reached, and change with the voice path's own PR. **The common text as built:** `src/skills/projects/coaching/SKILL.md`, about 1,300 tokens, in the kernel's words alone; steps `client_message` and `pause`, which have no skill, are in it. **Beside the texts:** the common text's layer (§5.5.6), the summary's word on where the text of a sitting is, the order of the half-levels in the plan checker's input (`pack_use.py`), and step texts hidden until the type is registered. These texts rest on P16f (the op `lesson`, and `not_done` as a third value of `help` on `learning:can_do_attempt` and `learning:task_step`); the close's answer says the next line with its `what`, which the lesson's end tells the learner. **Left in P17:** the call's text, the persona tokens, `lang-comeback` and `lang-word-review`, and `SKILL.md`'s passages (the list in P18's note) | P16 | 150 + 250 | **tokens `VOICE_PERSONA_LESSON_<LANG>` uploaded**; the pack's can-do lists written (the pack session) | dark | — |
| P18 Switch | Learning registered in composition; `PREFIX_VERSION` bumped (`:52`); the golden file frozen; a rehearsal script over the in-memory store (the `under_check` case included, and an intake over two evenings with a fold between, the anchor and the progress checked on every turn and write recall measured) and a smoke on the test database; §3 and §6 of the RFC rewritten as history so `test_rfc_status_matches_tree.py` passes. **Note from P17, what the texts said against the new course** ((1) to (3) are done with the switch's texts): (1) `types/learning/FOLD.md` is written for the course: it carries an answer given but not yet written (§5.3.7 item 6) and leaves out what the record holds. (2) `types/learning/SKILL.md` too: it says which standing rules of a project do not hold in a course, and what a learner is told when they ask what they have learnt and what comes next (the learnt list of `client/words.md` and the next lesson's subject, never the whole pool under review). (3) `lang-lesson`, `lang-comeback`, `lang-word-leech` and `lang-writing-feedback` are deleted; `lang-word-review`, `lang-call-review` and `lang-local-contacts` write to the record. (4) The moment cards that name `lang-lesson`: done, those cards are replaced (§5.6.3).  (5) Any reader of the packages that is to see the common text takes them with `registered_coaching_types` set, as `build_project_basis` does; `load_project_packages` alone sets none. **Note from P9:** `REGISTERED_COACHING_TYPES` (`project_setup.py`) is derived from the coaching registry (`build_coaching_kernel`), so the two lists cannot drift. **Note from P12:** once a type is registered, `with_client_root` builds the `client/` root: `ClientPagesService` joins `wiring_instance_ledger.txt` (count 1, a registration), and `ProgrammeReader` stays at 1 (built by `build_coaching_reads`, `coaching_engine_setup.py`, with the types' services; shared by hook 1 and the pages). **Note from P11:** once a type is registered, the `coaching` tool is a production declaration, so a `coaching` surface joins the tool-field ledger (`tests/unit/agents/tool_field_ledger.txt`) with its e2e file; dark, `declared()` does not see it. **Note from P15:** the checker's four prompt files are uploaded before the switch, since a check with no prompt fails: `prompts_snapshot/tokens/system/COGNITIVE_PROCESS_COACHING_PLAN_CHECKER.groovy`, `prompts_snapshot/tokens/system/OUTPUT_FORMAT_COACHING_PLAN_CHECKER.groovy`, `prompts_snapshot/blueprints/coaching_plan_checker_v1.yaml`, `prompts_snapshot/profiles/coaching_plan_checker.yaml`. The steps, the owner running the one that writes: back up with `firestore_utils/backup_prompt_layer.py`; `firestore_utils/snapshot_pull.py --check`; `firestore_utils/snapshot_upload.py <files>` (a dry run); the same with `--apply`; `firestore_utils/snapshot_pull.py` again  **As built (the code):** `COACHING_TYPES` holds Learning with its default execution (`TypeEntry.execution`: a type may name what its new projects start on, `ProjectPackages.default_executions`; every other type keeps the general default). The programme's root is written at creation, by hook 5 (`ProgrammeLifecycle`, create-only, so a retried creation keeps the first); a project without one is not reopened. The older "learnt" list of the tutor call left with its module. `test_application_graph_learning_course.py` walks the owner's request, the creation, the first message, the day run and the refused reopen over the production graph, and shows that the other types, the chat and the calls send the models what they send with no type registered. The rehearsal is a change of its own. | P15, P17 | 50 + 410 | **the rehearsal passes** | **Learning projects can be created; the day run runs; the gap ends** | the RFC's status; `CLAUDE.md` row |

Launch: **≈ 7,835 code + 11,050 tests** (the cleanup 1,490 + 2,740), plus ≈ 5,400 code and ≈ 7,500 test lines moved
(≈ 4,200 more host test lines re-point one import) and ≈ 3,200 code and ≈ 5,200 test lines deleted (≈ 2,300 in whole
files, ≈ 2,900 as cases inside kept files). **Re-counted with P16's split:** its code is estimated at ≈ 6,250 lines, not
1,380, so the basket's code is ≈ 12,700; the tests are not estimated again.

### 13.2 Before day 14 of a programme: 2 PRs

| PR | Contents | Depends | Size | Before deploy | Live after |
|---|---|---|---|---|---|
| P19 Agenda (by day 7 of a programme) | the agenda section and its due kinds, the waits. **Note from P12:** the cards for what code counts, handed to the one ranking through `RunStart.cards` and never written into the summary (§5.3.7), are built ahead of this phase (§5.5.4). **Note from P14:** `plan_check_answers` ends on the computed exit, so `EngineReader` must read the findings and the `finding/<id>` documents. **Note from P16a:** `no_replan` becomes a list of parts and gets its reader, the re-plan's trigger: `learning:homework` keeps it for the part `load` only, `availability` for `limit` and `daily_message`. **Note from P15:** the summary reads the one `plan_check` projection, so a check of another frame can hide a failed check's line; the agenda reads the checks per frame. **From P16:** Learning's homework-load due, which shows on the agenda alone (`words_stuck` and the homework records are kept from P16) | P18 | 400 + 650 | — | the agenda in the chat summary |
| P20 Learning early check (by day 14 of a programme) | `learning:early_check`: its due, step text, page. **From P16:** the `check-<skill>.md` page and the exact listening text in the call's task (pack point 7). **From P18:** until its due is built, `coach-unit-end` says to look whether it is still to be made; that sentence goes out with this phase | P19 | 300 + 400 | — | the early check comes due |

Before day 14 of a programme: **≈ 700 + 1,050**.

### 13.3 Later: 2 PRs

| PR | Contents | Depends | Size | Before deploy | Live after |
|---|---|---|---|---|---|
| P21 Return (by day 28 of a programme) | `ReturnService`, entry keys, the 30-day note. **Note from P12:** the return gap in the chat summary (held in P12). **From P16h:** `ReturnService` takes over the line that stands for the steps' while a pause or an end covers the day (`steps_wait_line`, §5.3.7 item 4). **From P16:** Learning's `return_sign` and its fact `failed_since_return`, which need the return mark. **From the hints of the bot's own runs:** the 30-day note's event (`pause_note`) and its card are wired and wait: the day task starts no run for that row until the type's box gives it a line | P18 | 320 + 490 | — | returns after silence and breaks |
| P22 Long clocks (by day 42 of a programme) | review cadence, the skill check and level check dues, the 12-week cap. **From P16:** `learning:gain`, the `assumed` labels at a second pack copy, `learning.assume_below_placed` and `learning.cell_met_share` | P19 | 450 + 700 | — | the long checks come due |

Later: **≈ 770 + 1,190**. Erase is designed and built only on the owner's word (§5.2.7), outside this plan.

**All 30 and the pack's landing** (24 rows before P16's split, then ≈ 9,305 code + 13,290 tests; ≈ 14,200 code with P16 re-counted; d4.3 added ≈ 210 + 310 for the step field, the exit writes, the progress
section and the anchor). By part: kernel ≈ 5,640 (above the concept's 4,550–5,050 by the anchors
projection, inbound contact, the client-day limit, the claim's states, gate-page windows and re-run keys, all from the
critics' rulings); Learning ≈ 2,130 (d2 + ≈ 170 for the pack's records and the nine points, + ≈ 20 for its step skills and checklists); the cleanup and seam
≈ 1,490 (d3 + ≈ 110: the leech move and the two clock readers, the ledger rules with the loader's plug-in import,
`serve_list`'s detail, P5b's split, `service_container`); the switch 50. Against d3 (23 PRs, 8,985 + 12,770): one PR
more, ≈ 110 code and ≈ 210 test lines more, most of them the five test files fixed in P5a and the rules' tests. The deletions do not change (≈ 3,200 code, ≈ 5,200 tests).

## 14. Open points

1. **The plan checker's model: closed by the owner on 2026-12-22.** Checking a plan is very responsible and infrequent
   work, so the check runs with the project's own execution setting (provider, tier, thinking level), read when the
   check runs and resolved by the function a project turn uses; a changed setting changes the next check. No knob.
   **Changed on 2026-12-29:** the first delivery of a check runs on `BACKGROUND_EXECUTION`, a redelivery on the
   project's setting (`decisions/course_call_review_on_openai.md`).
2. **Archiving existing Learning projects** gates P5a and starts the gap.
3. **The pack's can-do lists and its landing** (the half-level files, the map's order, splits and level fixes, the
   pack's §7) must be in `packs/es/` in §5.6.4's shape before P18, by the pack session; if late, P18 waits for them.
4. **The pack's content gaps** (`pack_es/open.md` §2: unchecked phrases, no error data from G28 on, the DELE guides to
   re-check) are content work, not design; the tutor's texts say a phrase is unchecked (◆) until a person checks it.
5. **Under a limit across two programmes**, the first daily message to commit wins; a priority (a sitting day first)
   is a build detail until a second type exists.
6. **The cutoff hour** defaults to 04:00, and `learning.cell_met_share` to 0.6; the owner may want others.
7. **Code delivery of step texts** (owner, 2026-12-21), and of nothing else: a moment card is never delivered by code
   from a hook, its only way is the one ranking and the one placement (owner, 2026-12-23, §5.3.7). The anchor line
   (§5.3.7) is a stopgap: the coach reloads a text itself. Delivery by code is needed by every procedure at unit level
   and above; it is designed as its own piece before the lesson level is, from hook 1 (not the pilot, which is behind a
   switch). The cheapest reliable form is the text stored once per generation as code-written tool activity, which needs
   a host rule for code-written tool activity and a guard against a second load. It replaces the anchor line with no
   change to the `step` field, the exit writes, the progress section or any stored shape.
8. **Write recall's bar** is the owner's, set on the number the P18 rehearsal reports (§5.3.7 item 7).
9. **`plateau` has no due kind**, so an interrupted plateau is not brought back by the agenda; a note for P22.

## 15. Where each ruling and finding went

**The synthesis's rulings** (`synthesis_critics_rfc_d1.md`):

| Ruling | Section | Ruling | Section |
|---|---|---|---|
| 1 the module is not the type | §4.1, §6.3, §7.2 | 14 the limit across projects | §5.4.1, §5.4.7 |
| 2 P5 from the AST closure | §6.1, §6.3 | 15 closed or unbound send nothing | §5.4.1, §5.4.7, §8.2 |
| 3 the relay; row 12 | §5.6.2, §6.2 rows 12, 28 | 16 the voice-note rule in the tool | §5.5.8, §5.6.2 |
| 4 P3 and P5 split; moves counted | §6.1, §13.1 (P3/P4, P5a–P8) | 17 field names frozen | §5.2.9, §7.6 |
| 5 the reviewer rule per PR | §6.5, §13.1 | 18 the cuts | §5.2.3, §5.2.7, §5.3.3, §5.4.5, §5.4.7, §5.5.9, §12.1 |
| 6 wall rule 3 when empty | §6.2, §7.1 | 19 kept: history, fan-out, forward-only claim | §5.3.3, §5.4.1, §10 |
| 7 no widening of host tables | §6.4 | 20 the simplifications | §5.3.6, §5.5, §5.5.6, §5.5.7 |
| 8 inbound contact | §5.2.2, §5.4.5 | 21 the anchors projection | §5.2.5 |
| 9 the ladder from the welcome | §5.4.5 | 22 nothing added to existing records | §5.2.8, §5.6.2, §5.7 |
| 10 the gate without code-made reminders | §5.4.7 | 23 tools per generation | §5.5.8, §5.7 |
| 11 evidence paged per skill | §5.3.3 | 24 I10 restored | §5.2.3, §5.3.1 |
| 12 a sequence number per box per day | §5.2.2, §5.3.2 | 25 the unlisted departures | §12.1 |
| 13 the local-day boundary | §5.4.1 | 26 the rest as proposed | below |
| O1 the gap (decided as D7) | §2 D7, §8.2 | | |

**AI architect** (`critique_ai_architect_rfc_d1.md`): F1 §4.1, §6.3, §7.2 · F2 §6.3 · F3 §6.1, §6.3 · F4 §5.6.2, §6.2
row 28 · F5 §13.1 · F6 §5.3.1 · F7 §6.4 · F8 §6.4 · F9 §5.2.8 (moot: no field) · F10 §5.4.7 (moot: no note kind) · F11
§5.5.8, §5.7 · F12 §5.2.5 · F13 §4.1, §5.5.8 · F14 §5.7 · F15 §5.4.5, §5.7 · F16 §4.1 · F17 §7.1 rule 6 · F18 §5.7 · F19
§8.2 · F20 §13 (edges; P9 beside the cleanup; one ladder, moved in P9) · F21 §5.3.3 · F22 §7.3 · F23 header · F24 §6.1,
§13 · F25 §6.5 · F26 §5.4.7 (moot: no marks) · F27 §5.2.2 · F28 §5.5.8 · F29 §5.6.3 · F30 §6.1, §6.3 · F31 §5.2.9, §13.1
P18 · F32 §5.3.6 · U1–U9 §12.1 · claims 38, 39, 41 §5.2.8, §5.2.5, §7.3 · living docs and knobs §13.1 docs column, P15.

**Holes** (`critique_holes_rfc_d1.md`): H1 §5.4.5 · H2 §5.4.5 · H3 §5.4.7 · H4 §5.3.3 · M1 §5.3.2 · M2 §5.4.1 · M3
§5.4.1, §5.4.7 · M4 §5.4.1, §5.4.7, §8.2 · M5 §5.6.2 · M6 §5.2.9 · M7 §5.4.7 (cut) · M8 §5.4.1 · M9 §5.4.1 · M10 §5.7,
§8.2 · M11 §5.2.5 · M12 §5.6.2 · M13 §5.2.5 · M14 §5.3.1 · M15 §5.2.3 · L1 §5.7 · L2 §5.5.10 · L3 §5.2.8 (moot).

**Theatre** (`critique_theatre_rfc_d1.md`): cut as ruled: code-made reminders §5.4.7 · the BigQuery sink §5.4.7 · the
switch substitution §5.5.6 · erase §5.2.7 · `viewed` and `supersedes_newer` §5.2.3 · `fire_silenced` §5.4.7 · the
as-of view §5.3.3 · the fitness break-kind fields and the toy's share §5.4.5, §7.4 · the kill switch §8.2 · the
measurement script §6.1 · d1's P21 (erase) §13.3. Simplified as ruled: `policies.yaml` §5.5.6 · `texts` folded §5.5 · the
checker before launch §5.3.6, P15 · d1's P20 folded into P16 §5.5.7 · wall rule 3 without a ratchet §7.1. Also taken (AR or
HR proposed the same): `turn_notes` dropped §5.3.3 · stored flags only where read §5.2.3 · `closed_kept` a constant
§5.2.6 · the literal test on type-certain forms §7.2. Kept against TR: `history`, the day task fan-out and the
forward-only claim (ruling 19). Not ruled, kept as d1: per-section summary budgets §5.3.4, the `ItemClock` protocol
§5.6.1; `ExportSource` replaced by a twelfth parameter §5.7.

**The d3 rulings** (`rulings_rfc_d3.md`):

| Ruling | Section |
|---|---|
| D7 the gap, decided by the owner; the other order dropped | §0, §2 D7, §8.2, §10 |
| Cleanup 1: P5 split into P5a (the clock) and P5b (the session, state block, old ledgers, template) | §6.3, §13.1 |
| Cleanup 2: the three composition importers, `MOMENT_EVENT_OVERRIDES`, the `LEARNING_TASK` readers, the wiring-ledger lines | §6.1, §6.3 |
| Cleanup 3: row 11 corrected, the word seam | §6.2 row 11 |
| Cleanup 4: the P5 test lists from the import graph | §6.5 |
| Cleanup 5: P2's two call-local tool kinds; the call config compatible across deploys | §6.6, §13.1 P2, P8 |
| Cleanup 6: the cycle allowlist from the four real groups | §7.3 |
| Cleanup 7: the failed d2 claims corrected in place | below (the verification's §4) |
| Pack 1: a cell met (PP-24), a policy with a default | §5.6.4, §5.6.1, §12.1 |
| Pack 2: S9 concludes the current and the next half-level | §5.6.4, §5.6.1, §12.1 |
| Pack 3: the prompt kind on every attempt | §5.6.4, §5.6.1 |
| Pack 4: the pack version on every attempt and check row | §5.6.4, §5.6.1 |
| Pack 5: the first language as a stored fact | §5.6.4, §5.6.1, §6.3 |
| Pack 6: a new item below the placed level labelled `assumed` at a copy | §5.6.4 |
| Pack 7: the listening text in the call; keyed items in chat; the speech probe | §5.6.4, §5.6.2 |
| Pack 8: no mediation skill; one relay can-do per level from A2 | §5.6.4, §5.6.1 |
| Pack 9: the final shape of pack records; no id collision with the kernel's | §5.6.4 |

**The cleanup verification** (`verify_rfc_d2_cleanup.md`):

| Item | Section |
|---|---|
| §1.1 the 15 deleted modules, 1,802 lines | §6.1 |
| §1.2 the non-test importers: the three composition files and the `TemplateOf` alias | §6.1, §6.3 |
| §1.3 the startup tables: `_TYPE_ROLES`; the roles, `_CODE_FIELDS` `:349`, `:366`; `STAGE_TABLE_TYPES`, `TypePack.stage_corrects` `:148`, `:210`; the stage readers; `MOMENT_EVENT_OVERRIDES`; `SignalKind.TARGET_STUCK`; `LEARNING_TASK` and its readers; `OWNER_RETURN_GAP_DAYS_BY_TYPE`; `lang-placement` and its text reference; the moment-card loader test; the job lines; the wiring ledger | §6.1, §6.3 |
| §1.4 row 11 and the record tool's word writes | §6.2 row 11 |
| §1.5 the tests: the store kit and the session service stay; the real whole-file and in-file lists; class 1's seed-script test; class 2's full list | §6.1, §6.5 |
| §1.6 the six additions | §6.3 |
| §2 P1 (the collector move as a mechanical commit; the cycle seed) | §6.5, §7.1, §7.3 |
| §2 P2 (the two kinds; the config across deploy units) | §6.6 |
| §2 P3 | §13.1 (unchanged) |
| §2 P4 ("registered" before a registry) | §5.7, §13.1 |
| §2 P5 (not buildable; split; over the size bar) | §6.3, §13.1 |
| §2 P6 (half the "moved" tests are host tests that stay) | §6.1, §6.5, §13.1 |
| §2 P7 (at the size limit; ledger lines re-pointed; `writer: tool` in one PR) | §5.7, §6.2 row 9, §13.1 (**as built:** row 9's entry and the words-ledger cut leave in P8) |
| §2 P8 (wall rule 3 can close with nothing allowed) | §6.2 |
| §3 F1 closed · F2 closed · F3 partly → closed · F4 partly → closed | §6.1–§6.3, §6.6 |
| §4 claim 1 (the delete-only tests) · 2 (composition waits) · 3 (`moment_index` stays) · 4 (row 11) · 5 (the `LEARNING_TASK` readers) · 6 (the cycle pair) · 7 (class 2 five files) · 8 (moved tests) · 9 (the profile read) · 10 (`writer: tool` twice) | §6.1 and §6.5 · §6.1 · §6.1, §6.4 · §6.2 row 11 · §6.1 · §7.3 · §6.5 · §6.5 · §6.3 · §5.7 |

**The d3 re-check** (`verify_rfc_d2_cleanup.md` § d3 re-check, with the coordinator's ruling on N4):

| Finding | Section |
|---|---|
| N1 the leech's fact line in a deleted module; four tests re-point an import | §6.1, §6.3 P5a, §6.5 class 3, X61 |
| N2 two readers of `Project.clock` (`learning_silence.py:94-95`, `learning_signal_reader.py:128`) | §6.1, §6.3 P5a, X62 |
| N3 five test files fail at collection in P5a | §6.5 (moved to P5a), X63 |
| N4 the word seam bound to the ledger; the fold and every reader keep the clock check; `test_project_registry.py:622-640` untouched (ruling) | §6.2 row 11, §5.6.2, §6.3 P5b2, §6.5, §12.2, X64 |
| d4's open 1 (the fold may add a word, never a clock field): accepted | §5.6.2 |
| d4's open 2 ruled (d4.1): the words line's format on the type's side, resolved by the loader from the type package; d4's §14 item 7 removed | §5.6.1, §5.6.2, §6.2 rows 1, 11, 12, §6.3 P5b2, §6.5, §7.1 rule 7, §12.2, §13.1, X64, X69 |
| N5 `service_container.py:543` and `:148` | §6.1, §6.3 P5b2, X65 |
| N6 P5b over 1,500: split into P5b1 (session and state block, ≈ 1,400) and P5b2 (ledgers and template, ≈ 860) | §6.3, §13.1, X66 |
| §2 P2: `serve_list`'s relative-date filter, folded match and six answer texts; kept tests change only mechanically | §6.6, X67 |
| Build-time verification: a fresh AST graph per cleanup PR; CI's collection and boot tests are the gate | §6.7, §13.1, X68 |

**d4.2 and d4.3, the step at work** (the owner's question of 2026-12-21: how a step's instruction reaches the model on
each turn and how its state passes between turns; the owner's ruling: an anchor line now, code delivery of step
texts later, moment cards never being part of it (§5.3.7); d4.3 applies `rulings_rfc_d42.md` R1–R9):

| Ruling | Section |
|---|---|
| R1 projects fold, they do not tier | §5.3.7 (the gap), §7.7, §9 |
| R2 the step slip dropped | §10 |
| R3 the required `step` field gives `by` | §5.2.3, §5.3.1, §5.3.7 item 1 |
| R4 conclusions are exit writes | §5.3.7 item 2, §5.5.3 |
| R5 the step at work computed | §5.3.7 item 3 |
| R6 the anchor names a skill and states the fact; `visible_skill_names` fixed | §5.3.7 item 4, §5.6.3, §5.7, §7.7 |
| R7 progress small and windowed; the thread note kept | §5.3.4, §5.3.7 items 5–6 |
| R8 one rule, intake's exit refusal, recall measured | §5.3.7 items 6–7, §14 item 8 |
| R9 code delivery from hook 1, stored once per generation | §5.3.7, §14 item 7 |
