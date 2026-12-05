# MCP refresh rotation claims the old token and creates its successor in one transaction

Human docs: docs/05_building_blocks/remote_mcp_server/README.md

**Status:** Adopted
**Date:** 2026-12-05
**Scope:** the remote MCP server's refresh grant (`MCPAuthorizationService.rotate_refresh_token`,
`MCPClientRepository.rotate_refresh_token_record`, `FirestoreMCPClientRepository`). Engineering map:
`docs/05_building_blocks/remote_mcp_server/ENGINEERING.md` step 6.

## Context

Refresh tokens rotate on every exchange (OAuth 2.1): the server revokes the presented token and issues a successor.
Rotation was two writes. First the one-exchange claim, a transaction that revoked the old token and reported whether it
had been active. Then an unconditional `set` of the successor. Two gaps followed from the split:

- **A revoke between the claim and the save missed the successor.** The kill switch, the account lock or a Cabinet grant
  revoke reads the user's unrevoked tokens; run between the two writes, it found neither the old token (already
  revoked) nor the successor (not yet stored), and the successor was then saved active.
- **A retried write could bring a successor back.** The Firestore client retries a commit on a transient error. A `set`
  that was applied but answered with an error is re-applied later, and it overwrites whatever happened to the document
  in between, a revoke included.

Separately, a client that never received a rotation's response (the server answered after the client had given up)
still holds the old, revoked token. Its next refresh is refused, and the connector needs a manual reconnect.

## Decision

**Rotation's claim and the successor's creation are one transaction** (`rotate_refresh_token_record(old_hash,
new_token) -> bool`): read the old token; when it is absent or already revoked, write nothing and return False;
otherwise set its `revoked_at` and `create` the successor in the same commit. `create`, never `set`: a document already
under the successor's hash fails the whole commit, so nothing is overwritten and the old token is not claimed either.

- Of concurrent exchanges of one token exactly one wins, as before; the others get `invalid_grant`.
- A revoke of the user's tokens sees either the old token active (it revokes it, and the rotation is then refused) or
  the successor active (it revokes that); never neither.
- A retried or stale run re-reads the old token revoked and writes nothing, so it cannot bring back a successor revoked
  since.

**A rotated token is refused, always.** A client that lost a rotation's response reconnects by hand.

## Alternatives rejected

- **Accept a rotated token again for a few seconds after rotation** (a grace window, as some identity providers offer
  for retries). A client that gave up retries after an arbitrary delay, often past a short window; and for as long as
  the window lasts, a stolen rotated token works.
- **Accept a rotated token again while its successor has never been used.** Built and then withdrawn. It recovers a lost
  response whenever the client retries, but for as long as the successor stays unused a stolen rotated token can be
  exchanged, and the legitimate client is then the one refused.
- **The owner's choice between the two:** a manual reconnect after a lost response is preferred over any window in which
  a stolen rotated token works. The cause of lost responses, a blocked event loop that delayed them past the client's
  patience, is fixed separately.
- **Keep the two writes and re-check after the save.** Narrows the gaps without closing them; one transaction is
  simpler.

## Consequences

- One new port operation, `MCPClientRepository.rotate_refresh_token_record`; the service no longer saves a rotated
  successor with `save_refresh_token`. `revoke_refresh_token` is unchanged.
- The code exchange still saves its first refresh token with `save_refresh_token`: that token is known to nobody until
  the response is sent, and a `create` there would turn a retried, already applied commit into a failed exchange. A
  kill switch that runs while a code exchange is saving its token can still miss that token, as before this change.
- No new stored field and no index.
- Tests: the store kit `tests/unit/adapters/test_mcp_client_store_kit.py` (a replayed rotation write, a commit that
  fails on an existing successor, an absent or revoked old token) and the existing concurrent-exchange tests.
