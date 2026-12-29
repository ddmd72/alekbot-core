<!-- living-doc
covers:
  src/domain/coaching/
  src/ports/coaching_store_port.py
  src/adapters/firestore_coaching_store.py
  src/ports/coaching_pack_store_port.py
  src/adapters/firestore_coaching_pack_store.py
  src/services/coaching/
  src/infrastructure/coaching/
  src/agents/coaching_plan_checker_agent.py
  src/agents/coaching_talk_reader_agent.py
  src/infrastructure/coaching_one_call.py
  src/composition/coaching_checker_setup.py
-->
# Coaching kernel (engineering map)

The human page is [README.md](README.md); the design is
[`COACHING_PLATFORM_RFC.md`](../../10_rfcs/COACHING_PLATFORM_RFC.md) (§4.1 where every piece lives, §5 the design,
§7 the enforcement tests, §13 the build plan). Learning's own map is
[`coaching_learning/ENGINEERING.md`](../coaching_learning/ENGINEERING.md). This page maps the kernel's code as built.

## Purpose

The kernel is what every coaching programme does, whatever it teaches. A type plugs in only through one descriptor of
eight extension points, and the kernel never names a type. Learning is registered since the switch (P18); a project
of any other type meets none of the kernel, and with no type registered every part gives nothing: no hook answers, no
`client/` root is served, the day tick and task answer at once. The pure part is in `src/domain/coaching/` (P9a: the
stored surface; P9b: the descriptor, the registry and the engine's rules); composition builds the registry at startup
and refuses to start on any problem; the store (P10), the write tool and sittings (P11), the pages and summary (P12),
the engine (P13) and the plan checker (P15) follow.

## What lives where: `src/domain/coaching/` (P9a, the stored surface)

| Module | Holds |
|---|---|
| `names.py` | every stored name of the kernel, by namespace; the closed enumerations; the kernel milestones; each kernel step's exit write (`EXIT_WRITES`: an attribute or a record kind, or none) |
| `id_list.py` | ids sent as one text, with commas or as JSON: the one reading of them, for the write tool's id fields and a sitting's plan; and the known ids a refusal names, the closest first |
| `ids.py` | the id maker: `val-231`, `goal-3`, `<day>:<box>:<seq>`; every id starts with a small letter or a digit |
| `envelope.py`, `records.py` | the envelope and the record shapes of §5.2.3 (frozen dataclasses); `envelope_problem`; a sitting's `Amendment`, its `plan` and its `state` |
| `extension/vocabulary.py` | extension point 1's shapes: attributes (with part fields), typed fields (a value set by `values_from` where the registry holds it; a number's bounds, a text's greatest length) and `field_problems`, merge rules, standing schemes, evidence kinds (their sources, also by a value of a field: `SourcesBy`), origins, break kinds, type facts |
| `kernel_vocabulary.py` | the kernel's attributes with their typed fields, sources, origins and its two break kinds, declared with the types' shapes |

## What lives where: `src/domain/coaching/` (P9b, the rules)

| Module | Holds |
|---|---|
| `api.py` | the types' one door (wall rules 2 and 5): a literal `__all__` of the shapes a type builds its descriptor from, and `parse_vocabulary` |
| `extension/` | the other seven points' shapes: `steps` (per-step skill, exit write, checklist), `dues`, `boxes` (`held`, record fields, those of them that say nothing of the client, `by_code`, the type's own `closers`; the things a line names, `NamedThings`; what a type declares of the kernel's rule of a line, `LineRule`), `views` (a page, and what it reads beside the facts: `PageRead`, `PageExtra`; the table is its docstring), `pack` (which pack, what a copy of it holds and in which `parts`, and what a plan must cover), `services` (the fact provider with its `fact_names`, the `after_write` protocol and the ledgers a page may read, each told the programme it is asked about, `ProgrammeRef`); `policies` is a mapping on the descriptor |
| `vocabulary_parse.py` | `parse_vocabulary`: a type's `coaching/vocabulary.yaml`, read by the caller, into its `Vocabulary` |
| `descriptor.py` | `TypeDescriptor`, with `predicates`: the functions data names (a milestone's `when`), and `value_sets`: the sets of ids only the type's data knows, by the name a field's `values_from` gives; and `value_rule`, by which it refuses a value for what only its data knows (the attributes it judges and the values it reads for that, one document each) |
| `type_data.py` | `TypeData`, the one argument of a type's descriptor factory: its package's `coaching/` text, its packs (`StoredPack`s read from the store, or the text of its `packs/` folder) and the host's YAML loader |
| `registry.py`, `validation.py` | `CoachingRegistry.build`: descriptor and resolved switches per package id, and every problem of §5.5.10; `services_problems`, a type's services against its descriptor |
| `evidence_sources.py` | where a piece of evidence may come from: the kind's sources, the modalities of the client's turns, `sources_by`; read by `observe` and by the progress of a checklist |
| `switches.py` | the frozen `Switches` (id and reader per field); a type's overrides by `dataclasses.replace` |
| `merge.py`, `anchors.py` | field merge and M3 (`not_shown` replaces nothing found in its own epoch); the anchors projection updated per write; `exit_anchor`, the one anchor that ends a step's due |
| `breaks.py`, `status.py` | pause spans parsed and refused; the computed status and the span that gives it (`status_span`), an end span's `resumes_on` read as a pause's |
| `ladder.py`, `day_plan.py` | the silence ladder (Learning's PoC ladder moved here); the day plan's one row |
| `sittings.py` | the sitting rule applied: sequence numbers, feed, close, settle, a pause's close, a late report, an amendment, the pointer. Its docstring is the table of what each step does to the open sitting, the pointer and the line, and the five invariants; `advance` is the one place a sitting moves the pointer |
| `line_rule.py` | the rule by which a sitting ends as done, one for every type: the coach's word that the line was run, and an answer to everything it names. Its docstring is the table; `with_line_rule` builds it into a box from the type's declarations, with the record fields it needs (`ran`, `stopped`, `stopped_words`, `next_line` and the fields of the things). With `LineRule.owes` a type names a record field and the value that says a sitting of a line still owes something: the kernel stamps it at the record's first write, and what is covered but owed is `partial` with no flag. The toy and Learning (`lesson_rule.py`) run on it |
| `nameable.py` | the ids a coach may name in a sitting's plan and in what a type writes beside it: the unit plan's, every entry of the kernel's lists, the type's own |
| `sitting_plan.py` | a sitting's plan, for every type: the stored shapes, the piece of schema a type's opener puts into its own tool (`plan_schema`), the checks of an opening and of a change with what each refusal says, the store's invariant, and its lines for the summary and the sitting's page. Its docstring is the table. `Planned` on a box (`Box.plan`) turns it on; Learning's lesson declares it, and the toy |
| `sitting_state.py` | how each part of that plan stands, as the coach says it with every answer: the answer key `sitting_state` and its description, the stored shapes, which sitting a run's value is of (`stated_sitting`), what is read of it and what is a miss (`next_state`), the store's invariant, and its lines for the summary and the sitting's page. Its docstring is the table of runs |
| `open_points.py` | what the plans named and no sitting reached, for a type that declares `OpenPoints` on its `NamedThings`: `open_points(d, facts, next_line)` (the point, its mark, how often carried, what a line ahead needs, what settles it) and `letting_go_problem`. Its docstring is the whole rule. Built on `NamedThings.toward`, `line_rule.works_on` and `line_versions`; no reckoning of its own |
| `known_marks.py` | what the record says against a thing the coach calls known, for a type that declares `KnownMark` on its `NamedThings` (`known`): told in the answer to that write, never a refusal. Its docstring is the whole rule; `write_reads.py` reads for it, `write_ops.py` says it |
| `line_versions.py` | one line over the versions of a plan: by its id within one, by its words across them. The strands and the closing rule both ask here |
| `sitting_interface.py` | `SittingInterface` (`open`, `close`, `report`, `settle`; `standing`, `look` and `feed`, P16f; `change_plan`; `amend`) and its `SittingAnswer` and `SittingStanding`, what a type's services call (exported by `api.py`) |
| `client_day.py` | the one function every `on` comes from |
| `facts.py` | the frozen `Facts` a run reads (`recent_sittings`: the last two weeks, from both readers; `epoch_began`: when the current epoch began, from the summary's reader while an intake is at work), `TypeFacts`, and the provider's runtime check |

Composition (`src/composition/coaching_setup.py`): `COACHING_TYPES` (Learning, since the switch, P18) and
`build_coaching_kernel`, which hands each type's factory its package's text, validates the descriptor against the skills
the host serves the type (the shipped system skills scoped to it or to `coaching`; `type_assets`) and refuses startup on
any problem. With no type registered it reads nothing. `build_coaching_services` builds each type's I/O half once from `ServicesDeps`
(the project store, the workspace store, the registry guard, the mode mirror's call); `coaching_engine_setup.build_coaching_reads` puts that mapping
and the one `ProgrammeReader` over it together (`CoachingReads`), after the service container and before the `client/` root, and
`build_coaching_wiring` hands the same mapping to the kernel and the `EngineReader`. No reader holds a copy of it. `coaching_kernel` refuses startup when a type's services do not
fit its descriptor (an undeclared fact, an unknown `after_write` attribute, a ledger a page reads and they do not name, a type
that is not registered). `project_setup.build_project_basis` calls `build_coaching_kernel` at startup, over the packs `main()` read from the store;
`tests/unit/composition/test_coaching_setup_refuses.py` runs the toy and every negative fixture through it,
`test_coaching_setup_inputs.py` the inputs and the services.

Not built in P9, by the RFC's plan: the store and its port (P10, below); the write tool and `settle`'s service (P11, below;
the rest of the sitting interface, P16c, below); pages, the summary, the step at work and the anchor lines (P12, below); the fixed
reader, the day tick and task, the inbound contact, `sitting_day` and the gate (P13, below); the agenda and the kernel's
due-kind evaluators (P19, the return's P21, the review cadence's P22): P9 builds the due-kind protocol, which the toy's due kind exercises.

## The store (P10)

| Where | Holds |
|---|---|
| `src/domain/coaching/projection.py` | the sharded projection: one document per attribute (per key for `keyed: open`), the fold of one value (M1–M3, supersedes, a list's open entries and its `CLOSED_KEPT` 50 latest closed), the record-kind exits' anchors (`exit_of`, `with_exit`), which evidence is in force (`in_force`), the newest per kind, `rebuild_projection` |
| `src/domain/coaching/store_calls.py` | the port's call shapes: `CommitNames` / `CommitReads` / `CommitWrites` (what `apply` names, sees and writes; `pack_parts` are the parts of the commit's one pack copy), `ProjectionRead`, `Page` (with `skipped`), `Appended`, `SittingChange`; `allowed_claim_move`, `sitting_change_problem`, `stored_data` |
| `src/domain/coaching/store_schema.py` | `StoreSchema`: the kernel's and the registered types' field kinds, by attribute, evidence kind, box and package, so a typed field is encoded and decoded by its declared kind |
| `src/ports/coaching_store_port.py` | `CoachingStorePort`: domain records only, no delete; `plan_versions` (P14) lists every saved plan version by kind, `for` and version; `read_pack_part` (P16b) reads one part of a pack copy, for what resolves a pack id, never for a run's facts; `values_by_key` (P16d) reads a `keyed: open` attribute to a limit, for a page; `values_due` its earliest due values to a limit and `values_of` those of given keys, for a chat |
| `src/adapters/firestore_coaching_store.py` | `FirestoreCoachingStore`: the layout (module docstring; `../../08_concepts/DATABASE_SCHEMA.md` §3.8a), the codec, every method in a transaction where it writes, the read `meter` |
| `src/domain/coaching/stored_pack.py` | a type's pack apart from any programme: `StoredPack` (one version), `PackPassport` (the names, the highest version, the version in force per layout) `moved`, the rule of that pointer, and `told`, the line with the digest that the upload and the start both say |
| `src/ports/coaching_pack_store_port.py`, `src/adapters/firestore_coaching_pack_store.py` | the packs' own store (`../../04_solution_strategy/decisions/coaching_packs_in_firestore.md`; `../../08_concepts/DATABASE_SCHEMA.md` §3.8b): a version is created whole and never changed. The upload command writes it; the main service reads it once, at start (`src/composition/language_pack_start.py`), before the registry is built |

Composition: `coaching_setup.build_coaching_store` builds it in `project_setup.build_project_basis` over
`StoreSchema.of(registry.descriptors())`, and `coaching_setup.coaching_export` hands it to the data export as its
twelfth source (`projects/coaching.jsonl`). A programme's first record is its root, written when its project is
created (`programme_lifecycle.py`).

Rules the store keeps:
- **Encodings.** A calendar day is its ISO string (ISO order is calendar order, so the ranges on `on` and
  `performed_on` and the composite serve the string; it never becomes an instant a zone could shift), a wall time
  `hh:mm:ss[.ffffff]` with no zone, an integer a 64-bit integer, an instant a timestamp (aware only, read back in UTC).
  Every typed field is decoded by its declared kind; a field the schema does not name is kept as stored.
- **What this version cannot read** (§5.2.8) is skipped and counted (`Page.skipped`, `ProjectionRead.skipped`), never
  guessed; a later version's keys and entries are written back unchanged on every read-modify-write.
- **The projection equals the fold of the log**: every value record a commit writes is folded into its document in the
  same transaction; anchors move for every value written, in force or not. The record-kind exits are anchored in
  `_exit_plan` and `_exit_sitting` (a sitting by its `closed_at`), so a plan write and a close never contend; the newest
  note per step in `_last_note` (P12: the step at work follows a note-only call).
- **Reads are bounded and counted.** A facts read takes the projection's attribute documents, the small documents,
  the open sittings and the look-back's sittings; `tests/unit/adapters/test_coaching_store_kit.py` counts them on the
  three-year fixture (`tests/support/coaching_store_kit.py`) against a fixed budget and checks every projection
  document stays under 64 KB.
- **Ids.** A commit names its counters (`coaching_current/_ids/counters/{counter}`) and `apply` allocates from them; a
  keyed code record (a return mark, an inbound contact) is create-only by its key, the others take the next id.

## The write tool and sittings (P11)

| Where | Holds |
|---|---|
| `src/domain/coaching/run.py` | `CoachingRun`: whose programme, the zone, the run's instant and origin, the modality, the turn (`TurnRef`, attempt counted), the client's words, the file the run quotes them from when it reads one (`RUN_FILE_KEY`), the record day (the file's own `day` before `RECORD_DAY_KEY`); `day(cutoff)` |
| `src/domain/coaching/write_call.py` | the call (`records` and the required `step`), `parse_call` (a call without its step or naming one the programme does not run is refused whole), the answers |
| `src/domain/coaching/write_rules.py` | the steps a programme runs, the `values_from` sets, JSON-to-typed fields (`coerce_fields`: a string parses as the field's number, whole number, flag, ids, date or time) and its form for an outline, which is never refused for a field (`within_limits`: a text cut to its length; `kept_fields`: what holds, and why each other field or id was left out; both named in the plan's answer), the steps that open an epoch (`epoch_steps`), what the coach never writes, I2 (`is_code_read`, `is_correction`, `same_day_record`), the end of the acquaintance (`held_at_end`, `unplaced`: what `start` and `intake` do not end without, by the type's checklist; `ending_steps`: which of them a write of `bound_for` ends, whatever step writes it), beside `held_evidence.py` (the evidence a step does not end without, `ChecklistItem.held`, and the belief that closes what is short; read by `src/services/coaching/held_reads.py`), the re-run normalisation, a unit plan's line ids and attempt |
| `src/domain/coaching/write_ops.py` | the five ops: `prepare(item, ctx)` (the checks that need no read) and the `apply` each commit runs (the checks that need the reads, the ids, the records); its docstring has the table of where an observation's words come from |
| `src/domain/coaching/outline.py` | a plan's outline from what was sent to the lines stored: entries that point at a line of the version it derives from, what such an entry is refused for, what of a line was cut, left out or is missing |
| `src/domain/coaching/pack_copies.py` | when a write copies the type's pack (P16b), the copy and its parts built inside that write's `apply`, and the version evidence names |
| `src/domain/coaching/quote.py` | a quote matched folded (case, spaces, punctuation, diacritics), exactly once, its span stored as written; the same match in a turn and in a file. Code's own write of a file's words may name their place instead (`span`, `quote_at`; `write_ops._place`, the actor `code` alone), for words that stand there more than once |
| `src/domain/coaching/coaching_tool_texts.py` | the tool's description, its fields' descriptions and every answer (`Tool note:` / `Tool error:`) |
| `src/services/coaching/write_service.py` | `CoachingWriteService.write(run, args)`: each item its own commit, in order; the re-run ledger; `after_write` awaited after each commit |
| `src/services/coaching/sitting_service.py` | `SittingService`, the `SittingInterface`: `open` (with the sitting's plan when the box declares one), `change_plan`, `close`, `report` (P16c), `amend` (record fields for a closed sitting of any day), `keep_state` (what a run's reply said of the plan's parts; for the hooks alone, a type never calls it) and `settle(run)`: the ended days' open sittings closed by their box's rule over `sitting_conditional`, the pointer by `sittings.advance`, then the mirrors' replay |
| `src/services/coaching/sitting_read.py` | `read_sittings`: what sittings are judged over (their evidence, and under the kernel's rule of a line that of the earlier sittings that count; the unit plan, the look-back's sittings, the type's `return.line_only_below`), read before the transaction; shared by the sitting service and a pause's write |
| `src/services/coaching/mode_mirror.py` | `ModeMirror.mirror(user, slug, attribute)` (P16e), for a type that decides its project's mode: the value that was in force when the running unit opened becomes the project's mode, written under the mode it read, once however often it is replayed; nothing on a closed project, nothing when the mode moved meanwhile, no event; the mark is `coaching_current/_mirror` |
| `src/services/coaching/after_write.py` | `AfterWriteDispatch`: a type's `after_write` for its subscribed attributes, and the replay over their values in force |
| `src/services/coaching/programme_lifecycle.py` | `ProgrammeLifecycle`, hook 5's kernel part: at a create the programme's root, create-only and dated in the owner's client day; at a reopen or a new channel the refusal of a project that has none; at a reopen also the value of `project_closed` that keeps the days of the close and of the opening on the programme's record (`src/domain/coaching/project_closing.py`; a close writes nothing, a failed write leaves the project closed), shown on `client/programme.md` and, for two weeks after the opening, in the programme strand of a chat's summary, never of the day's message. At creation and not at the first run: the tick and every run read the root and write nothing without one, and creation has one writer and a retry that completes it. Joined before the type's own part (`joined_lifecycle`) in `project_setup.build_project_commands` |
| `src/services/coaching/kernel_hooks.py` | `KernelRunHooks`: hook 2 declares `coaching` for a registered type's project; hook 1 reads the root, runs `settle`, counts the turn's attempt and binds the handler through the host's `serial`; for a type whose box keeps a plan it declares the answer key `sitting_state` and at the run's end hands its value to `keep_state` |
| `src/infrastructure/coaching/coaching_tool.py` | the declaration, built from the descriptor (one per type; an outline's line names a unit's fields and the type's own, a text one with its length, one of a few words with them, and none of `PlanFields.kept`), and the handler; `records` is a text argument (`decisions/claude_list_arguments_as_text.md`), and text that does not read as JSON is refused as such |

Composition: `coaching_setup.coaching_run_hooks(registry, store, services)` builds the three services and the hooks,
joined before Learning's part at Smart's carrier (`coaching_hooks.joined_run_hooks`, `application_graph.py`).
`ProjectBasis.coaching_registry` carries the registry. With `COACHING_TYPES` empty nothing is declared or bound.

Rules the write path keeps:
- **One item, one transaction**, answered on its own; a refused item writes nothing (its counters included) and the
  items after it still run; a store failure ends the call. The refusal names the fields or the attribute to send, and
  an item that points at a refused one by its label says so (`unlinked_tail`). Every record's envelope is checked (`envelope_problem`, I10)
  before the commit writes.
- **`by` is the call's step**; the coach's actor; the instant moves on by at least a microsecond per item, so same-day
  order is written order. A code-opened `unit` is written `by: unit_plan`, actor `code`; an epoch is opened when
  `bound_for` changes to `intake` or to a step a standing scheme names in `epoch_steps` (a type's list adds to intake,
  never replaces it), `opened_by` that step and written by the step that sets it; the binding in force written again
  (intake's interim stay) opens none.
- **I2** holds for list entries too (an entry is a key) and for a saved programme plan set in force: a second value by the
  same step on the same client day needs a `why` that starts with `correction`, and then supersedes the first. A `plan`
  asks for none (`decisions/coaching_plan_line_alone.md`): its version already says what it replaces, so code sets
  `supersedes` when the step's value of that day is of a version for the same `for`, and leaves it empty for another. The first `outcome` of a list entry (`first_outcome`: a goal, a situation, an event) is
  the next thing known of it and no second value: it is written on the day the entry was noted too, with no such reason,
  and supersedes nothing. An outcome changed, or another field changed with the first one, is held to I2. So it is with
  a pause whose client says later that day what its entry left open (`completes_pause`: a field that held nothing, or a
  contact `unsaid`); a day or a word it held already changes only by a correction. And so with `phase` and `bound_for` when a
  check is answered (`after_check`): the step that made the checked plan mends it, on the same day as a rule, and may say
  once more where the course stands, for each time `plan_check` wrote that attribute after it.
- **A refusal tells every reason that needs no read**, with the words or fields that are taken, so that one more try is
  enough; what only the commit sees (I2, a span that overlaps, an entry that is gone) comes when these hold. The tool's
  own declaration names the words of a field whose owners all take the same few.
- **A plan is stored whole and need not be written whole** (`outline.py`). An entry of `outline` with `line`, the number
  a line has in the version `derived_from` names, is that line, with the fields sent beside it in place of its own (null
  takes one out); an entry without `line` is new. `read_outline` expands them over the base, which is among the versions
  read before the commit (`CheckLog.plans`), before any rule runs, so what is stored and every reader know nothing of
  it; the base's prose and cites come with every version made from it, pointing or not, but for the cite of a list entry
  ended since (`PreRead.ended`). Units of a programme plan that moved to another number with no lineage named are said
  (`Outline.moved`). Refused, each time with what to send: no base (but for a first plan, whose `line` is a number of
  its own and is dropped), a base of another kind or `for`, a line it has not, and a base a newer version was made from,
  or the second of two changes would lose the first. All of these rest on what is saved, so they are told inside
  `apply`, after the re-run keys: a turn run again sends the same plan over what its first attempt saved. A pointing
  write's loose key holds its base too, so a change of the plan an earlier attempt wrote is no repeat of that plan; with
  no base named only the identical write is one, and a reworded one is refused. A field a type no longer has written,
  but which older plans hold, is `PlanFields.kept`: declared, so it stays readable and goes on with the line that is
  taken over; not offered by the tool, left out with a word when it is sent, taken out by null. A line sent with a text
  over its field's length keeps it to the last whole word, or the last whole part of a field that declares what parts it
  (`FieldSpec.parted`, `write_rules.within_limits`), and the answer says how much of how much.
- **Ids are taken last:** the envelope is checked before the commit and `apply` makes every check before it
  allocates, so a refused item moves no counter.
- **A pack copy belongs to the write that calls for it** (P16b): the same transaction writes the value or the plan, the
  `pack_copy` and every part it names, so there is no half copy and a repeated item copies nothing. It is code's record:
  the coach's answer does not name it, and the coach's own `pack_version` is refused. A copy adds to its write the
  copies' counter and the documents `select` reads; evidence with a version reads the frame and the copies' records.
- **The re-run ledger** is in-process (Smart re-runs a turn in the same process), per turn id, the latest 256 turns.
  An identical item of the same step is a no-op in any attempt; in a later attempt `plan` keys on kind and `for`, `observe` on kind and `about`, `add` on attribute and normalised
  value; `note` keys on topic and normalised text in any attempt.
- **A quote of a file is known by its file** (P16d): file, kind, fields and words, looked for among the evidence, from the run's client day on, of
  the kind before the commit, whatever turn, run or process reads the file, and whether it was corrected since. Two reviews of one call running at the same
  moment could still write it twice.
- **Evidence is corrected by records that supersede it** (op `amend`, a role agent's alone; the coach's tool does not offer
  it and is refused): each keeps the day, instant, step, turn, words and source of the old one, so a chain lies in one
  client day and `evidence_since` can leave out what is superseded or withdrawn with no other read. The commit reads that
  day and corrects only what nothing supersedes yet: of two at once the first stands, the same one again is on record,
  another is refused with what stands instead. When the newest record of a kind is withdrawn, the commit looks for the
  one before it by one query of the kind, so `_latest_evidence` stays the fold of the log. `corrected_at` is when a correction last changed the fields
  (`counts_from`: since when it can have been counted for them). `named_at_first` keeps the
  names the first record gave, and a plan line is counted by those (`EvidenceRecord.line_fields`): an id given later
  neither finishes a line that is over nor opens it.
- **Sittings** change in place only through `sitting_conditional`, or inside a pause's commit. A new one is written by a
  `commit` that read the day's sittings (`CommitNames.sittings_on`) and holds its key, so two openers at once make one.
  Hook 1 runs `settle` at every run start, and it replays the after-write mirrors.
- **What a sitting is judged over is read before its transaction.** A sitting that changed meanwhile is answered so and
  not written over; a pause whose day got a sitting after the read reads again (`STALE_ATTEMPTS`).
- **An entry ends** by `set` with `status: ended` (any list attribute but `pauses`); a `last_replan` marks the open
  triggers it names `taken`, code's records in its own transaction.
- **The write-time note:** an answer that wrote something by a step whose skill is neither in the run's history nor
  loaded by the run so far (`ProjectRun.skills_loaded`) ends with a `Tool note:` naming the
  skill, once per step in a run; the write stands.

Reads of a sitting's step: a close, an amendment and a late report read the evidence since the sitting's day, the
unit's plans and the look-back's sittings (a trial's: its day's alone), plus the open sittings (a close) or the reported day's sittings
(a report). An opener reads the open sittings and the unit's plans, and in its commit the pauses, the pointer, the
open and the day's sittings; for a box that declares a plan, also the goals, the situations, the events and the requests, whose
entries a part may name (`change_plan`: these four, the open sittings and the unit's plans). A pause that may start today adds
the open sittings, and the rest only when one of today is open. A run's path is as it was unless an ended day left a
sitting open.

**What a type's own tool gets of the kernel (P16f).** Hook 1's kernel part hands the type's part, which runs after it,
the programme it bound to the run (`ProjectRun.programme`, a `BoundProgramme`: the `CoachingRun`, the same counted write
the `coaching` tool uses, and the facts the run's start read, so that a type's own line costs no second read), None when
the project has none. Composition gives the type the `SittingInterface` (`CoachingKernel.sittings`). `standing` says
where a box stands (status, `bound_for`, the last weeks' sittings, the pointer and the unit plan's lines with their
fields and the day the plan was saved, stamped by the kernel, so a type never makes a stamp); a `report` with `of_line`
is of its line alone, beside the day's sittings of other lines; `look` is the view an open sitting would be judged by
now; `feed` merges record fields onto the open sitting and judges nothing. None of the three moves the pointer.
`open(..., record=)` gives a new sitting record fields with its first write; one that is open already keeps its own.
`amend(run, box, key, record_fields, why)` adds record fields to a closed sitting, whatever its day, and has it judged
again with the evidence of this turn: for what comes in after the evening, as Learning's call does. It refuses an open
sitting, one that is not there, and an amendment with no field.

**What a sitting of a line may still owe** (`LineRule.owes`;
[`every_lesson_has_its_call.md`](../../04_solution_strategy/decisions/every_lesson_has_its_call.md)). The need looks at
the sitting's own record and never at the line over several sittings. The kernel writes the debt itself, however the
sitting was opened (by the coach, by code's fallback, reported whole), so no way of opening goes round it, and a trial
gets none. Whoever settles it is the type's own code (`amend`, by the sitting's key; its fields may be a function of what
the record holds, as `feed`'s are). Once it is settled the text the sitting kept for later (`kept_text.py`), which asked
for it, is not posted (`line_rule.settled`). A record without the field owes nothing, which is how sittings of
before the rule stay as they were judged. The fields of `Box.by_code` say nothing of the client: they are no sign that a
sitting was held, the kernel's summary leaves them out, and the pages show only the one still owed. A sitting opened
with origin `fallback` carries the flag `fallback_open`. A lesson op of Learning reads about 40 documents over a full window, at the call
and never at a run's start.

**An end nobody spoke judges nothing** (`LineRule.unsaid_by`). A type names the closers that only saw a silence, the
day's end among them. Such a close may say why the talk stopped and never holds the line back: with everything answered
the sitting is done, or owes what it owes, and `ran` is `yes`; with something missing it is `partial` with no flag.
Once anybody has said how the line ran, their word counts. A line that names nothing is never covered by such an end, since
one answer or one saved word does not say how much of it was run: it waits for somebody's word, the coach's or that of whoever
brings what the sitting owes.

**A sitting's plan** (`sitting_plan.py`; RFC §5.3.2). A box that declares `Planned(word, unplanned)` is opened with a
plan: `why` and one to eight parts, each a name, a sentence and the ids it works on; code gives the numbers. The type's
own tool carries the piece `plan_schema(word)` and hands it on as it came: `open(..., plan, known)` at the opening,
`change_plan(run, box, change, known)` beside any later call while the sitting is open. The plan is judged only where a
new sitting would be written, in the opening's own transaction, so a repeated opening changes nothing and a refused one
writes nothing. An opening that meets an open sitting with no plan gives it the plan sent, by the way of `change_plan`,
when it names that sitting's own line (`line_versions.same_line`); for another line it is refused with the line that is
open. The plan as first written never changes; a change (parts added, parts left out, why) is appended under it, and the
store refuses anything else (`sitting_change_problem`). A sitting code opens (an origin in `unplanned`), one reported
afterwards and one stored before there were plans have none; an open one takes its first plan from the next opening or
`change_plan` that brings one, and until then the summary says in the plan's place that it has none
(`strands._plan`), since the coach may have met no other word of it. A part that stands already is not added again. Ids come as a list, a text with commas or
JSON (`id_list.py`), and one that differs only by case is stored as the known one. `known` is for the ids of a type's
own ledgers, which the kernel cannot read.

**Open points** (`open_points.py`; RFC §5.3.4). Off unless a type's box declares `NamedThings.open_points`: then
`TypeDescriptor.attributes` holds the kernel's attribute `let_go`, the tool's schema its field `thing`, the index and the
listing `client/open-points.md`, and a chat's start reads more. For every other type the word, the page and the reads do not
exist; readers of attributes go by `descriptor.attributes`, not by the vocabulary of the kernel. Learning
declares it, with what a can-do rests on (the pack's `uses`) and the day an item is checked again (`learning:item_label`).
- *Letting go* is `add attribute=let_go value=<id> why=…`. `write_reads` brings the unit plan in force, the pointer, the
  open sitting's line, every saved plan and the log of `unit` for that item alone (`PreRead.letting`); the commit holds to the plan's document and the pointer it was
  judged by, and a plan that moved meanwhile is read again.
- *What the programme plan gave an ended unit* and no line took is counted too (`OpenPoint.given`): the same read brings the
  programme plans, and `PointsRead.programme` is the one the units stand in. How long that plan is against the agreed days
  is said in the programme strand of a chat from the same read (`strands._length`, `sitting_day.agreed_day_after`).
- *What it costs* a chat's start, in documents on the store kit, one sitting a day: the toy with one saved plan and no
  sitting reads 48 instead of 46; after three units of eight sittings with twelve answers and two plan versions each 118
  instead of 80; after six 186 instead of 80; one more for each saved version of a programme plan. It stops growing with sittings and answers at the look-back of 140 days. No
  round trip is added (a test counts the rounds). A read that fails says "not computed".

**How the plan stands** (`sitting_state.py`; RFC §5.3.2). The kernel declares the answer key `sitting_state`
(`ProjectRunHooks.answer_fields`) for each registered type with a `Planned` box, in the type's own words for a sitting,
and for no other project. Its value is one string, every part that stands with `not reached`, `in work` or `finished`
and a mark (`alone`, `with_help`, `not_done`; `alone` and `with_help` read without `finished` too, `not_done` only of a
part that stood in work or finished before); `none`
where nothing is due. `KernelRunHooks` reads it when the run ends
(`_keep_state`), after the run's tools, so the plan it is held to is the one the reply left:

| Run | Due | Absent, `none` or unreadable |
|---|---|---|
| chat, a planned sitting of the day was open when the run began, or the run's turn opened it, gave it its plan or closed it | its parts | a miss |
| chat, else | none (a whole state said all the same goes to the day's last planned sitting) | nothing |
| call review, the call's day has a planned sitting that is open, or that the review itself closed | its parts | a miss |
| call review, else | none: a closed sitting's plan and state are shown, and a value said all the same changes nothing | nothing |
| the day's message, a reminder, another background run; a run with no reply; a prefix that predates the key | never read | nothing |

**The turns of a plan** (`sitting_state.turns_line`). A box that declares `Planned(turns=True)` has each part of a new plan
say how many of the client's messages it is meant to take (`PlanPart.turns`; a change may say it). `sittings.heard` keeps,
with each message counted after the opening one, the part it came to (`SittingRecord.message_parts`): the one in work, the latest
of several; with none in work, as between two parts or before a state was said, the first in the plan's order that is not
finished; none once all are. So what is left and what is still needed are counted over the same messages. While the
sitting is open its state shows one line: planned and had by part, the sitting's sum as first planned, which message this
is, how many are left and how many the unfinished parts still need. A plan with no numbers, one stored before them included,
has no such line.

**The size of a sitting.** `SittingRecord.messages` is how many messages of the client's it holds: the one that opened it,
then one for each chat run while it is open (`SittingService.heard`, called by hook 1 beside the contact, before the
record is read). The count stands on the open sitting itself, so no closer and no fold can lose it, and `last_message`,
the turn counted last, keeps a turn that runs twice from counting twice. Runs that code starts, call reviews and reminders
count nothing. None: a sitting reported afterwards, held in a call, or older than the count. It is a fact for a type to
show; the kernel refuses and computes nothing by it. A failed count is logged, and the run goes on. The cost is one query a
chat run, and one transaction while a sitting is open.

`SittingRecord.state` holds the parts, when they were said, when the run that said them began (`started`: a run that
began earlier, or the same one again, changes nothing), the time of a later miss and the parts the last value did not
say. A miss changes the last two alone, so what was said is never erased; the store holds to it (`state_problem`). It
leaves `started` too: a later run that said nothing overtakes nobody, and the state of an earlier run that ends after it
is kept. A run that began before the sitting had its plan, and did not give it one, owes nothing: it was never shown the
parts. A closed sitting takes a state too, from an answer to the client: `sitting_change_problem` lets that one field change, and nothing is judged, no
exit written, no pointer moved. A value that reads in part keeps what reads, part by part; the rest stands as before and is
named in the next message, whose last line then says the words that read (after any miss too). Numbers share the words
after them when a comma, a slash, `and` or a space alone joins them; `to` or a dash between two is the whole stretch; any
other sign there, or words that end in a colon, leaves the part before it unread. In a value with no `p1` in it a bare
number at the place of the id is that part (`1 in work; 2 not reached`); a number among other words is none, and such a value
reads whole or not at all, since a bare number may also count the parts. A value over 4,000 characters is not
read at all: a miss. A part named with the state's own words (`in work`) is read by them
when nothing else is said of it.

*What it costs.* A run's start: nothing (the sitting is read already). A run's end, for a type with the key: one query (the
day's sittings) for a chat or a call review that replied, and when a state is due one transaction more (two documents
read, one written); a second round only when the sitting closed in between. Other runs, types and projects: nothing.
`finish` is awaited before the reply goes out, so a failure is logged and passed over, and the wait ends after
`STATE_SECONDS` (2).

Held for later PRs, by the RFC's plan: I7, `plan_check` pending, `under_check`, `uncited_conclusion` at write time
and the reference forms `attribute:key` and `sitting:today` (built in P14, below; the plan-line forms `u2`, `u2:l3`
stay held); the day-run refusal (built in P13, below); a span's end and the return service (P21; the span's end was not in P13's
row and stays held, an owner question below; an open pause, or a stop, is ended by its `resumes_on`, which the tool's texts
and the summary say). The gate pages, the re-run
note, the summary and `TurnRef.seq` are
P12's (below).

## Pages and the summary (P12)

| Where | Holds |
|---|---|
| `src/domain/coaching/step_at_work.py` | `rests_now`: the sections and the practice a type leaves out while the programme is bound for a step (`StepUse.rests`), read by `summary.py` and `day_message.py` alone; the steps at work (the bound-for step, and the latest coach call's step until its exit is written after that call; at most two; `start` before any write), a step's exit (`StepUse.exit_write`, else `EXIT_WRITES`), and the progress items of a step's checklist after its last exit (for intake within the current epoch; its exit row: the placed beliefs and the type's intake fact); an item of `entries` is a line only while an open-keyed attribute holds nothing at all, which the reader asks by one document; the items of `told`, what only the client can say, stand on one line in the type's words while the record holds nothing of them; a belief still open whose sample is in says so |
| `src/domain/coaching/summary.py` | `render_summary(input, kind, uncut)`: the anchor lines (or the one line of a pause or a stop), then the sections of the run's kind within the bounds (below); `Summary.cut` names each section cut |
| `src/domain/coaching/strands.py` | how the programme goes, for a chat: the kernel's strands (programme, the last sittings, life, how; the open sitting with its plan and how that stands; for a call review the same of the day's sitting, `reviewed`), and `state_reads`, what a chat reads of the type's own for them |
| `src/domain/coaching/standing.py` | `Standing` (`Facts.standing`): the longer read behind the strands, and what it says of a unit: held, begun and done by words over the plan's versions, passed over, the line after; `touched`, the ids the open sitting's plan works on (None: it has no plan); `points` (`PointsRead`), what the open points are counted by |
| `src/domain/coaching/value_words.py` | a value's fields in words: free text quoted on one line (a list as its entries) and capped (the summary, the progress section), whole on a page; `whole_words` for the line at hand |
| `src/domain/coaching/summary_texts.py` | every text of the summary, the anchor lines and the pages (code texts: they ship by deploy) |
| `src/domain/coaching/pages.py` | the `client/` pages and the gate windows, rendered from records (layout below) |
| `src/services/coaching/programme_reader.py` | one per graph (`CoachingReads.reader`), shared by hook 1 and `client/`; `ProgrammeReader.read`: one `read_projection` of every attribute (a keyed-open attribute's keys from the checklists), the open sittings, the sittings of the last two weeks, the pause spans, the type's facts (a failure or a refused answer: "not computed"), the next line while a unit is in progress, the current epoch while intake is at work, the progress window's evidence; with `state=True` (a chat's start and `now.md`) also `Facts.standing`, below |
| `src/services/coaching/client_pages.py` | `ClientPagesService`: `read`, `texts` (every page a path names, for one search: what the pages share, the root, the facts, the copy, the values and the plans, is read once for the call, `page_reads.Once`), `listing`, `history` for one project's programme; refusals are `WorkspaceRefused` |
| `src/services/coaching/page_reads.py` | what a type's page declares it reads beside the facts, read when it is opened: the keys of an open attribute and a ledger's rows to `PAGE_READ_LIMIT` (2,000), evidence in its window (one query for all its kinds), an open attribute's earliest due values to `DUE_READ_LIMIT` (30; with a sitting open, the keys `PageRead.line_keys` makes of its line and `PageRead.plan_keys` of the ids its plan touches instead), for a chat's sections alone the values of the keys the next line makes while no sitting is open (`line_values`), and an evidence kind in a longer window than its other readers have (`line_evidence`), both given under `PageRead.answer` and read only in a run that shows `Views.line_state` (`read(line_state=True)`: a chat, `now.md` and the open-points page, which shares its read; `PageExtra.partly` names those of given keys with a document that could not be shown), a part of the pack copy in force (`pack_reads.py`, shared with the plan check); a page cut at the limit says so. A run's start performs no page's reads; a chat's performs `strands.state_reads` by the same rules, all at once and each failing alone (`read_state`) |
| `src/services/coaching/kernel_hooks.py` | hook 1 also reads the programme after `settle`, renders the summary for the run's kind (`run_kind`: chat with the owner; a reminder's run; a call review, a background run with a record day; any other background run as a reminder's), opens a later attempt with what the earlier ones recorded (`CoachingWriteService.recorded`), tallies the tool's answers and, at `RunStart.finish`, keeps the state of the sitting's plan and logs the run line |
| `src/services/coaching/prompt_parts.py` | hook 7, `PromptPartsReader.parts`: whether the project has a programme, so that its block names `client/`; one read, asked when a generation's block is built; a failed read raises, and the host builds a block without it for that turn |
| `src/domain/coaching/fold_view.py` | hook 8's texts, pure: `fold_text`, what the fold is shown of the records; `held_since`, whether a sitting was held in the folded session; `handoff`, how the Handoff section is stored under its day |
| `src/services/coaching/fold_records.py` | hook 8, `FoldRecordsReader.records`: one read of the programme as for a chat (`state=True`), the summary's strands uncut, every counted fact; a failed read is said in the block, never raised; for a type with a half of the fold also the places to look (`TypeFold.places`), before the counted facts |
| `src/domain/coaching/extension/fold.py` | what the kernel and a type's half of the fold tell each other: `FoldTalk` (the folded turns, their client days, what each has on record, what of these days quotes a file), `FoldItem`, `FoldResult`, the protocol `TypeFold`; `result_of`, what the coaching tool's answer to one item came to |
| `src/services/coaching/fold_writes.py` | hook 9, `FoldWriter.write`: each item checked, given to the type's half and counted; `read_talk`, which hook 8 uses too |
| `src/domain/coaching/talk_read.py`, `src/services/coaching/talk_read_queue.py`, `talk_read_task.py`, `talk_archive.py`, `talk_keeper.py`, `src/composition/talk_read_setup.py` | hook 10 and the reading of a talk after its fold: the mark, the offer, the task `coaching_talk_read`, the day's earlier words, who deletes the kept turns; the wiring: one keeper for the tick and the task, and the task's calls (`TalkCalls`) |
| `src/services/coaching/card_count.py` | `count_cards`: the kinds of a type counted off the event loop within `CARD_SECONDS`, each failing alone; shared by hook 1 and hook 8 |
| `src/services/workspace_service.py` | the `client/` root (`ReadRoot.pages`): `view`, `grep`, `history` for the run's project only; every other command refused `read_only`; `projects/<own slug>/client/…` is read as `client/…` in a project that has the pages, unless a live file of the project stands at that very path |

The seam (`src/domain/coaching_hooks.py`): `ProjectRun.skill_names` (the skills whose body the run's history shows,
`visible_skill_names` over the neutralised history; a project turn's `Tool result: [Skill "x" vN]` line counts) and
`ProjectRun.seq` (the next seq of the history read; it fills `TurnRef.seq`); `ProjectRun.hints_given` (the hint cards the
talk still shows, put into `Facts.hints_given`, so that a card's rule can leave out what the talk holds); `RunStart.finish(RunEnd)` (awaited once
when the run ends, with the skills the run loaded); `ReadRoot.pages` (`ClientPages`: read, texts, listing, history). Smart
reads the history before hook 1 for both. Composition: `build_coaching_reads` builds the reader, `with_client_root`
adds `client/` only when the registry holds a type. `coaching_prompt_parts` builds hook 7 and
`coaching_fold_records` hook 8, no-ops on the same condition. `coaching_folds` builds the types' halves of the fold
(`TypeEntry.fold`, for a descriptor with `writes_at_fold`; one without the other writes nothing and is logged) and
`coaching_fold_writes` hook 9 over them.

**In the cached prompt** (hook 7; `decisions/coaching_texts_read_from_pages.md`): the project block of a programme names
`client/` beside the project's folder (`PromptParts.read_root`, given whenever the programme has a root), and nothing of
the programme's own. The unit's plan is a page the summary names beside the unit, a type's reference text a page of the
type's (`Views.pages`); the type's page and the step texts say when each is read. When the read fails, the turn runs on
the stored prefix, or on a block that is neither held nor stored (`ProjectPromptContext.incomplete`). The host still takes
keys and names of states from the hook (`PromptParts.parts`, `holds`, `RunStart.summary_for`, `RequestFrame.block_holds`);
no type fills them, and taking them out of Smart's shared path is deferred.

**At the fold** (hook 8; `decisions/coaching_status_at_the_fold.md`). The coach of the next generation comes in with none
of the talk; its own word on how the sitting went is the section Handoff of `state.md`, which stands in every turn's state
block. `ProjectFoldTask` asks the hook once, before the call, and shows its text as the last block, `type_records`:
whether a sitting was held in the session, the sitting held last with its plan and marks, `client/now.md`'s strands uncut,
and every fact of the type's `dues.cards` that holds now, of every kind of run (a run is handed the few that began last,
`cards.foremost`, so a fact can hold for weeks unseen). The type's `FOLD.md` says what the fold makes of it.

- **Held in the session**: a sitting not yet closed by code alone (`KernelCloser`) whose opening, plan change, word on its
  parts or close falls after `ProjectSession.folded_at`; with no fold before, any sitting. The day's end closing an old sitting is
  no sitting held. Code goes by the record alone: a talk that ran as a sitting whose opening was refused is none, and
  the head lines claim no more.
- **The day is code's.** `fold_view.handoff` puts the head line: held, `Status of the {sitting} as of {day}` and the
  fold's text in place of all that stood there; not held, the earlier status word for word under its own day, then
  `Since then, with no {sitting} on record, as of {day}` with what this fold wrote in place of what the last such fold did; with
  no status yet, `As of {day}`. The parts the fold copied back are taken out first. The day is the client's, by the same
  cut-off hour as everywhere in the kernel.
- **Failures.** Records that do not read or do not render: the block says so, and a status that stands is kept, the new
  words beneath it under a head that says it is not known whether a sitting was held. A fact that could not be counted is
  named above the list. An answer with nothing in the section gets no head line, so the host's check for an empty section
  refuses it and the fold is asked again. A fold that fails leaves `state.md` and the conversation as they were.
- **Length.** The head lines count towards `state_max_chars`; nothing is cut, an answer over it is asked for again.

**A talk read once more** (hook 10, `ReadsTalk` in `extension/fold.py`; `decisions/fold_writes_type_records.md`). A type may have
the sittings of a folded talk read by a model that has nothing else to do. Between the archive and the cut the host asks
`TalkReadQueue.talk_leaves`; a talk that holds an unread turn of a sitting the type reads is taken: its turn numbers go into the
mark `coaching_current/_talk_read`, one task is queued, and the host leaves the turns. A hook
that fails, or that the host cancels at its limit of time, takes the numbers back, and the turns go with the fold.

- **The seam.** `reads_sitting`, `requests` (more than one call, made side by side), `items` of each answer, `labels` once the
  items stand on record. The kernel holds the turns, calls and writes; the items go through `FoldWriter`, so quote, typing and
  the type's own refusals hold as for the fold. An item on a turn that is not being read is dropped. Learning
  implements it for its assessment meetings, and with the switch at `lessons` for its lessons. A type that reads more than its programme plan rests on says
  which sittings the plan waits for (`PlanAwaitsReading`); one that does not has it wait for all. Without a reader (`build_talk_reader`) composition gives the fold no hook 10.
- **Read once.** `waiting` are the turns taken and not read, `read` those read that may still be stored. A turn the session
  keeps is read at the first fold that sees it; at the fold it leaves by it stands in `read`.
- **Nothing is lost by a crash.** A turn goes from `waiting` to `read` in one step and is deleted after it. A mark `running` holds
  for 30 minutes; a delivery that finds it comes back when that is over. A call without an answer writes nothing of the
  others, and an item the store failed to take (`FoldWritten.broken`; a rule's refusal is an end) is not lost: the whole reading is made again
  15 minutes, 1, 4 and 12 hours after the first (`ANSWER_WAITS_S`), five in all, then the turns go unread and the log has an error. Who waits
  for a reading to be over waits for the mark (`done`, `failed`): it comes in every case, at the latest with the tick below.
- **Which turns are a sitting's** (`talk_read.sitting_numbers`): by number, from its opening turn to the one that closed it. Of a meeting
  that two folds cut, the middle holds neither: the count of its messages tells that it went on past the first fold.
- **Nothing stays.** `coaching_day_tick` looks at every programme's mark, closed, unbound and locked ones too: what has waited
  47 hours (an hour under the two days a turn may be kept, since the tick is hourly) is given up, what was read and not
  deleted is deleted.
- **The day's earlier words** come from the archive when an earlier fold of the day took them: no id, not typed, so they count
  as said and can carry no quote. An archive lies under the month of its fold, so the task carries when the fold before its own
  was (`TalkLook.since`), and the months looked in begin 31 days before that. When the archive does not reach back to the day's beginning, `sees_day_before` is false.
- **The switch** `COACHING_TALK_READ`: unset, `lessons` on Cloud Run and `assessments` elsewhere; `lessons` has Learning's lessons read too
  (`coaching_learning/ENGINEERING.md`, "Lessons read too"); `off` keeps no talk, and one kept already is deleted unread.
- Tests: `tests/unit/coaching/test_coaching_talk_read.py`, the host's side `tests/unit/services/test_project_fold_task_writes.py`.

**What the fold writes** (hook 9; `decisions/fold_writes_type_records.md`, `fold_puts_the_record_right.md`). The fold's answer asks for records of what the
talk showed and nobody wrote down; code decides, one item at a time (`fold_writes.py`).

- **The kernel checks**: the number is one of the folded turns; the words are the client's and known to have been typed; the
  quote stands in them exactly once (for a kind of `TypeFold.answer_kinds`, in the answer). The finder (`quote.py`, the
  coaching tool's too) looks at the words as they are read: the marks of italics, bold and code are no part of them, in the
  text or in the quote, and are not kept with the words (`src/domain/emphasis.py`). The type's half then says what
  the item means and writes or refuses it. The write it is handed takes observations, corrections of evidence (`amend`) and
  the values of `TypeDescriptor.fold_sets`; anything else is refused as `OBSERVES_ONLY`.
- **An item that names a record** (`FoldWrite.record`) rests on no turn: it goes to the half with a run of the fold's own day,
  after every item of the talk (`decisions/fold_puts_the_record_right.md`). `FoldTalk.evidence` is all that is in force, of any day.
- **The end of a sitting nobody ended** (`FoldItem.end`, `fold_ends.FoldEnds`). Only when `FoldTalk.quiet`; not with another sitting open or a later
  one held. The close is the sitting service's with a closer of the type's, so the line rule judges it and moves the pointer; `still`, judged in the
  close's own transaction, refuses a sitting whose `last_message` the talk does not hold. One closed already is given what its record lacks. The text goes to
  `KeptTexts.keep(by_day=True)`. Items that name a sitting come after the talk's and before the other amendments; `FoldResult.filled` counts the gap as
  answered although the sitting still stands in the record.
- **Gaps.** A half that is a `KeepsGaps` says what the record lacks (`Gap(id, kind, about)`), before the items and after them. The
  log line `gaps asked=… written=… left=… refused=… skipped=…` counts each by kind and names the open ones, which the next fold is asked
  about again; `gaps shown to the fold` is logged at hook 8, since hook 9 is not called by an answer without items.
- **The run is the message's** (`CoachingRun.as_of`): its records carry that message's instant, client day, turn and words,
  and the actor `role_agent:fold`. So a verdict that comes after its sitting closed lies in that sitting. These records judge, open or
  close no sitting and move no pointer.
- **Applied again**, the same items write nothing: an observation of the same message, kind, fields and words that stands on
  record, whoever wrote it, is answered as already written (`PreRead.filed`), in any process. The commit looks once more in
  its own transaction (`CommitNames.evidence_on`), so two deliveries at the same moment write it once.
- **Failures** are lines of the log: a refused item with its reason, a read or a write that failed. Nothing is asked again.
- **The next plan** may have been made between the talk and its fold, without these records. How many came after that day's
  plan run is logged, and nothing is done about it.

**The summary** is one turn-local part, `wrap_system`-keyed, at the end of the last user message, after the stored
history and the thread note: never stored, uncached input on every turn. A chat run's layout: the anchor lines (an open
sitting of a held box first, then each step at work whose skill is not the common text: "step at work: `s`. Its text,
`k`, is shown above: act by it." or "... is NOT in this conversation: call `use_skill k` before you answer."), the
header (one sentence on how to read what follows), the re-run note, a failed plan check, the end of a unit with no line
left, a progress section per step at work, the open re-plan triggers, the strands, with no sitting open what the client asked to work on, then the direction and the ids in
force (only while a step that writes by them is at work, `summary.PLANNING`; the ids also while a plan is `unchecked` or
its newer version `under_check`), today with whether it is an agreed day, the policies in force (the `reader: text`
switches; none exists yet, so the section is empty in production) and the records this version cannot show. The day's
message gets the header, the strands but for what serves a reply or a plan (no asked for, no line after the next one, no
lists of ids in the last sittings' records; with a sitting open neither its plan nor how that stands), and today; a small
one (`DayMessage.small`, read back from the event, whose line says when the ladder made it smaller) the dates ahead, their
wishes and today alone; no anchor line, progress, ids or policies, since that run records nothing. A reminder's
run gets the header, the status, the next line's `what` and the client's open wishes on how to be coached, since it speaks to them; a call review the header, today, the plan of the day's sitting with how it
stands and the parts due, the type's sections and the client's open wishes. A failed read is the one "record not read" line, and
every write of the run is refused.

**The strands** (`strands.py`; the table of what each says is its docstring and RFC §5.3.4). With no sitting open:
programme (in a chat how long the whole programme plan is, when the open points' read brought it; the next line whole with its answers, but without the fields a type keeps for the line at hand (`plan_fields.line_at_hand`) once the day had its sitting, and until a sitting opens a line under them says where the text of the
box that makes sittings is), the open points of a type that declares them, the last sittings, the type's sections with `outside`, life, how (each wish whole: a cut leaves out whole pieces of that line, `Strand.pieces`), asked for (the open
requests, whole or by the id alone when the others leave no room, the situations with no date and, short, the interests, each by its id, the newest first, within 900 characters; no line when
there is nothing). With one open: its plan whole when it has one, its line, how the plan stands (a line for
each way to stand, a miss of the last reply said in the first), how each thing the line names or the plan works on was
answered, the open points the plan works on, the key and the parts due, the type's sections with `inside`, how. A finished part none of whose ids was
answered in the sitting shows `no answer recorded for ...`; code never changes the mark. The answers are
`NamedThings.toward` and `.here` over the one view, and the client's own goals, situations, events and requests are left out of
them, since no answer is of one. The last sittings say of each plan how many parts were finished and what the others
came to (`state_line`). A call review's read holds no evidence, so it shows no answers, accuses no part and says in one line that they were not read. `Facts.standing.touched` tells a section what the plan works on, to show only that. All but the type's sections are the kernel's, on declarations alone; a type's section stands
among them and can take the place of none. What it takes for a type to say more: `Box.named` on the box that makes
sittings (the fields of a plan line that hold ids, the evidence that answers one, its pages; the closing rule goes by the
same declaration) and its `ending_field` (the
record field that repeats how a sitting ended), `SummarySection` (with `always`, for a section that a reminder and a small
message of the day show too, `kept`, for a short rule that is never cut, and `whole`, what it says where nothing is cut, for one too long to stand whole under every
message), `Views.beside_line` (a few words beside a plan line the strands name),
`Views.line_state` (how each thing the next line names stands with the client, right under that line, in a chat in which a sitting may be
opened and on `now.md`; never cut, and the summary grows by it, so the type bounds its length; the kernel's count after it says, in every run, what goes toward finishing the line and what is still to come; the fold is given `now.md` without the state, `render_summary(line_state=False)`), and
`Views.state` (what its sections read beside the facts). Startup refuses a name in any of them that the type does not
declare (`validation.py`).

*Its read* (`ProgrammeReader.read(state=True)`, in documents a turn): the sittings of the running unit beyond two weeks,
back to its first plan and at most `LOOKBACK_DAYS` (140); the evidence of 14 days, once, when an answer or a section
needs it, or back to the day the line at hand was begun; what `Views.state` declares, each within its bound. They run
beside the type's facts and the check in force, and a ledger the facts were made of comes with them
(`TypeFacts.ledgers`), so a chat's start takes as many rounds as any other run's. The unit's plan versions cost nothing more: the next line's
read brings them. On the store kit's three-year toy (two sittings and eight evidence a day, far above a real course) a
unit of 40 days adds 44 sittings and 120 evidence to a read of 70; the cost follows the unit and never the programme's
age. A failed type read is logged and named in `PageExtra.unread`: its strand says "not computed", the others stand.

*What is answered toward a line* is one reckoning, `NamedThings.toward`, asked by the strands and by a close under the
kernel's rule: the evidence of the line's sittings that count (`sittings.counted`, over the versions of the plan) and of
the open one. So a thing a revision added counts when an evening of the line answered it in passing. An answer given in
another line's sitting, or in none, does not count; the strands show it apart, since the close asks for it again. With
no sitting open, today's answers that no sitting took have a group of their own (`sittings.loose`): they count once a
sitting of this line is opened today. An answer of an earlier day that lies in no sitting is named with its day while a
report of that day would still bring it to the line (`sittings.left_behind`: since a plan held the line, on a day with no
record of it, within the break after which evenings no longer count). A line nobody began shows its answers when one of
these two is among them: a refused opening keeps its answers, and nothing else would tell of them. A turn's records are its sitting's: when one turn closes a line and records an
answer in the next line's sitting, that answer counts toward the first line too. A close makes three
queries before its transaction, whatever it finds: the unit's plan versions, the sittings back to the first version that
held the line, and the evidence back to the first of them that counts, all within the look-back. A rule a type wrote
itself (`SittingRule.by_line` None) is not under this: it counts within the line's own
version and by the earlier records, so the strands may show as answered what its close asks for. No type has one today.

*An answer that names nothing* (`NamedThings.unnamed`: of a kind that answers, with none of `evidence_fields` nor
`other_names` filled) is written as any other and counts toward nothing; `observe` says so in its answer, with the fields
that could have named it. Code does not guess the thing.

*"Known", and what speaks against it* (`NamedThings.known`, `known_marks.py`): the answer to a `set` that calls a thing
known names the evidence that went wrong with it since the key was last judged, the newest three by id, day and words. A
record that a correction replaces, and one with no value, is no judgement. The value is written as sent. The read is made
for such a write alone: the key's log, the few single values the declaration names (`KnownMark.reads`, handed to `of` as
facts), and the evidence from two weeks before that judgement's day, since a call's or a file's evidence is of an earlier
day than the one it is written on.

*A day a value falls due on* (`Attribute.due_field`), *once it has come, is settled by the next judgement that calls the
thing known* (`merge.day_answered`, `NamedThings.known`): a `set` of such a value on that day or later that names no new
day keeps none, and its answer says so. Any other value leaves the day standing as due, and the answer asks for a new one:
a thing found weak is not lost for want of a day. Before the day, or with no value given, the day stands. So what reads the
days (the store's `values_due`, the type's sections and cards, the open points) calls no check due that was passed.

*What a type answers in a ledger of its own* (`NamedThings.own_ledger`, a predicate over an id): a sitting's plan may work
on such an id when the type vouches for it (`known`), but its answer is never evidence. The strands ask for none, call
none of them unanswered and do not accuse a finished part that names nothing else; the type's section says how it went.

**The pages** (`client/`, generated per read; every physical line starts with its record's id and kind; free text
on one line, backticks and angle brackets escaped, wrapped at 1,000 characters): `index.md` (pages, attribute forms,
grep forms), `now.md` (the summary uncut, no anchor lines), `for-client.md` (givens, goals, situations and the type's
beliefs, no standing, no engagement, no notes), `about.md` and `programme.md` (the attributes whose `page` names
them; `programme.md` adds the return marks), `notes.md` (by month, newest last), `open-points.md` (of a type that declares them), `sittings/<yyyy-mm>.md` (each with its plan, what changed in it and how its parts stood; a part left out on the way is not counted and is named),
`evidence/<yyyy-mm>.md`, the type's pages (those in a folder are listed in it, and a search of `client/` does not open them), and the gate pages `evidence/unit-<u>-a<n>/<page_by value or other>-<k>.md`:
the evidence from the attempt's unit value to the next attempt's, from what a gate reads (never `asked_text`), each
window at most `VIEW_MAX_BYTES` (100 KB) with "window k of m" and whether the attempt's `unit_result` cites one of
its records. `history client/<page> pattern=<text>` lists every value of the page's attributes, an attribute and key
a group, newest first, filtered case-folded, cut at `VIEW_MAX_BYTES`. Pages compute on the client day in the run's zone
(`run_project.current_run_zone`: the owner's profile zone, which Smart sets around its tool loop; UTC when unknown),
so `now.md` dates as the run's summary does. The times of day (a sitting's opening, its plan and the changes) are the
client's in both: `SummaryInput.zone` is the run's (`value_words.clock_words`; with no zone known, UTC, and it says so).

**The run line** (`coaching.run`): `docs/07_deployment/LOGGING.md` § The coaching run line.

**Bounds.** The summary stays under 6,000 characters (what it says of an older block comes on top, and so does what
`Views.line_state` says, by its own length, at most `LINE_STATE_MAX`, 1,700: without it every other section is the same), a progress section
at most 1,000. The anchor lines, the header, the line at hand (the next one, or the open sitting's), the open sitting's plan (3,000 characters at most at the opening, 3,600 with its changes, measured as shown: more is refused, saying by how much), how that plan stands (a part's name cut at 60 characters there, four of the ids it lacks named), today, the ids, the
policies and the skipped count are never cut; every other section
(the re-run note, each progress section, the open re-plan triggers, each strand, the type's sections) is cut
by the type sections' rule, in order, at its own budget or the room left (room is reserved first for every cut line):
the lines that fit, then one line saying so; `now.md` holds it whole. The chat's line at hand is quoted whole (the reminder's `what` is capped), and so are a wish on how to be coached and an open request; other free values
are capped; a done progress item's value is quoted (`value_words`), so no value adds a line to the part.

**While a pause or an end covers the day the steps wait:** no step is at work, so none has an anchor line, no progress
section shows, and a unit with no line left does not announce its end. One line gives the state, the span's key,
the step that meets a long absence (`return_entry`) with where its text is, and the `resumes_on` that ends the span
today (tomorrow, on its first day), written by step `pause`: under `return_entry` that step would stay at work after a
short pause. P21 takes the line over.

**The step at work** follows the latest coaching call, notes included: the store anchors the newest note per step in
`coaching_current/_last_note` beside the exits' documents (read in the same batched get), so a note-only call puts its
step at work.

**The summary has a second reader.** Smart hands `RunStart.summary` to the
playbook pilot, whose ranker reads it as where the course stands when it chooses the run's hints
(`project_channels/ENGINEERING.md` § 16, "Learning's hints"); a run that hook 1 gave no `programme` has none.
A type may declare that its hints stay in the talk (`TypeDescriptor.hints_stay`): `CoachingRegistry.hints_stay` names those
types to Smart (`ProjectRunHooks.hints_stay`) and to the project session service, and the kernel does nothing else with it
(`project_channels/ENGINEERING.md` § 2, "The hints that stay in the talk"). `TypeDescriptor.own_room` reaches Smart the same
way: the type's runs then get a short start prompt of their own (`decisions/course_own_room.md`).

**The cards whose moment code counts** (`cards.py`, `extension/dues.CardKind`). A type declares a kind with its card
file, the runs it is counted in, a sentence for its fact and one pure `evaluate(facts)`, which gives nothing, one
finding or several, each with its subject. After the read, hook 1 evaluates the kinds of the run's kind and hands what
was found over as code signals, `RunStart.cards`: never into the summary, and with no word on whether the card is
placed, which the host's one ranking decides (`project_channels/ENGINEERING.md` § 16, "The code signals"). A kind is
pending while its evaluation finds it and over when it does not; nothing is stored. Each is evaluated in a thread for at
most `CARD_SECONDS`; one that fails, is late or names another card is logged, stands in the run line's `cards_failed`
and is left out, and the run goes on. Many facts can stand on one evening, and each pending kind is one more line in the
ranker's request and one more rival for the place of the best counted card. So hook 1 hands over at most `MOST_KINDS` kinds, those whose
facts began last (`RankedCard.since`; a card that names no day began today), in the order the type declares them
(`cards.foremost`); of two kinds of one day the one declared first goes. The kinds held back are named in the log and
are found again in the next run, for as long as they hold. A day run's event is read back first (`day_message.day_message_of`), so
`Facts.day_message` tells a card or a section which row and which day lines the message was given; the day is planned once.

**The mode of a run** (`TypeDescriptor.mode_now`, `RunStart.mode`). A type may say, from the facts just read, that a run has another
of the host's modes than the project's stored one; the kernel passes it on and knows none by name. None: the stored one.

**What the run was started for** (`cards.events_of`). A run the kernel starts for one moment names it to the host in
`RunStart.events`: the comeback, a pause's note, the welcome back (from the row of the day's event) and the report of a call
the client spoke in (from the run's file; a call without their words names none). An ordinary day, a pause's practice, a
reminder and a chat name none. Whether the type has a text for an event, and which, is the host's table
(`project_channels/ENGINEERING.md` § 13): the kernel names no text and a type without a row gets nothing.

Held, each to its PR: the agenda (P19), the return gap (P21), the sentence that a grep of the project folder never searches `client/`
(P17). The plans pages, `uncited_conclusion` at write time and the reference forms `attribute:key`, `sitting:today` are
P14's (below).

## The engine (P13)

| Where | Holds |
|---|---|
| `src/domain/coaching/client_day.py` | `window_start(day, window, zone, cutoff)`: the instant a client day's window opens (a window before the cut is on the next local date); `message_until`: the instant from which the day's message no longer goes out, `day.latest_hour` (22) or one hour from the window start, whichever is later |
| `src/domain/coaching/sitting_day.py` | `agreed_on`, `agreed_days` and `missed_days` (for the strands), `sitting_day`: agreed today (weekdays and the one-off moves), sat today, the days missed in a row back to the floor (the start, the day the weekdays were agreed, the look-back) and the days since the latest one; a missed day is one whose message invited (`Facts.invited_days`, from the day claims) and that had no sitting, or, where no message can invite (`can_invite`: the daily message off, no window), any agreed day without one; `instead_of_line`, what stands where no line is ahead |
| `src/domain/coaching/day_hold.py` | `holds`: what keeps the day's message back, an open sitting of the day (not one code opened and nobody planned or closed, `SittingRecord.by_code_alone`) or a client who wrote less than `day.quiet_minutes` (30) ago; read by the tick and twice by the day task, the second time right before it counts the day |
| `src/domain/coaching/day_plan.py` | in a pause no practice goes to a client whose `contact` is `do_not_write`, and to the others it goes on every third day of the pause (`pause.practice_every`) but its last, the eve of the welcome, or daily when they set `daily_message` to `on` for this pause: in the turn that first told of it or later, which the day task reads from the entry's first record, so a pause made longer keeps the wish; the practice row's day lines: the sitting offer on every agreed day (reason enough for the message, `DayPlan.invites`); a day that had its sitting is `nothing`; the scheduling question (PP-13: the day after the missed count reaches `sittings.missed_question`, only with a next line), the re-ask (PP-33: a limit of one) |
| `src/domain/coaching/day_message.py`, `day_message_texts.py` | the composing box (the first declared box whose `compose` gives lines) and the day run's event: the header, then the row in one word, the box's lines and the day lines, a coach-written `what` quoted through `signal_value`; `day_message_of`, the row and the day lines read back from the event; the frame and the write tool's day-run refusal |
| `src/domain/coaching/summary.py` | `RunKind.DAY_MESSAGE` (`run_kind.py`): the header, the strands (above) and today |
| `src/domain/coaching_hooks.py` | `COACHING_DAY_RUN_ORIGIN` (`background:coaching_day`), the day run's origin |
| `src/services/coaching/day_tick_task.py` | `DayTickTask` (`coaching_day_tick`): the hourly fan-out; first, the turns kept to be read (`TalkKeeper.sweep`); the window, the hold, the forward-only claim, one `coaching_day` per programme and day (`docs/07_deployment/SCHEDULERS.md` § Coaching Day) |
| `src/services/coaching/day_task.py` | `DayTask` (`coaching_day`): the claim `claimed → started → sent` (back to `claimed`, 500, when any read or call before `notify` fails or the turn never started; to `released` when something holds the message by now), settle, the read, the mirror, the plan, the count, the run through `notify` |
| `src/services/coaching/engine_reader.py` | `EngineReader`: the fixed reader, one `read_projection` of every attribute (keyed-open keys left out), the sittings, return marks and contact days within `LOOKBACK_DAYS` (140), the day claims from the last sitting before the day on, the spans, the type facts (a failure: "not computed"), the next line; 44 documents for a small programme (`test_coaching_engine_reader.py` pins it), 283 on the three-year fixture, 563 with two contacts and a claim on every look-back day (`ENGINE_READ_BUDGET`, the same test: 600) |
| `src/services/coaching/call_reader.py` | where a programme stands when a voice call begins (P16g): `CallReader.read`, the root, one `read_projection` of the attributes a type names and the kernel's own few, the sittings of the box within `LOOKBACK_DAYS`, in a pause too, since a lesson of an earlier day may still owe its call; the coming line with its fields: the pointer's, or the one after it while the last lesson on that one owes nothing but its call; for a unit in progress with no line left, also what the programme plan in force says of it (`SpentUnit`); whether a unit runs (`running`); `part`, one part of the pack copy. A person waits for the call, so it is no `ProgrammeReader` |
| `src/services/coaching/next_line.py` | the next line of the unit plan in force, shared by the readers |
| `src/services/coaching/contact_service.py` | `ContactService.record`: one `contact_in` per client day and origin, create-only by `<day>:<origin>` |
| `src/services/coaching/status_mirror.py` | `StatusMirror`: the computed status written through the host's Passport writer (`ProjectCommandService.passport_status_writer`), at every run start after the read and after a span write |
| `src/services/coaching/reminder_gate.py` | `ReminderGate.decide` (hook 4): HOLD for a closed or unbound coaching project, and while paused or stopped for a reminder made before the span's first day; RUN otherwise, and with no registered type it reads nothing |
| `src/services/coaching/kernel_hooks.py` | hook 1 also writes the run's inbound contact before `settle` (a chat run `chat` on the run's day, a call review `call` on its record day; never a reminder's or the day run's), mirrors the status after the read, and gives the day run `RunKind.DAY_MESSAGE` |
| `src/services/coaching/write_service.py` | the day run's calls are refused whole (`DAY_RUN_REFUSED`), and a commit that wrote a `pauses` value calls `on_spans` (the mirror) |

Composition: `coaching_setup.coaching_kernel` builds the write service, the one sitting service, the contact service,
the status mirror and hook 1-2's kernel part once (`CoachingKernel`); `coaching_engine_setup.build_coaching_wiring`,
called in `build_application_graph` after the project commands (the mirror writes through their Passport writer),
returns the joined run hooks and the engine's parts (`CoachingEngine`: registry, store, reader, settle, mirror, gate, the plan run's queue, the kept texts' writer, the kernel's `write` for what code itself records,
the REMINDER kind's dispatch deadline); `build_worker_tasks` builds `DayTickTask`, `DayTask`, `PlanRunTask` and `KeptTextTask` from them (501 without
the engine, the task queue or the project store) and gives `ExecuteReminderTask` the gate.

Rules the engine keeps:
- **The claim makes a day run once**, not the tick's timing or a task name: forward-only, one transaction; a failed
  enqueue, or one the queue answers with no task (the name still held), releases it for a later tick; a day task that
  finds it not `claimed` posts nothing.
- **A known gap:** a process that dies between the claim and the queue's answer leaves the day `claimed` with no task, and
  no later tick takes it; that one day has no message, the next is unaffected.
- **With no registered type** nothing runs: the tick, the day task and the gate return before any read.
- **No window, no day run;** a window opens the client day it names, in the client's zone at `day.cutoff_hour`.
- **The row is the day plan's;** `nothing`, or a row no box composes, posts nothing and ends the day `sent`. The one
  exception is a practice row that carries the sitting offer: the offer goes alone, with no theme when the line has no
  `what`, and with what stands instead when no line is ahead.
- **The message never goes into a talk** (`day_hold.py`): a held day is left unspent, and the next tick of the same client
  day looks again. The task's name carries the attempt, so the queue's memory of a used name does not swallow it. From the latest hour on
  nothing goes out (`client_day.message_until`), and the day passes.
- **The contact limit** is the lowest `availability:limit` among the client's open coaching programmes (not closed,
  not stopped); with none set, the number of open programmes (every one gets its day). A refused count posts nothing.
- **The day run writes nothing:** the coaching tool refuses its every call; what the client answers is recorded in the
  turn their answer starts, which writes that day's `contact_in`.
- **Silence** counts days with no `contact_in` from the latest of the last active day and the last span's end; with
  neither there is no ladder (the PoC's rule; an open question below).
- **The status line** of a coaching project is the mirror's (`status_owner: coaching`, `project_channels/ENGINEERING.md`):
  the fold carries it through and refuses a different one; the writer (about three reads a run: the project, `state.md`,
  the snapshot's transaction) writes nothing when the Passport already says it,
  and leaves a Passport with no status line yet for the run after its first fold.

## Plans and I7 (P14)

| Where | Holds |
|---|---|
| `src/domain/coaching/plan_check.py` | the check cycle, one table in its docstring (when a check opens, its version and scope, what it holds back, an abandoned version, what closes it, a second frame, a unit-plan milestone, a derived version, a re-set, the programme reader's own rule) and the invariants; `CheckLog` (the history of `plan_check`, the saved plans, the history of each kind's value in force): which checks are open, which hold back a version saved at a given instant (`holding`: in its scope and not `released`, a newer passed check releasing only versions saved after its own pending record), the nearest checked version a plan descends from through its kind (`ancestor_check`), the frame's programme check (`frame_check`), what passed a check (`passed_by`); the milestones at a save (`milestones_at_save`, `Triggers`); the gate (`gate_of`), I7 (`in_force_problem`), `second_unit_problem`, the mark's end (`mark_end`), plan_check's exit (`answered_exit`) |
| `src/domain/coaching/references.py` | the reference forms by name (`attribute`, `attribute:key`, `sitting:today[:box]`, the plan lines `u<n>`, `u<n>:l<m>`), their stored form `name=id` (a plan line `name@v<version>[.a<attempt>]=id`, `unit_line`), `cited_ids`, `cited_findings`, `latest_sitting` |
| `src/domain/coaching/write_ops.py` | `PreRead` (what the service read before the commit); a plan's pending check, `set programme_plan`, `set finding` (any open check's finding), I7, `under_check` and its end; `uncited_conclusion` on `set unit_result`; `Applied.stale` (the check or a plan in force changed since the read) |
| `src/services/coaching/write_reads.py` | `WriteReads.read`: each item's pre-commit reads, only those it needs (for the cycle: the plan check in force, the history of `plan_check`, every saved plan, the history of both kinds' value in force and the open checks' findings; the setting's last change, the type milestones' predicates on the projection, references by name, the log of `unit`, the lineage's attempts, the gate windows; for a programme plan what the type counts it over, `PackSpec.plan_count`, and for a value that calls a thing known what speaks against it, `known_marks.py`: two reads that may fail alone) |
| `src/services/coaching/write_service.py` | an item answered `stale` read and committed again, at most `STALE_ATTEMPTS` (3), each with a new instant |
| `src/services/coaching/programme_reader.py` | the reader's own rule, no log read (§5.2.5): the check in force is passed when its checked plan is in force since it; otherwise its findings (from the check's day) and answers give the exit, under `anchors.every_entry_path(finding)`; `SummaryInput.check` |
| `src/domain/coaching/summary.py`, `pages.py` | plan_check's exit row in its progress section; `plans/<kind>-<for>-v<n>.md` (`plan_page`), `unit_attempts`, `gate_window_ids` |

Rules the plans keep (the table in `plan_check.py` is the source; `tests/unit/coaching/test_coaching_plan_sequences.py`
walks 441 sequences from three starting states, one plan saved and two past a passed check, over two frames and both
kinds, and checks three invariants after every step, the third naming no gate: a revision of a settled plan in force
comes into force):
- **A check belongs to a version W.** The first version saved after a milestone's trigger gets `plan_check` pending
  (code's record, `by` the call's step, fields `status`, `plan`, `version`, `milestone`, and `held`: the other
  milestones that held at the save, when any) in its transaction; a later record of W's plan (`findings_in`,
  `answered`, `failed`, `retry`) is that check's status. The kernel's milestones in order: `first_plan` (version 1 of its kind
  and `for`); `after_reintake` (intake's exit on `bound_for`), `setting_change` (the setting's last change of value: a
  rewrite with the same value is none) and `plateau_option` (the plateau's `last_replan`), each counted when written
  after a programme plan was saved and later than the latest pending that held it (one check per trigger, before the
  first plan binds too); then a type's milestone of the kind whose `when` holds, or raised (logged; I7 fails closed),
  unless a check holding the version back holds it (once that check passed or was released, it fires again). `milestones_off` drops a
  kernel one.
- **Scope and close.** A `first_plan` check's scope is its kind and `for`; any other's its kind. A check closes only
  when W, or a version derived from W, comes into force after it (the history of the value in force); another plan in
  force, a re-set of an older plan included, closes nothing.
- **An abandoned version.** An open check is released for a version V once a newer check whose scope covers V was
  passed (a `first_plan` check only by a check on a plan of its own frame): it no longer holds V back and blocks none
  of V's type milestones. Its findings stay answerable, and a version derived from its plan stays gated by it.
- **The gate**, in order: the version's own check; the newest check holding it (open, in its scope, not released);
  the check of the version it derives from, when of its kind and not passed. It passes when the check names the version or the one it derives
  from, straight or through versions with no check of their own (`CheckLog.by_check`: a version kept out of force for one
  missing cite is mended in a version made from it), its status is `findings_in` or `answered`, every finding is answered (any open check's findings are answerable)
  and every accepted one is cited (by id or `finding:<id>`). A held plan saved `in_force` is kept out of force; a held
  `set programme_plan` is answered kept, not applied (done, not failed), with the reason. Outside any check a version
  comes into force on the coach's write. A plan or `set programme_plan` whose check or plan in force changed between
  the pre-read and the commit answers `stale`; the service reads and commits again, and answers "send it again" only
  once three attempts are spent. The plan's re-run key holds its cites.
- **`under_check` is per frame.** The frame in force is the `frame` value, else the frame of the programme plan in
  force. While it has none of its own in force (with no frame known: while none is), a unit plan outside any check
  comes into force marked `under_check: <version>` of the newest programme check holding the frame's versions and
  cites that plan, no unit-plan milestone fires, and a unit plan for another unit stays out of force. A programme plan of the checked
  plan's frame coming into force ends the mark: the checked version or one derived from it lets the unit continue; any
  other also writes a `replan_trigger`. Both are code's records `by` the engine, so neither is a value of the call's
  step (I2). Another frame's plan leaves the mark.
- **plan_check's exit** is computed, never stored: in the reader, the checked plan's value once it is in force since
  the check (no findings read); else every finding of the check answered (the latest answer). One answer's anchor is never the
  exit; `steps_at_work` never counts the computed path as a call.
- **References by name** resolve to the record in force before the commit; a name that resolves to nothing is kept
  as written and counted on the run line (`unresolved`). Today's sitting is the named box's, else the box whose
  evidence kinds hold an `observe`'s kind, else any box's. `u<n>` is read against the programme plan in force for the
  frame in force, else that frame's newest saved one (PP-34); `u<n>:l<m>` against the unit plan in force when it is the
  unit's, else the unit's newest saved one; both are stamped with the plan's version and, for the unit in force, its
  attempt.
- **`uncited_conclusion`:** a `set unit_result` citing none of a gate window's ids of the unit attempt in force is kept
  and flagged; the answer names the windows.

Held: plan_check's due on the agenda (P19, from the computed exit).

## The plan checker and the unit's end (P15)

| Where | Holds |
|---|---|
| `src/domain/coaching/check_run.py` | the rules of one check's run: `due` (the status record a task may act on), `superseded`, `overdue`, `retry_target`, the writes of a result and of a failure, their dates (`Stamps`), the end of an `unchecked` mark |
| `src/domain/coaching/checker_input.py`, `checker_answer.py` | what the checker reads, from named artefacts only (the content a plan must cover comes from the programme's own pack copy: `PackSpec.part_reads` names the parts, the task reads them, `part_for` words them; beside a frame's first programme plan stands the unit plan that runs under its check, with the text it was made by); its answer's shape (`RESPONSE_SCHEMA`) and strict reader |
| `src/domain/coaching/unit_end.py` | which attempt and lineage a unit plan in force opens, what a `unit_result` holds, and the misses and the unscored attempts counted over a lineage's attempts |
| `src/services/coaching/plan_check_queue.py`, `plan_check_task.py` | the write service's `on_check` (one `coaching_plan_check` task per `pending` or `retry` record, after its commit; that of a frame's first plan starts `FIRST_UNIT_WAIT_S` later, so that the unit planned after it in the same turn is there to be read); the `/worker` runner |
| `src/services/coaching/check_log_read.py` | the read of the check's log, shared by a coach's write and the task |
| `src/infrastructure/coaching_one_call.py` | the shape of an independent call, shared with the talk reader and Learning's call reader: the execution setting the caller sends and no other model, a JSON schema, two re-asks, and one source of the instruction, a Firestore prompt (assembled whole or no call) or a given text |
| `src/agents/coaching_plan_checker_agent.py`, `src/composition/coaching_checker_setup.py` | the check's one model call: no tools, no history; built per check |

- **The talk reader** (`src/agents/coaching_talk_reader_agent.py`, built per call by `make_run_talk_reader` in the same
  composition module) is the second call of this shape. It takes the language, the lines of the programme's bricks and
  the numbered talk, and returns `{"bricks": [...]}`; an answer with one malformed entry is refused whole, asked again,
  then raises `TalkReaderUnavailable`. Its cost is the project's kind `talk_read`. It is no kernel module (its words are
  a type's). Its prompt is profile `coaching_talk_reader` with two `…_COACHING_TALK_READER` tokens, uploaded before a
  deploy that calls it. `build_talk_reader` makes it
  the reading task's `TalkCalls.ask`.
- **The call reader** is the third (`src/agents/coaching_call_reader_agent.py`, built by `build_call_reader` in the same
  composition module): it marks a sent call of Learning before its review, takes its instruction and schema from the
  type and costs the project's kind `talk_read` ([coaching_learning](../coaching_learning/ENGINEERING.md), "How a call
  of a course goes"). The same agent reads the bricks of a call of the intake (`build_call_bricks_reader`), with an
  instruction of its own and the talk reader's schema. What the client and the coach had written that day before a
  call comes from `src/services/coaching/day_talk.py`, over the session and the fold archives; a day not seen from its
  beginning raises `DayNotSeen`.
- **With no registered type** nothing writes a `pending` record, so nothing is enqueued; a task that arrives
  answers `no_coaching_type` before any read or call.
- **The model** (owner's decision of 2026-12-29,
  [`course_call_review_on_openai.md`](../../04_solution_strategy/decisions/course_call_review_on_openai.md)): a task's
  first delivery (no retry counted) goes on `domain.project.BACKGROUND_EXECUTION` (OpenAI, `PERFORMANCE`, effort `high`),
  a redelivery on the project's stored execution setting. `project_execution_override` resolves either, the function the
  project turn, the fold and the keep-alive use. No other model serves a delivery: no other provider is asked, and the
  request forbids the Claude adapter's own step to a sibling model (`LLMRequest.no_model_fallback`). An unavailable
  model is a failed delivery.
- **Time and length.** The output ceiling is Smart's 64,000 tokens, thinking included. A call is cut at 1,200 s and
  the whole run, its re-asks included, at 1,320 s, inside the queue's and the service's 1,800 s. A model that writes
  slower than about 53 tokens a second meets the 1,200 s before the ceiling.
- **The cost** goes to the account and to the project's own spend record as the kind `plan_check`.
- **The prompt log is flushed** before the task answers, on a failure too: the CPU is throttled after the response.
- **Due** is asked before the call and again inside the commit: the record is the latest status of an open check, waits
  for the checker, and no newer check covering the version was opened. A redelivery, an old task beside a retry and a
  late result therefore write nothing. A log that changed under the commit is read again, never the model asked again.
- **The result** is one transaction: the findings, then `findings_in`, `by` the engine, with the plan, version and
  milestone, each a microsecond after the last and never before the check's latest record or on an earlier client day.
- **Failure.** 503 for an input that cannot be read, no prompt, the provider or an unreadable answer (asked again in
  the same request first); the third delivery writes `failed` with `failures`, counted over every round. 500 when the
  store fails: not the checker's failure, not counted. The summary then carries the failed line, from the projection
  alone. `set attribute=plan_check fields={status: retry}` queues the newest failed check again, or one still without a result
  since an earlier client day (its task was lost); one under way today is refused.
- **`unchecked`** is code's mark on a unit plan put in force while its own check, or that of the version it derives
  from, is `failed`. It is no pass: the check is still owed, and the mark ends with a result without findings or with
  the last finding's answer.
- **A unit's attempt** is counted per unit id over the log of `unit` (`opened_attempt`): the running one while it has no
  result, else one more than the unit ever had, whatever units ran between. A unit id and an attempt therefore name one
  stretch of work for good, in its results, its evidence pages and its plan-line stamps.
- **A unit's lineage** is what its entry in the programme plan's outline names (`lineage`), else its own id. An outline
  belongs to one frame, so a lineage is a name within a frame: the `unit` value cites the programme plan it was read
  from, and `u1` of two frames are two units. A re-plan that carries a unit on under another number names its lineage,
  and its misses go on counting. The log of `unit` is read on a unit plan with `in_force` and on a `unit_result`, never
  by the summary.
- **The unit's end.** `unit_result` is of the unit attempt in force; `not_met` and `unscored` name their part or are
  refused. The answer states what follows, from the lineage's results in the order its attempts ran: one miss, a new unit plan carrying the part; two in a row,
  `review`; three, a re-plan trigger the coach adds; unscored, once more, on the lineage's first unscored
  attempt alone, then decided on the evidence there is; a part missing because a call was never sent stays unscored and
  goes into the next unit, each time. Nothing of the count is stored.

## The plan run (RFC §5.4.8)

| Where | Holds |
|---|---|
| `src/domain/coaching/plan_due.py` | `plan_due(facts, descriptor)`: findings, map, unit or the review a trigger asks for, and the record the need rests on; `PlanDue.lines_move`, whether the running unit's lines wait for it; `DUE_ATTRIBUTES`, what a caller with no facts reads for it |
| `src/domain/coaching/plan_run.py` | the mark's states, their lifetimes and the moves `queued`, `taken`, `left` |
| `src/domain/coaching/still_to_tell.py` | what was decided with the client away and no sitting has told them yet: the way's length, where a new unit leads, what a review changed |
| `src/domain/coaching/plan_run_texts.py` | the run's frame and event, the refusal of a sitting and of a unit plan under one |
| `src/services/coaching/plan_run_queue.py` | `PlanRunQueue`: `start` (a run's end, the check's findings, the end of a reading), `held` (whether the programme plan waits for one), `look_again`, `before_day` |
| `src/services/coaching/plan_run_task.py` | `PlanRunTask` (`coaching_plan_run`): whether it runs, the run through `notify(post=False)`, what came of it |
| `src/services/coaching/at_run_end.py` | what hook 1 hands on when a run ends: the sitting's state and the plan run; and the queue's `held`, asked at a chat's start |
| `src/services/coaching/on_message.py` | what hook 1 hands on when a message of the client's starts a run: the contact and the message count |

- **The records decide, not the task:** a task finds what is due when it starts and again when its run ended. The chat may
  have made the plan, a pause may have begun, an earlier try may have written half.
- **Each delivery is a turn of its own** (`turn_id` with the try's number): under one id the write ledger would take a second
  try's plan for the first's.
- **The mark is only a hold.** Lost, unread or lapsed, it leads to the chat's planning as before; it never blocks a write.
- **Its sitting rule is a transaction's:** the open sittings are read in the commit of a unit plan in force
  (`CoachingRun.planning`), so one that opens while the plan is written still stands on its own lines.
- **A card for this run** names `RunKind.PLANNING`; none is declared.
- **A changed goal needs no mark of its own:** `bound_for` review with a trigger open says it. So every such review is this
  run's (the early check's, a return's, a unit's end with a trigger open), and only the regular one stays in the chat.
- **Told or not is read, not stored:** a value in force against the sittings opened after it. The run's own note stays a
  silent run's note, with that note's life.
- **`bound_for` has two writers while a run plans:** `write_ops._bound_meanwhile` lets the client's talk win, and the step
  `unit_plan` binds nothing under an open sitting, in the transaction that would refuse its plan too. Without the second the
  binding would move on alone and the lines never be due again.
- **An open trigger is not a sign by itself** (a request, a skill that stands still and a goal that is gone are one attribute):
  the summary's `REASON_GONE` says what holds if it is the last, and the coach reads which it is.
- **Findings wait for the end of a sitting** as a triggered review does (`PlanDue.after_sitting`): in its chat `plan_check` is
  no step at work, and the run that closes it asks for the plan run. The write is held too, by hook 1 (`_plan_waits`,
  `plan_work`) for the whole of a chat that began with a run under way or with that sitting open: a coach whose own note says
  "then answer the findings" would else do it in the reply that ends the sitting, and the client waits minutes for a goodbye.
  What binds and plans within one chat that began with nothing due is not held. Findings that land while that closing reply is
  made find the sitting open and their own ask refused, so a run that began in a sitting with a check awaited asks at its end
  too; when nothing came by then, the task reads the records and ends without a model call. Only a chat drops the step: the plan run keeps it
  beside a sitting that code alone opened, which does not hold that run back.
- **The programme plan waits for a reading** (`talk_read.unread`, "A talk read once more"): it rests on what the last sitting showed, so
  while a sitting the type reads and has the plan wait for (`plan_awaits`) is unread it is not made. Unread is one of today or yesterday that was opened in the session that
  goes on, whose opening turn is numbered from that session's first own turn on (a message answered during a fold names the old session
  and is stored in the new one), or whose opening turn stands in `waiting`. The task then ends with the mark `done` over the need, which is how `before_day` knows
  it has asked and lets the day's message go; a chat plans nothing, its summary says what the plan waits for (`PLAN_HELD`, or
  `PLAN_AHEAD` while a run is under way), its calls that would plan are refused in the same words (`PLAN_AFTER_READING`), and its end
  asks for no run. A sitting that is open goes on. The end of the reading, good or given up, asks (`TalkKeeper.over`); a reading of sittings no plan waits for asks for none. No other need waits.

  | What dies | What brings the plan |
  |---|---|
  | the hook, or the queue refuses the reading | the turns are gone and nothing is unread: the next chat's end, or the day task |
  | the reading, every try | giving it up asks |
  | the reading's task is lost | the day task, once the sitting is two days old; the tick gives the reading up at 47 hours and asks too |
  | the fold never comes | the day task, once the sitting is two days old |
  | the process, between a step of the reading's end and its ask | the task delivered again; after a reading given up, the next hourly tick |
  | the reading's end asks and the queue refuses | the next chat's end, or the day task |

  Off (`COACHING_TALK_READ=off`), nothing is unread. When the store cannot tell, a chat plans and the task is delivered again. Of a
  sitting a fold cut in two the opening turn decides, so the plan may miss its last messages; what they showed is on record for the unit's.
  Tests: `tests/unit/coaching/test_coaching_map_waits.py`, `test_coaching_map_waits_races.py`, `test_coaching_plan_waits_for_some.py`.
- **Known gap:** a check's task that dies between its findings and the ask leaves them to the next chat or the day task.

## The text a closed sitting keeps (RFC §5.4.9)

| Where | Holds |
|---|---|
| `src/domain/coaching/kept_text.py` | `KeptText` (the record field it fills, the text, its state, `by_day`), what may follow what, the quiet time, the hours of a `by_day` text, the frame its turn is stored under |
| `src/services/coaching/kept_texts.py` | `KeptTexts`: `keep`, the one way in for whoever writes such a text (`CoachingEngine.kept_texts`), and the moves of its state |
| `src/services/coaching/kept_text_task.py` | `KeptTextTask` (`coaching_kept_text`): whether and when it goes out, the post, what came of it |

- **The kernel knows a text and a field name,** never what the text is about. A type writes it; Learning's is the task
  for a lesson's call, written at a quiet fold when nobody ended the lesson.
- **The look is queued before the text is stored.** A text without a look would wait for ever; a look without a text ends.
- **A lost look comes again.** The hourly day tick queues one for an overdue text code still sees to (`KeptTexts.look_again`,
  `KeptText.looked_after`), in the hours of the day. A look due within `AGAIN` is put off by it, so none is queued under the running one's name.
- **A filled field wins over a text left beside it** (`SittingRecord.to_be_given`), as an older revision may leave them.
- **Taken before posted.** `waiting` becomes `posting` in a transaction, so of two deliveries one posts. What breaks off after that
  stays `posting` and is never posted again: at most once, and the coach is told that nobody knows. Only a post that failed
  before anything was sent goes back to `waiting`.
- **It fills its field only when it is given.** So everything that reads the record reads what the client has.
- **A coach who gives it himself writes the field,** and `sittings.amended` clears the text in that same transaction.
- **It does not depend on the talk.** The task reads records and the project alone; `post_to_workroom` stores the turn in
  whatever generation the session is in, so a fold, `$new` or a restart in between changes nothing.
- **`left` is final:** a break, a later sitting, no channel. The coach sees the text and decides.

## The toy type and the kernel suite

`tests/fixtures/coaching_types/toy/` is a type registered only in tests (§7.4); its vocabulary is data
(`coaching/vocabulary.yaml`), parsed as a shipped type's will be. The kernel suite `tests/unit/coaching/` runs on it
alone and reaches it only through its descriptor, so a Learning change never fails a kernel test.
`test_coaching_descriptors_validate.py` holds the toy clean and one negative fixture per refusal;
`test_coaching_toy_type.py` runs a toy day through the kernel's rules.

## Open questions

- **No contact, no ladder.** A client with no inbound contact yet and no ended span has no silence to count, so the
  ladder never shrinks their message (the PoC's rule; §5.4.5 is silent). P13 keeps it.
- **A span's end** (`ended_on`, "code: the first active day after a write ends it", §5.2.3): the write tool still
  refuses `ended_on` from the coach and nothing writes it yet; how an open pause ends is the owner's to settle (P21's
  return service is its other half).
- **The ladder's timing** (settled 2026-12-23): smaller after three full silent days, so on the fourth day after the
  last active one; from the welcome, whose day is itself silent, on day 3 (`ladder_step`, `day.ladder` (3, 7)). What is asked on such a day is the type's, one thing and another each
  day.

## Names

A stored field has the type the code reading it needs, since no code reads `text` (§5.2.1): where the RFC names a
reader, the type follows from it (a step id, a vocabulary value, a plan's id and version, weekdays, a time, a count).
Where the RFC is silent, the names follow the kernel concept the RFC follows (its step contracts and state model): the
milestones, the other typed fields, the exit writes. A reason is never a field: every coach write carries `why` in its
envelope. A value set the registry holds (`values_from`: steps, frame and setting values, unit and break kinds, and what the
type hands in as `TypeDescriptor.value_sets`) is checked by the write tool (`write_rules.coerce_fields`), not by
`field_problems`; a refusal over a long set names the closest ids. Startup refuses a field whose set nobody hands in.

## Stored names

`tests/unit/coaching/stored_names.golden` lists every stored name by namespace, generated from `names.py`, the records
and the descriptors of the types the repository ships, registered or not (`tests/support/shipped_coaching_types.py`
finds them, so the kernel's suite names no type). Its test fails on a removed or changed line
and on a name without its line (`UPDATE_PINS=1` adds lines, never removes). `stored_names.frozen` is the same list
as it stood at the switch (P18), when the first record could be stored; it is never edited, and each of its lines must
still be in the golden file, so a rename fails even when code and golden file change together: it is a migration.
