# Pre-authentication routes are limited per client address, in memory

Human docs: docs/05_building_blocks/identity_and_access/README.md
User guide: none — the limit never meets normal use; nothing a user of the bot does changes

**Date:** 2026-12-14 · **Status:** Accepted · **Scope:** every Quart route of the main service and the indexer, and the
MCP dispatcher's paths (`/register`, `/authorize`, `/token`, `/revoke`), which never reach Quart.

## Decision

Every route has one class (`src/web/public_rate_limit.py`): public (sign-in, session, client registration, OAuth token,
capability link), signed webhook, authenticated, or static/health; `tests/unit/web/test_public_rate_limit.py` fails on a
served route it does not classify. A `before_request` hook per Quart app, and an ASGI wrapper in front of the MCP
dispatcher, take a token from the client's bucket of the route's public class (`src/domain/token_bucket.py`; limits with
their reasons in `src/domain/public_route_limits.py`). Over the limit: `429`, `Retry-After`, a fixed body, one WARNING
per refusal streak naming a per-instance keyed digest of the address, never the address. Webhooks (shared provider
ranges, verified by signature), authenticated routes (their own checks and limits) and pages are exempt. The client is
the rightmost `X-Forwarded-For` entry on Cloud Run, the one Google's front end appends (as the task API's
`client_address`), and the socket peer locally; IPv6 counts per /64.

Buckets live in each instance's memory, at most `MAX_TRACKED_CLIENTS`: the limit is per instance, so `N` instances give a
client up to `N` budgets. Accepted: the main service runs one instance.

## Rejected

- **Cloud Armor:** needs an external Application Load Balancer in front of Cloud Run; the domains are plain DNS mappings.
- **A shared Firestore counter:** a write per anonymous request is the very amplification being defended against.

## Revisit when

- the main service scales out and a per-instance budget is too loose;
- a load balancer goes in front (Cloud Armor; the trusted `X-Forwarded-For` entry moves one to the left);
- the owner, his family or a provider meets a `429` in normal use (raise that class's limit or reclassify the route).
