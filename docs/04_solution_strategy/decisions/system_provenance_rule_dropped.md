# Decision: the system-provenance rule token is dropped; the keyed blocks stay

**Status:** Adopted
**Date:** 2026-12-03
**Context:** `docs/10_rfcs/SYSTEM_TURN_FINGERPRINT_RFC.md` (§4.1, §4.2, §7 "S4 outcome")

Human docs: docs/05_building_blocks/system_voice/README.md

## Decision

The rule token `POLICY_SYSTEM_PROVENANCE` is removed. It told the model that only text inside a `<system_note>` block
whose key matches the prompt's `session_key` speaks for the system. The owner decided on 2026-12-03 that it is not
wanted, because Smart is stable without it.

- The token file is deleted from `prompts_snapshot/tokens/system/`, and the token is removed from the five snapshot
  profiles that listed it: `smart`, `smart_project`, `quick`, `lelik`, `lelik_xai`.
- The token was never uploaded to Firestore. The live `smart`, `quick`, `lelik` and `lelik_xai` profiles never listed
  it; their snapshots did, as a known drift. The live `smart_project` profile was uploaded with it, so every project
  turn logged the token as not found and skipped it. Uploading `smart_project` again from the snapshot ends that.
- All code stays. Current-turn notes are still wrapped in keyed `<system_note>` blocks (`wrap_system`), the
  `session_key` block still ends the dynamic part of the prompt, look-alikes are still defused in history and tool
  results, and the key is still scrubbed from the model's output. With no rule, a keyed block is a tag the model is not
  told about.
- The `provenance` class stays first in the `class_order` of `universal_agent_v1` and `lelik_agent_v1`, with no token.
  An empty class renders nothing: the assembly skips a class with no active token, so the prompt has no head, and
  `_split_provenance_head` finds none.
- The repository trap "code-written text never claims the system's voice" still holds. Tool results say `Tool note:` or
  `Tool error:`, and current-turn code text in the user channel is wrapped with the turn's key. Only the model-facing
  rule is dropped.

## Alternatives

- **Upload the token as the RFC planned (S5).** Rejected at the S4 gate (2026-11-07). The rule changed nothing
  measurable on three models: no injected instruction was executed in any arm, with or without it, and a keyed note
  never raised authority. The rule costs prompt length on every turn for no behaviour it buys.
- **Keep the token in the snapshot only.** That was the state until now. It left a snapshot that differed from the
  live profiles on purpose, so a dry-run upload always showed a token difference, and it put the token into
  `smart_project` when that profile was first uploaded. A snapshot is meant to be what is live or about to be.
- **Remove the keyed blocks and the `session_key` block too.** Rejected. They cost nothing, carry no authority, and
  let a later rule be added with a token upload and no code change. Removing them would also touch the scrub and the
  look-alike handling, which defend the output and the history whether or not a rule exists.
- **Remove the `provenance` blueprint class.** Not needed: an empty class renders nothing, and the class keeps the place
  a later rule would take at the head of the prompt.

## Why

The owner's reading of production is that Smart behaves stably without the rule, and the S4 probes found no
difference the rule made. A rule that changes nothing is prompt text every turn pays for and every reader must
understand. The mechanism that does work, the key with the scrub and the look-alike handling, is code and stays.

## What the owner does

Upload the `smart_project` profile again from `prompts_snapshot/profiles/smart_project.yaml`. The other four live
profiles already lack the token.
