# Pre-authentication routes are limited per client address, in memory

Human docs: docs/05_building_blocks/identity_and_access/README.md
User guide: none — the limit never meets normal use; nothing a user of the bot does changes

**Date:** 2026-12-14 · **Status:** Accepted · **Scope:** every Quart route of the main service and the indexer, and the
MCP dispatcher's paths (`/register`, `/authorize`, `/token`, `/revoke`), which never reach Quart.

## Decision

Every route has one class (`src/web/public_rate_limit.py`): public (sign-in, session, client registration, OAuth token,
capability link, voice-note upload — its body is read before the capture key's signature is checked), signed webhook, authenticated, or static/health; `tests/unit/web/test_public_rate_limit.py` fails on a
served route it does not classify. A `before_request` hook per Quart app, and an ASGI wrapper in front of the MCP
dispatcher, take a token from the client's bucket of the route's public class (`src/domain/token_bucket.py`; limits with
their reasons in `src/domain/public_route_limits.py`). Over the limit: `429`, `Retry-After`, a fixed body, one WARNING
per refusal streak naming a per-instance keyed digest of the address, never the address. Client registration, whose
call writes a lasting record, also has an all-clients ceiling (30 an hour), checked after the client's own bucket so a
refused client never drains it. Webhooks (shared provider ranges, verified by signature), authenticated routes (their
own checks and limits), pages and a real CORS preflight (OPTIONS with `Origin` and `Access-Control-Request-Method`) are
exempt; any other OPTIONS is counted, as the MCP SDK runs its handler for it (the guard `src/web/mcp_oauth_guard.py` sits inside the wrapper, so a call is counted before the guard refuses it). The client is the rightmost
`X-Forwarded-For` entry on Cloud Run, all header lines joined in order (`src/domain/client_address.py`, shared with the
task API's `401` limit), and the socket peer locally; IPv6 counts per /64.

Buckets live in each instance's memory, at most `MAX_TRACKED_CLIENTS`: the limit is per instance, so `N` instances give a
client up to `N` budgets. Accepted: the main service runs one instance.

Also accepted: an attacker with many addresses gets many buckets (sign-in is not grouped wider than /64; registration
has its ceiling); and the connectors' platform registers from shared outgoing addresses, so a stranger adding our
connector in his own claude.ai can drain `/register` for everyone that platform registers. The rightmost-entry rule is
not stated by a Cloud Run page; it gets a black-box check after deploy: forged extra `X-Forwarded-For` entries and
header lines must leave a caller in the same bucket. A proxy put in front would make its address the rightmost entry,
and every caller would share one key.

## Rejected

- **Cloud Armor:** needs an external Application Load Balancer in front of Cloud Run; the domains are plain DNS mappings.
- **A shared Firestore counter:** a write per anonymous request is the very amplification being defended against.

## Revisit when

- the main service scales out and a per-instance budget is too loose;
- a load balancer goes in front (Cloud Armor; the trusted `X-Forwarded-For` entry moves one to the left);
- the owner, his family or a provider meets a `429` in normal use (raise that class's limit or reclassify the route);
- a stranger's registrations through the connectors' platform shut out a real one (per-client keys there stop helping);
- sign-in guessing arrives from many addresses (group wider, or add an all-clients ceiling to that class).
