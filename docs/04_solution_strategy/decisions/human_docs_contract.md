# Human docs: `docs/` is written for human readers, with a thin engineering layer

**Status:** Accepted (owner direction, 2026-11-29). Amends [living_docs_contract.md](living_docs_contract.md): its
rules now apply only to the engineering layer. Folder guide: `docs/README.md`.
Human docs: docs/README.md, docs/04_solution_strategy/README.md

## Decision

`docs/` is for human readers: the owner and a new engineer. It tells the ideology of the system and how the parts relate
and why, not what the code does. Two layers:
- **Human pages** (`<!-- human-doc` header, `about:` paths): plain language; no code spans, paths, model ids, prices,
  constants or history outside a final `## Where to start reading` list.
- **Engineering references** (`<!-- living-doc` header, `covers:`): block `ENGINEERING.md` siblings only where the
  technical map is used, `07_deployment` procedures, `how_to/`, `DATABASE_SCHEMA`, `API_REFERENCE`, the risk register.

Human pages stay current by four mechanisms: a lint (forbidden content, links resolve); a `Human docs:` line in every
new decision record naming the human page it changes (or `none — <reason>`), which must change in the same PR; the
"system grew" test (every service, agent, adapter and service package and web app is named by the `about:` of some
human page; a `covers:` line of an engineering reference does not count, owner 2026-12-03); a monthly newcomer audit (questions answered from the pages alone, checked against code). Engineering
references keep `covers:`, the per-PR check and the two-weekly audit. Agent traps go to the narrowest `src/`
`CLAUDE.md`.

## Why

A 30-day read of agent transcripts: agents read living docs far less often than code and tests, and edited them more
often than they read them; only a handful of block maps and the deployment procedures were read at all. The layer cost
upkeep on every PR and served mainly a reader (the owner) it was not written for.

## Rejected alternatives

- **Keep the agent-facing docs.** The upkeep buys little: agents read the code, and a retelling of code does not tell
  the owner why.
- **A thin human layer on top.** Two descriptions per block, one of which drifts; the agent layer still costs per PR.
- **Generate docs from code.** Produces retelling; purpose, reasons and invariants are not in the code.

## Triggers to revisit

- Agents start reading a block's human page instead of its code while working (it needs an engineering reference).
- The newcomer audit keeps failing the same pages, or decision records mostly say `Human docs: none`.
- The "system grew" test is satisfied by `about:` lines on pages that do not describe the unit.
