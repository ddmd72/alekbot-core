<!-- human-doc
about:
  src/composition/mcp_setup.py
  src/composition/mcp_sdk_oauth_provider.py
  src/composition/token_text_fastmcp.py
  src/composition/drive_mcp_setup.py
  src/composition/drive_connector_tools.py
  src/composition/drive_link_setup.py
  src/composition/voice_mcp_setup.py
  src/composition/tasks_mcp_setup.py
  src/composition/memory_inbox_mcp_setup.py
  src/web/mcp_consent_app.py
  src/web/mcp_dispatcher.py
  src/web/mcp_error_logger.py
  src/web/drive_link_app.py
  src/adapters/firestore_mcp_client_repository.py
  src/adapters/firestore_drive_link_store.py
  src/adapters/http_media_stream_adapter.py
  src/ports/mcp_client_repository.py
  src/ports/drive_link_store.py
  src/ports/media_stream_port.py
  src/services/mcp_authorization_service.py
  src/services/connector_text_service.py
  src/services/drive_link_service.py
  src/services/voice_mcp_token_service.py
  src/domain/mcp.py
  src/domain/mcp_resource.py
  src/domain/connector_texts.py
  src/domain/voice_mcp_token.py
  src/domain/external_task_mcp_*.py
  src/domain/memory_inbox_mcp_*.py
  src/domain/memory_inbox_items.py
-->
# Remote MCP Server

## What it is for

Outside AI assistants, such as the chat apps the owner already uses, are good conversationalists but know nothing about
the owner. The exocortex has the memory. This block lets such an assistant use the exocortex as a set of tools, so the
outside conversation can be informed by what the system knows.

The direction is strictly one way: the outside client calls in; the exocortex never calls out through this block. The
outside assistant is a guest. It sees only what a tool hands it, and each tool is narrow.

Four tool sets are served, each for a different purpose and each with its own permission:

- **Facts.** The assistant sends a few search phrases and gets back matching facts as plain text. All search logic stays
  in the memory system; the connector is a thin door.
- **Drive.** Read-only tools over the owner's drive: search, find passages, read, list a folder, read the owner's notes,
  and fetch a one-time download link. Nothing that writes exists.
- **Tasks.** The worker side of the external task queue: claim a task, keep a lease, submit a result or give up. See
  [external task queue](../external_task_queue/README.md).
- **Memory inbox.** One write-only tool through which an outside assistant can tell the system what it learned about the
  owner. It reads nothing back, and what it sends is not treated as the owner's words until the owner confirms each item
  by hand. See [memory inbox](../memory_inbox/README.md).

A fifth thing lives here only because it shares the token checks: a short-lived, per-call token that lets Lelik's own
voice session reach the drive tools.

What it is not. It is not the Cabinet login; the consent page only reads the Cabinet session to learn who is approving.
It is not a general MCP framework: the tool sets are fixed in code. And it is not the outbound side, where the bot calls
other tool servers; that is in [web and maps search](../web_and_maps_search/README.md).

## How it fits

- **Memory** answers the facts tool; **user drive** answers the drive tools; the **external task queue** and the
  **memory inbox** own the data behind their tools. This block is only the door and its locks.
- **Identity and account security.** The owner approves a connector in the Cabinet; the whitelist, the account lock and
  the facts PIN all apply. See [identity and access](../identity_and_access/README.md) and
  [account security](../account_security/README.md).
- **Secrets at rest.** Client secrets, authorization codes and link identifiers are stored encrypted or as keyed digests.
  See [secrets at rest](../secrets_at_rest/README.md).
- **Voice.** Lelik's voice call can carry a limited drive connection. See [voice companion](../voice_companion/README.md).
- **Where it runs.** It is part of the main service, dispatched by path next to the web application.

## How it works

**One authorization server, four resources.** A client discovers the server, registers itself, and sends the owner to a
consent page. The page names the client and what it asks for, links to the privacy policy, and the owner approves or denies. Approval is only possible
for a signed-in Cabinet user, and for an owner who has set a facts PIN only while the facts are unlocked on that Cabinet
session. The chat is not told that a connector was approved; the Cabinet's connectors page lists it. After approval the client trades a one-time code
for an access token and a refresh token.

**A refresh token works once.** Each refresh retires the refresh token and issues a new one, in a single step, so
nothing can slip in between: a revoke by the owner always catches the new token too, and a retried write can never
revive a token that was revoked meanwhile. An old token presented again is refused. A client that never received the
answer to a refresh (the server was too slow and the client gave up) is refused too, and the owner connects it again by
hand: a window in which a stolen old token would still work is not worth saving that step.

**A token is bound to one resource.** Each token names the resource it is for, and the scope must belong to that
resource. A facts token cannot open the drive; a drive token cannot claim tasks. A task grant is further bound to one
worker the owner picks at consent.

**Every call re-checks the grant.** The token alone is not enough. On each call the server checks that the account is not
locked and that the grant still exists and its owner is still allowed. A grant the owner revokes in the Cabinet, or an
owner taken off the whitelist, is refused on the very next call, not when the token would have expired.

**The drive connector.** Each of the owner's drives has a separate connector access setting, and by default it grants
nothing. A reference outside access, a malformed reference and a missing item all get the same neutral refusal, so the
connector cannot be used to learn what exists. The download link is a one-time capability: a random identifier, stored
only as a keyed digest, that works once within a short time, streams the bytes through the service and re-checks the grant
and access at fetch time.

**The wording of the tools lives in stored prompts.** What the drive, tasks and inbox tools say to a client comes from
prompt tokens, not from code, so wording can change without a deploy. If the first load fails, the tool set is not
offered at all rather than served with improvised text.

**Voice tokens.** For a plain companion call on one of the voice providers, the control plane mints a token for that call
only. It is never stored, it carries a record of the live call that is deleted at hang-up, and it only reaches the drive
tools. The two kinds of token never verify on each other's path.

## Principles and what must never break

- **One direction.** The outside assistant calls in; nothing goes out.
- **Least capability per resource.** Four permissions, never merged. An existing connector never silently gains the task
  queue or a write path into memory; the owner adds those as new connectors on purpose.
- **Nothing an outside assistant writes counts as the owner's words.** Submissions wait for the owner's confirmation one
  by one. This protects the memory from being polluted by text the system's consolidator would otherwise take as the
  owner's own.
- **The grant is checked at use, not at issue.** Revoking must take effect on the next call.
- **No existence oracle.** The drive door answers refusal and absence identically.
- **Accept liberally, advertise strictly.** The advertised tool schema carries no constraints that would turn a
  recoverable input into a failed call; bounds are enforced quietly in code. A client that caches tool lists must be
  re-added to see a changed schema.
- **The consent page is hostile territory.** The client name comes from anonymous registration and is escaped; the page
  allows almost nothing to load and cannot be framed.
- **Secrets are never stored in the clear and never logged.** Tokens, tickets and authorization headers stay out of logs;
  logs carry counts and short identifiers, never the queries or the submitted text.
- **Fail closed.** Anything that must be secure to function, such as the cipher and the digest key, is checked at startup,
  not in this block's own setup, which tolerates a missing optional resource and simply does not serve it.
- **The download link limits are an owner ruling.** They are not raised without measuring a real client's behaviour.

## Decisions behind it

- [Remote MCP server RFC](../../10_rfcs/REMOTE_MCP_SERVER_RFC.md): the facts connector.
- [Drive MCP connector RFC](../../10_rfcs/DRIVE_MCP_CONNECTOR_RFC.md): drive tools, connector access, the link.
- [Lelik voice MCP RFC](../../10_rfcs/LELIK_VOICE_MCP_RFC.md): the voice token.
- [External task queue RFC](../../10_rfcs/EXTERNAL_TASK_QUEUE_RFC.md): the tasks resource.
- [Memory submissions RFC](../../10_rfcs/MCP_MEMORY_SUBMISSIONS_RFC.md) and the
  [memory inbox decision](../../04_solution_strategy/decisions/memory_inbox_external_submissions.md).
- [Liberal tool input](../../04_solution_strategy/decisions/mcp_tool_schema_liberal_input.md) and
  [secrets at rest](../../04_solution_strategy/decisions/secrets_at_rest_cipher_and_digest.md).

The technical map for engineers is [ENGINEERING.md](ENGINEERING.md).

## Where to start reading

- `docs/05_building_blocks/remote_mcp_server/ENGINEERING.md`: the full technical map.
- `src/web/mcp_dispatcher.py`: which application owns a path.
- `src/services/mcp_authorization_service.py`: every authorization rule in one service.
- `src/domain/mcp_resource.py`: how scope and resource are tied together.
- `src/composition/drive_mcp_setup.py`: the shape of one drive tool call.
- `src/services/drive_link_service.py`: the one-time download link.
