# Owner inbox: one standard intake, write only, one box per connection

Human docs: docs/05_building_blocks/owner_inbox/README.md
User guide: none — a connector for outside apps; the guide describes what the owner does in chat, and the Cabinet block is self-explanatory

**Date:** 2026-12-14. **Status:** Built (branch `feat/inbox-intake`). Map: `docs/05_building_blocks/owner_inbox/README.md`; the
resource: `docs/05_building_blocks/remote_mcp_server/ENGINEERING.md`. Builds on `docs/10_rfcs/VOICE_NOTES_RFC.md` §9.4, §9.9.

## Problem

Every outside source had its own entry and its own authentication: the voice-note upload route with a signed device key,
the memory inbox with a resource of its own. Limits (size, rate, duplicates) were scattered per source, so each new
source meant a new entry to defend and a new set of rules to get right. The owner wants a new inbox to be "a type and an
instruction", not a new entry.

## Decision

- **One MCP resource, `/inbox-mcp`, scope `inbox_put`, one tool, `put_record`, with no inbox parameter.** It is the fifth
  resource of the one authorization server.
- **The box is the grant's.** A box is an owner-inbox type that opts in by declaring an intake spec (the record format,
  its caps, one consent line). The owner picks the box on the consent page; it is bound to the grant (the code, the
  refresh token, the access-token claim `box`), the way the tasks resource binds its worker. A refresh can never change
  or drop it; a grant whose box is no longer served is refused at exchange and at refresh.
- **A connection is one client, one box, write only.** Two boxes are two connections. The Cabinet lists them and revokes
  them one by one (`GET /api/user/inbox/connections`, `DELETE /api/user/inbox/connections/<grant_id>`); the next call of
  a revoked grant is refused.
- **The binding invariant (owner, 2026-12-14):** a write credential gives only write into its own box — nothing else; it
  reads nothing, cannot name another box, learns nothing about stored records.
  - The answer to each record is one of a closed set (`accepted`, `duplicate`, `limit`, `refused`, `error`), each a
    fixed text: no record content, no id, no exception text. Any unexpected exception gives the fixed `error` text and
    is logged by exception type only.
  - Duplicates are counted per connection: the source's record id is namespaced by the grant before the inbox derives
    its item id, so `duplicate` never reveals another connection's record.
  - Every limit lives in one intake service, never in a source: records per call, per-type record validation (format
    and sizes), per connection per day, per box per user per day. The connection cap is counted first and the box cap
    must exceed it, so one flooding connection cannot use up the room of the others.
  - Records are outside data, never the owner's words: a box's type must declare provenance `OUTSIDE`, which the spec
    checks when it is registered.
  - The invariant is pinned over every route and tool by one credential-matrix test,
    `tests/unit/test_inbox_credential_matrix.py`.
- **First box: `money_transaction`.** Any record of a movement of money, from any source: the source's own description
  whole, and a few optional structured fields (amount, currency, a masked account, counterparty, description). It is
  store-only (`store_only`: no run, not offered in the `$inbox` picker; the records are listed in the Cabinet) until the
  skill that sorts them with the owner exists.

## Alternatives rejected

- **One entry per source.** The attack surface and the rules grow with every source, and each limit is re-implemented.
- **An inbox argument on the tool.** A credential could then name another box; the binding would depend on a check in
  every handler instead of on the absence of the parameter.
- **Duplicates per box.** The answer would tell one connection that another already sent a record with that id.
- **A static bearer key per source.** Rejected for clients that can do browser consent; kept in mind for those that
  cannot (below).

## Later, not built

A second door for clients that cannot do browser consent (server jobs, the locked phone with large files): requests
signed by a client key, with the same rules behind it. The voice-note upload then moves onto it, and the memory inbox
becomes a box.

## Revise when

- A second box needs a record bigger than the call bound allows, or a read (the invariant, not the limit, would then
  need a decision).
- The consent picker lists enough boxes that a connection per box is a burden for the owner.
- The second door is built: the credential matrix must grow with it before it ships.
