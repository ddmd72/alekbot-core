# A project channel's bot leads the project by playbook entries chosen once per turn (pilot)

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-05
**Status:** Live as a pilot behind `PROJECT_PLAYBOOK_PILOT` (off unless `1`/`true`/`yes`/`on`)
**Scope:** `src/skills/playbook/`, `src/domain/playbook.py`, `src/infrastructure/playbook_pilot.py`,
`src/agents/playbook_selector_agent.py`, `src/composition/playbook_pilot_setup.py`,
`src/infrastructure/project_flags.py`, the `smart_project_pilot` profile of `SmartResponseAgent`; the ranked mode:
`src/skills/playbook_moments/`, `src/services/chain_ranking_service.py`, `src/adapters/gemini_decision_ranker_adapter.py`.

## Problem

A project channel's assistant was led by one long prompt token (`PROTOCOL_PROJECT_LEAD`) and the project type's
template skill. Both state how to lead a project in general; neither puts the right guidance in front of the model at
the moment it matters: a new piece of work, a choice handed over, a step reported, a status asked, a worker's result,
the first turn after a fold. One text that covers every moment is either long and ignored in part or short and thin.

## Decision

1. **A playbook: a read-only tree of guidance entries, one entry per moment.** `src/skills/playbook/` holds an
   `index.md` per folder and entries in `common/` (moments of any project), `common/events/` (entries code places on
   an event, never chosen from the owner's words), `area/` (entries of one project type) and `goal/` (prose only, no
   entries yet). The workspace tool reads it through a read-only `playbook/` root. Entries are guidance text, not
   skills: they are never offered in the skill list and never run as one.
2. **One selector call per owner turn.** The agent `playbook_selector` reads the group blocks of `common/` and of the
   project type's folder and names the entries that fit the turn. A turn can be mixed, so several entries are as
   ordinary as one or none. Its input is the generation's earlier turns as history (the owner's messages and the
   bot's answers, background answers labelled, never tool activity), then the owner's message and the bot's last reply.
3. **Placement, not instruction.** A chosen entry's text rides only the run it was placed for (a turn-local
   part at run start, a note after the tool results in a run; once per run, again in a later run when the moment
   recurs), never as a stored tool turn: the leading model's attention is the reason (owner, 2026-12-07), since past
   guidance should not weigh on later turns. A turn-local note names the entry and tells Smart to read it and apply it in addition to its standing
   rules, as a hint and not an algorithm, and to close the loop. The note is never stored.
4. **Code events place entries without the selector:** an outside worker's result, a delegated specialist's result
   (the tool result carries a `guidance` field naming entries; code writes the field, never the data) and the first
   turn after a fold.
5. **Standing rules replace the lead protocol.** Under the pilot Smart runs the profile `smart_project_pilot`, where
   `PROTOCOL_PROJECT_STANDING_RULES` replaces `PROTOCOL_PROJECT_LEAD`, and the project block carries no template skill:
   the playbook replaces it. The exception is a type in `OWN_CARDS_ONLY` (Learning): it is not a PM type, its own cards do
   not replace its main instruction, so its project block keeps the type's skill text alone (never the common text); since
   2026-12-25 its runs have a profile of their own, `smart_course`, without these rules (`course_own_room.md`). The rules say what holds on every turn (why, precedence, the owner's reply, dates,
   briefing, results, goal, whose decision it is, close the loop, history, the playbook, the guidance field). Close the
   loop: each turn takes what the owner brought as far as it can go now; what stays open is the bot's to carry, and a
   reminder is the tool that brings it back on its date.
6. **A global knob.** `PROJECT_PLAYBOOK_PILOT` is read once in composition. On, every project channel of the service
   runs under the pilot; there is no per-project switch. Every deploy sets it on the main service from the
   `_PROJECT_PLAYBOOK_PILOT` substitution (default on; deploy-only key `PROJECT_PLAYBOOK_PILOT_DEV=0` turns it off), because
   the main step's `--set-env-vars` replaces every variable and a hand-set override would be lost at the next deploy.
7. **Prompt documents ship by token upload.** The six prompt documents of the pilot (the standing rules, the selector's
   protocol, output format and blueprint, and the two profiles) go through `firestore_utils/snapshot_upload.py`, not by
   deploy (`CLAUDE.md` § Traps, two delivery paths).

8. **A ranked mode behind its own knob.** `PROJECT_PLAYBOOK_RANKING` (unset means off, under the pilot; the deploy sets it
   on, `0` rolls back to the selector) replaces the selector call with a ranking of the candidate chains of a moment tree,
   cut by the project's type. One rule decides where it runs: **only where the bot decides**; a mechanical run never
   calls it. At the start of every deciding run (the owner's turn with the inbox items it takes, a project reminder, a
   draft press or `$project` command, the daily email review into a workroom) the run's new pieces are derived from what
   the run already carries, so producers know nothing of ranking, and each piece is ranked by its own call with the run's
   other pieces as context; inside the run every tool result with new text that is a decision input (what a specialist
   declares its result to be, or a workspace file) is ranked too and its chains reach the model through the result. A
   cutoff keeps the applicable chains, capped at five distinct moment files (a moment on several contours is one file; all
   its chains stay). The engine grades from the new text, the project's title and
   purpose and the recent turns, and its price is input tokens only, so a run's cost is the size of its inputs. Any
   failure of the primary engine falls to a second one (below); only when both fail is nothing placed and the run goes on.
   **The fallback engine** is `LlmRanker` in `services/`, on `LLMPort` over the container's one Claude adapter at the ECO
   tier (Haiku, thinking low, strict JSON schema, one number per chain, a deadline of 12 s). It lives in services, not as
   an adapter: an adapter would duplicate the Claude adapter's capability gates, and adapters may not import each other.
   Haiku over GPT Luna: the strict schema is enforced on the Claude path (the OpenAI adapter sends a schema non-strict).
   Its numbers are judged on their own cutoff (point 2.0 or more, the same cap), since a different engine scores on a
   different scale. It serves only tables graded item by item. Off, the selector and the old tree run unchanged; each valid ranking call
   is recorded in `prompt_content`, the data to calibrate the cutoff. Engineering map: `ENGINEERING.md` § 13, ranked mode.

9. **Selection after blind tests (owner).** (a) The cap counts distinct moment files, five, not chains: a moment that
   applies to two parts of the project is one file to read, so it must not use up two places. (b) The ranker's request
   carries the project's state as of the last fold, with the fold's date, and its role says the conversation after the fold
   is newer: without the state it judged the new text blind to what the project already holds. Generation 0 has none. (c) A
   header above ranked picks tells the leading model that the picks come from a model that does not see all it sees and
   may miss, so it uses only entries whose When line fits; fixed event pointers get no header. (d) The ranked pointer line
   says to apply an entry where its When line fits; the selector mode keeps its old line. (e) A specialist result's
   guidance says the entries bear on reading the result, not that they all apply.

10. **A rank cut replaces the cap of five for the primary engine (owner, 2026-12-08).** The distinct moment files of a
    ranking are ordered by their best chain's mass (P(grade >= 2)). The 1st is kept only at 0.70 or more, else nothing
    is; the 2nd only when the 1st was kept and it is at most 0.10 below it; the 3rd only when the 2nd was kept and it is
    at most 0.05 below it; never more than 3. Why: the first is reliably right; a second earns its place only when two
    cards really compete, a third only when it really props up the second. It applies where the cap did: the merged
    ranking at run start, each in-run call on its own; a kept file keeps all its passing contours (mass 0.5 or more).
    The fallback engine keeps item 8's cutoff: it answers a point, every chain it keeps has mass 1.0, so gaps cannot
    tell its files apart.

## Alternatives rejected

- **Entries as skills.** Skills are offered to the model, chosen by it and carry a loading step of their own. A
  playbook entry is guidance the engine places at a known moment; a read-only tree read through the workspace tool
  keeps one reading path and no skill listing to grow.
- **One selector call per group (common, type, goal) in parallel.** Three small calls cost more and each sees only its
  own group, so a mixed turn is judged piecemeal. One call over all groups instead; parallel routers are deferred
  until a group is large enough to need one.
- **The model chooses entries itself, by reading the indexes.** Costs a tool round on every turn and relies on the
  large model remembering to do it; a cheap separate call makes the choice every turn.
- **Putting every entry in the standing prompt.** Grows the cached prefix with text most turns do not need, and a
  longer text is followed less closely.
- **Storing the placed text or the guidance field in history, or as a stored view turn.** A pointer and its body live only in their run. Stored, it would
  re-enter every later turn, be read by the fold as the owner's or the bot's words, and grow without bound. Stored tool
  activity keeps only its `Tool call:` and `Tool result:` lines.
- **The selector reading tool results.** Results are too large for a small model and carry what the selector does not
  need to choose a moment; it reads the owner's messages and the bot's answers only.

## Selector model

The selector's model was chosen by a lab of labelled turns from an invented scenario: Claude Haiku, Gemini flash-lite
and gpt-6-luna were compared. gpt-6-luna was the cleanest on chat turns, with no failed calls, and runs at the ECO tier
with no reasoning; Haiku is kept as the fallback (strategy in `AgentContextBuilder`). The lab and the validation
harness used during the pilot are not part of the repository.

## Consequences

- **Prompt cache.** Placements sit at the tail of the turn and the anchor is turn-local, so the cached prefix of the
  earlier turns is untouched. As before the pilot, the next turn re-writes the previous turn's tool activity, because
  its stored form differs from the live one.
- **Cost.** One small selector call per owner turn; nothing else is added to a turn that selects no entry.
- **State.** None for placement: the process-memory ledger of placed entries is gone, because a body no longer
  outlives its run. A generation that was already live keeps the bodies it stored before this change until its next
  fold.
- **Model-facing text** writes the owner without gendered pronouns (a writing convention, not checked by code).
- **Off by default.** With the knob off every pilot object is absent and every path runs as before it; the playbook tree
  is not loaded.
- **Pilot, not a finished design.** The `goal/` folder has no entries; the group-per-call split and parallel routers
  are open if the tree grows.

Engineering map: `docs/05_building_blocks/project_channels/ENGINEERING.md` § 13; Smart's side:
`docs/05_building_blocks/smart_orchestrator/ENGINEERING.md` § Flows, 6.
