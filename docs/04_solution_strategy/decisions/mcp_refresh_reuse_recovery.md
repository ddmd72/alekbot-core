# A rotated MCP refresh token is accepted once more while its successor is unused

Human docs: docs/05_building_blocks/remote_mcp_server/README.md

**Status:** Adopted
**Date:** 2026-12-05
**Scope:** the remote MCP server's refresh grant (`MCPAuthorizationService.rotate_refresh_token` /
`recover_refresh_token`, `FirestoreMCPClientRepository`, `MCPSdkOAuthProvider`). Engineering map:
`docs/05_building_blocks/remote_mcp_server/ENGINEERING.md` step 6.

## Context

Refresh tokens rotate on every exchange (OAuth 2.1): the server revokes the presented token and issues a successor. The
revoke and the save happen before the response is sent. When the response never reaches the client (the server answered
after the client had given up, the connection dropped), the server has already rotated but the client still holds the
old token. Its next refresh presents a revoked token, gets `invalid_grant`, and the connector stays dead until the owner
connects it again by hand. One slow stretch of the service is then enough to cut every connector at once.

## Decision

**"Successor never used."** A revoked refresh token R is exchanged once more only when all of these hold:

- R was revoked by a rotation. Rotation is now one transaction (`rotate_refresh_token_record`): it reads R and, only
  while R is active, revokes it with the successor's hash (`replaced_by`, `revoked_reason = rotated`) and creates S.
  Before, S was saved by a separate unconditional write after the claim: a write the client library retried after it
  had been applied could bring back an S that a recovery had revoked in between, and a kill switch falling between the
  claim and the save missed S. Every other revoke (RFC 7009, a refused grant check, the kill switch, the account lock,
  a Cabinet grant or worker revoke) leaves no `replaced_by`, and `revoke_refresh_token` clears it.
- R's successor S is stored, belongs to the same client, user and account, is still active (never rotated, never revoked
  in any other way) and has not expired; R has not expired either (`refresh_recovery_refusal`, `src/domain/mcp.py`).
- The grant is still allowed (user exists, is active, has an email, is whitelisted; the tasks flag for a tasks grant),
  as at every rotation. A refusal revokes the presented token, as rotation does, which also clears its `replaced_by`.

Then one Firestore transaction (`recover_refresh_token`) re-reads R and S, re-checks the rule and that R still names
the successor the SDK's load saw, revokes S (`revoked_reason = superseded_by_recovery`, no `replaced_by`: S is never
recovered itself), creates a new token N with the grant's id, worker, `granted_at`, resource, client, user and account,
and the requested scopes capped to S's (never more than the lost rotation granted), and points R's `replaced_by` at N. The access token is minted as by rotation. A client that loses this
response too can recover again while N stays unused.

The SDK provider routes the exchange by what its load saw: an active token rotates, a recoverable revoked one recovers.
Rotation never recovers, so of two concurrent exchanges of one active token exactly one still succeeds.

Everything else refuses exactly as before: S used, S revoked by the kill switch or the lock, R revoked without
`replaced_by` (every token revoked before this change), R or S expired, a lost race, an R naming no stored token.

## Security trade-off

A stolen refresh token that has already been rotated can be exchanged while the legitimate client has not yet used its
successor. The thief then holds the live token and the legitimate client is refused at its next refresh: the same
outcome as today's theft of a token the client has not yet rotated, and the owner sees the connector drop and revokes
the grant in the Cabinet. Once the successor has been used, reuse of the old token is refused, so the window closes at
the legitimate client's first successful refresh. Two recoveries from one load state commit once; a second recovery
that loads after the first committed recovers again from the still unused new token. That is the same client retrying,
and at no point does one old token have two active successors.

What this rule does not do is detect reuse and revoke the whole grant (OAuth 2.1's refresh-token reuse detection). Today
a reused revoked token is refused and nothing else happens; that stays so for every reuse the rule does not accept.

## Alternatives rejected

- **A time-based grace window** (accept the previous token for N seconds after rotation, as the Cabinet's device
  sessions do for two tabs). It does not help the case it is for: a client that gave up retries after an arbitrary
  delay, often past any short window, and a long window is a long theft window that does not end when the successor is
  used.
- **Return the same successor again** to a repeated exchange. It needs the successor's plain value stored (the server
  keeps only hashes, `SECRETS_AT_REST_RFC`), or a sealed copy of it: a new secret at rest for no gain over issuing a
  fresh one.
- **No change.** Every slow stretch of the service can force the owner to reconnect every connector by hand.

## Consequences

- Two new fields on refresh-token documents, `replaced_by` and `revoked_reason`, absent on older documents and read as
  None: those tokens are never recoverable. No index is needed (documents are read by id).
- Two new port operations, `MCPClientRepository.rotate_refresh_token_record` (rotation's claim and the successor's
  create in one transaction) and `recover_refresh_token`; the service no longer saves a rotated successor with
  `save_refresh_token`. The code exchange still does: its token is known to nobody until the response is sent, and a
  create there would turn a retried, already applied commit into a failed exchange.
- A recovery logs `[MCP] refresh reuse recovered` at warning with 8-character hash prefixes and the client id; a
  refused recovery logs `MCP refresh reuse refused` with the rule's reason.
- Tests: `tests/unit/domain/test_mcp_refresh_recovery.py` (the rule), `tests/unit/adapters/test_mcp_client_store_kit.py`
  (the transaction and the token endpoint over the real store).
