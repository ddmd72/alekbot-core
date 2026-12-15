<!-- living-doc
covers:
  src/domain/inbox_key.py
-->
# Sending into the owner inbox with an inbox key

For a program that sends envelopes into one box of the owner inbox: a script on Cloud Run or another server, an iPhone
Shortcut. Why a key and what it may do: `docs/04_solution_strategy/decisions/owner_inbox_single_intake.md` ("Inbox
keys"); the owner's side: `docs/05_building_blocks/owner_inbox/README.md` ("Connecting a program").

Everything below uses placeholders: `https://<bot>/inbox-mcp` is the bot's intake address and `<inbox key>` the key the
Cabinet showed once (`alekik_` and 43 characters). Keep the key in the sender's secret store, never in code or a log.

## One call

The door is an MCP resource served statelessly: a program sends ONE plain HTTP POST of the JSON-RPC method
`tools/call` for the tool `send`. No `initialize`, no session, no other method is needed.

Headers:

- `Authorization: Bearer <inbox key>`
- `Content-Type: application/json`
- `Accept: application/json, text/event-stream` (both, or the door answers 406)

Body: one JSON-RPC request whose `arguments.envelopes` is a list of envelopes. An envelope is an object with `text`
and/or `attachments` (each `{"name": "...", "data": "<base64>"}`); there is no box, date or id to fill: the key names
the box, the receipt time is the item's time.

```bash
curl -sS https://<bot>/inbox-mcp \
  -H "Authorization: Bearer <inbox key>" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/call",
       "params": {"name": "send", "arguments": {"envelopes": [{"text": "Payment 12.40 EUR, card **** 0000"}]}}}'
```

```python
import json
import urllib.request

body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "send", "arguments": {"envelopes": [{"text": "Payment 12.40 EUR, card **** 0000"}]}}}
request = urllib.request.Request(
    "https://<bot>/inbox-mcp", data=json.dumps(body).encode(), method="POST",
    headers={"Authorization": "Bearer <inbox key>", "Content-Type": "application/json",
             "Accept": "application/json, text/event-stream"})
with urllib.request.urlopen(request, timeout=30) as response:
    raw = response.read().decode()
# the answer is JSON, or one server-sent event whose `data: ` line holds the same JSON
data = next((line[len("data: "):] for line in raw.splitlines() if line.startswith("data: ")), raw)
result = json.loads(data)["result"]
answers = [line.split(". ", 1)[-1] for line in result["content"][0]["text"].splitlines()]   # "1. accepted: …"
if result["isError"] or not all(answer.startswith("accepted:") for answer in answers):
    raise RuntimeError("the inbox did not accept every envelope")   # alert; never log the key
```

## Reading the answer

- **HTTP 401**: the key is refused (deleted in the Cabinet, malformed, the owner's account locked or not allowed, or its
  box no longer takes keys). Nothing was stored. Retrying does not help: alert.
- **HTTP 200** with a `result`: one line per envelope, `1. accepted: stored in the inbox.`, `2. limit: …`, or
  `refused: <reason>` / `error: …`; a call refused as a whole answers one line without a number. `isError` is true
  when nothing was stored.
- **Treat any answer other than `accepted` for every envelope as a failure and alert.** A `limit` or an `error` may be
  sent again later; a `refused` will be refused again until what was sent changes.

## What never to send

No full card number, no full account number or IBAN, no CVV or CVC, no PIN, no password or one-time code; mask card and
account numbers to the last four digits. A full card number or valid IBAN the door finds in the text or a text
attachment is masked to its last four characters and the envelope is kept (`accepted: a full card or account number was
masked …`); the rest it cannot recognise, so the sender must not send it. Limits per envelope: text up to 20,000 characters, up to 5 attachments, up to 2.5 MiB of
decoded attachments; per call and per day the box's caps (a key's daily cap is its own; the box's is shared with the
owner's other connections).
