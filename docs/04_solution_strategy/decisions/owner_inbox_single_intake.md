# Owner inbox: one standard intake, write only, one box per connection

Human docs: docs/05_building_blocks/owner_inbox/README.md
User guide: none — a connector for outside apps; the guide describes what the owner does in chat, and the Cabinet block is self-explanatory

**Date:** 2026-12-14; the mailbox model and inbox keys 2026-12-15. **Status:** Built (`feat/inbox-intake`; the mailbox
model on `feat/inbox-envelope`; inbox keys on `feat/inbox-keys`). Map: `docs/05_building_blocks/owner_inbox/README.md`; the
resource: `docs/05_building_blocks/remote_mcp_server/ENGINEERING.md`. Builds on `docs/10_rfcs/VOICE_NOTES_RFC.md` §9.4, §9.9.

## Problem

Every outside source had its own entry and its own authentication: the voice-note upload route with a signed device key,
the memory inbox with a resource of its own. Limits (size, rate, duplicates) were scattered per source, so each new
source meant a new entry to defend and a new set of rules to get right. The owner wants a new inbox to be "a type and an
instruction", not a new entry.

## Decision

- **One MCP resource, `/inbox-mcp`, scope `inbox_put`, one tool, `send`, with no inbox parameter.** It is the fifth
  resource of the one authorization server. (The tool was `put_record` until 2026-12-15: an MCP call is an HTTP POST
  anyway, and "put" suggested a record format the inbox no longer has.)
- **The box is the grant's.** A box is an owner-inbox type that opts in by declaring an intake spec (what it is for,
  its caps, the attachment kinds it accepts, the formats it recommends, one consent line). The owner picks the box on the consent page; it is bound to the grant (the code, the
  refresh token, the access-token claim `box`), the way the tasks resource binds its worker. A refresh can never change
  or drop it; a grant whose box is no longer served is refused at exchange and at refresh.
- **Exactly two credential kinds: an OAuth grant and an inbox key** (below, "Inbox keys"). The door routes on the key's
  prefix; anything else is read as an OAuth access token of this resource.
- **A connection is one client (or one key), one box, write only.** Two boxes are two connections. The Cabinet lists
  grants and keys side by side and revokes them one by one (`GET /api/user/inbox/connections`,
  `DELETE /api/user/inbox/connections/<id>`); the next call of a revoked grant or a deleted key is refused.
- **The binding invariant (owner, 2026-12-14):** a write credential gives only write into its own box — nothing else; it
  reads nothing, cannot name another box, learns nothing about stored records.
  - The answer to each envelope is one of a closed set (`accepted`, `accepted_masked`, `limit`, `refused` with one
    reason of a closed list, `error`), each a fixed text: nothing that was sent, nothing about stored items, no exception text. Any
    unexpected exception gives the fixed `error` text and is logged by exception type only.
  - Every limit lives in one intake service, never in a source: envelopes per call, the envelope's form and size, the
    attachment kinds of the box, the prohibited contents, per connection per day, per box per user per day. The
    connection cap is counted first and the box cap must exceed it, so one flooding connection cannot use up the room
    of the others.
  - What arrives is outside data, never the owner's words: a box's type must declare provenance `OUTSIDE`, which the
    spec checks when it is registered.
  - The invariant is pinned over every route and tool by one credential-matrix test,
    `tests/unit/test_inbox_credential_matrix.py`.
- **First box: `money_transaction`.** Anything a source knows about a movement of money, in the source's own shape.
  It does not wake the bot (`wakes_bot=False`: not offered in the `$inbox` picker; the items are listed in the
  Cabinet); since 2026-12-16 the inbox secretary reads it daily at 07:00 and writes read-only batch files the bot reads
  on its own reminder (`decisions/inbox_secretary.md`). Until then it was store-only (`store_only`, now removed); a
  pending item still expires after 30 days (see Known gaps).

## The mailbox model (owner, 2026-12-15)

The owner's words: "The inbox is a MAILBOX. It cannot have requirements for how envelopes are marked. It knows how to
receive envelopes (sometimes parcels and small packets). That is, only the form of the item sent. It has a limit." And
on duplicates: "we do not need a tracking number … a duplicate is decided by the sorter later."

- **An envelope has form only.** `text` (optional, any content) and `attachments` (optional, each `{name, data}`:
  `name` is for display only, sanitized, at most 200 characters; `data` is base64), at least one of the two; unknown
  keys are ignored. The record schema (source id, date, amount, currency, account, counterparty, description) and its
  validation are gone. The item's time is the receipt time.
- **No deduplication.** Every envelope accepted is an item of its own under a fresh id; the bot that sorts the box
  later recognises what came twice. The answer `duplicate` and the per-connection source-id namespacing are gone.
- **Limits** (`src/domain/inbox_envelope.py`): text at most 20,000 characters, at most 5 attachments, at most 2.5 MiB of
  decoded attachments per envelope (the MCP SDK takes a request body of at most 4 MiB and base64 adds a third), at most
  25 envelopes per call for the money box; the daily caps as before.
- **Accepted and recommended.** A box ACCEPTS attachment kinds: anything else refuses the envelope (`kind_not_accepted`).
  It RECOMMENDS formats, each with the reason, in the tool description, so an assistant sending into it prepares the
  right one. The money box accepts PDF, JPEG, PNG, HEIC, plain text (CSV and Markdown included), XLSX and XLS, and
  recommends the envelope's text for one operation, a Markdown or CSV attachment for several or a statement (the
  assistant reads text directly and the structure survives), and a PDF or an image only when the source has nothing
  else (they need recognition, slower and less exact).
- **Kinds are told by content** (`src/domain/attachment_kind.py`): by signature, never by the name or a declared type.
  A name and a type are the sender's words and cost nothing to fake; a check by name would let a binary file named
  `.csv` into a box that reads text, and refuse a real statement whose name has no extension. The workbooks are told by
  the entry names their container stores in the clear (an XLSX's `[Content_Types].xml` and `xl/workbook.xml`, found by
  a byte search, since a ZIP keeps every entry's name uncompressed; an XLS's OLE2 directory entry `Workbook` or `Book`),
  so a Word document in the same container is not a workbook. No archive is opened or parsed at the door: parsing
  belongs to the sandbox (`src/services/CLAUDE.md`).
- **Prohibited contents** (owner, 2026-12-15, like the post's list of items that must not be sent): no full card
  number, no full account number or IBAN, no CVV or CVC, no PIN, no password or one-time code; card and account numbers
  are masked to the last four digits. Why: what the inbox holds may be shown back to the owner in a chat, and a full
  number there is an accidental leak. The tool description gives the reason, then the rule. The intake checks in code,
  as the personal-data gate checks a push (`src/domain/prohibited_content.py`): the envelope's text and every TEXT
  attachment are scanned for a full card number (13 to 19 digits, single spaces or dashes allowed, a card network's
  prefix AND the Luhn check: the prefix cuts the false positives, since about one random digit run in ten passes Luhn)
  and for a valid IBAN (ISO 13616, mod 97). PDFs, images and workbooks are not scanned (no parser or recognition runs
  at the door), and codes, PINs and passwords cannot be told from other text: for those the description is the only
  guard.
- **A full number is masked, not refused** (owner, 2026-12-15: "fire-and-forget senders never read the answer, a
  refusal would lose the envelope silently"). Every letter and digit of a number found but the last four becomes `•`,
  separators kept, so the text keeps its length and stays readable. A TEXT attachment is decoded as the kind's rule
  reads it (UTF-8, else Windows-1252, else Latin-1), masked and encoded again in the same encoding (Latin-1 has no `•`:
  there the mask is `*`); the stored file is the masked one, its size and SHA-256 the masked bytes'. The envelope is
  then accepted with its own closed answer, `accepted_masked` ("accepted: a full card or account number was masked
  …"), and the log names only that code, never the match. The description keeps the rule (mask to the last four,
  never send a CVV, PIN or password) and says the inbox masks what it finds. Until 2026-12-15 a hit refused the
  envelope (`full_number`).
- **Storage.** Attachments go to the media bucket through the same port the voice notes use, at
  `owner-inbox/<user>/<type>/<item_id>/<n>-<sha16>.<ext>`, BEFORE the item is received, so an item never names a
  missing file. The item's payload holds `text` and the attachments' refs (`path`, `kind`, `size`, `name`, `sha256`),
  never the bytes (a Firestore document is capped at 1 MiB). Each item's files sit under its own fresh id, so no two
  envelopes ever share an object: a failed file write deletes everything that envelope wrote; a `receive` that raises
  deletes nothing, because it can raise after the item was stored (its prepare step not enqueued), and an item must
  never lose its files. Since the inbox secretary (2026-12-16) an envelope box's `on_final` deletes nothing: the batch
  files name the originals by ref until the bucket's 30-day rule removes them (`decisions/inbox_secretary.md`).

## Inbox keys (owner, 2026-12-15)

A program cannot do browser consent: a script on Cloud Run or another server that forwards a bank feed, an iPhone
Shortcut that forwards a card notice. For them the door takes a second credential kind, an **inbox key**.

- **The key.** `alekik_` and 256 random bits (URL-safe base64, 43 characters), the worker key's shape; the shape is
  checked before any read. It is stored nowhere: the record's id is its keyed digest under `SECRET_DIGEST_KEY`
  (purpose `inbox_key`), in `<prefix>owner_inbox_keys`, with the user, account, box, a random `connection_id`, the
  owner's `label`, `created_at` and `last_used_at` (written at most once a day, never per call). Neither the key nor its
  digest is ever logged; a log names the key `key:<connection id, 8>`.
- **Minted, listed and revoked in the Cabinet** (the Inbox tab's Connections block, behind the facts PIN): the owner
  picks a box and a name, the key is shown once. **Revoking deletes the record**: there is no revocation flag and no
  hint field.
- **Same door, same rules.** The key path: shape, lookup by digest, the user gate (stored, active, whitelisted: the
  check the OAuth refresh runs), the box served AND admitting keys. Every call re-reads the key (deleted: refused) and
  the user gate, as a grant is re-checked. A key is a connection: its daily cap counts under its connection id, the box
  cap stays shared. Refusals are the closed `401` and answers of the OAuth path.
- **Which boxes admit keys: `bearer_keys` on the box's intake spec, off by default.** The owner's rule: whatever sorts
  a key-fed box must run without outward tools. A box that admits keys must not wake the bot (`wakes_bot=False`; the
  spec refuses the combination when it is registered): its letters are read by the tool-less inbox secretary, and the
  bot meets only that record (`decisions/inbox_secretary.md`). Until 2026-12-16 the rule was "must be `store_only`",
  because no such sorter existed. The money box admits keys. The memory inbox never admits them: it is not an intake box at all, and nothing makes it one here.
- **The label is never shown to the bot.** An item sent with a key records the fixed source `inbox key <connection id>`,
  never the owner's label: a label such as a bank's name would lend a planted item the look of a real source. The
  Cabinet shows the label.

## Alternatives rejected

- **One entry per source.** The attack surface and the rules grow with every source, and each limit is re-implemented.
- **An inbox argument on the tool.** A credential could then name another box; the binding would depend on a check in
  every handler instead of on the absence of the parameter.
- **Duplicates per box.** The answer would tell one connection that another already sent a record with that id.
- **A record schema per box** (the first build: required source id and date, optional amount, currency, masked account,
  counterparty, description). Every source describes money differently; the schema made each sender translate, refused
  whole what did not fit, and duplicated the sorting the assistant does anyway.
- **Deduplication at the door by a sender's id.** It needs every source to have a stable id, and it cannot see the
  same operation sent by two sources; the sorter sees both.
- **Kinds by file name or declared MIME type.** Free to fake, and wrong for real files without an extension.
- **Prohibited contents by description alone.** A request a sender may ignore; the code check is cheap for the two
  kinds of number that can be recognised.
- **Refusing an envelope with a full number** (the first build). A sender that fires and forgets never reads the
  answer, so the envelope was lost without anyone knowing; masking keeps it and still keeps the number out.
- **A static bearer key for clients that can do browser consent.** OAuth stays their path; a key is for a program.
- **Google OIDC tokens for programs** (a Cloud Run service account's identity token). The worst case is the same as a
  key's (whoever holds the credential sends into the box), it serves one platform only, and it is a second verification
  path to keep.
- **Signed requests** (a client key that signs each request). The sender still holds a secret, so the worst case does
  not shrink, and an iPhone Shortcut cannot sign.
- **Key expiry.** It breaks fire-and-forget senders, which fail silently on the day the key lapses, and lowers no worst
  case: a stolen key is used at once. Revocation in the Cabinet is the control.

## Later, not built

The voice-note upload keeps its own signed route, and the memory inbox stays a resource of its own; moving either onto
this door is a decision of its own.
Proposed, not built: an inbox key unused for a number of days stops working (idle expiry, the owner's wish; not a
fixed term, which breaks fire-and-forget senders). Today keys never expire.

## Known gaps

- **A box that keeps files never outlives the bucket's age rule.** The media bucket deletes every object after 30
  days (`src/adapters/gcs_media_adapter.py`; the rule is applied by hand, `docs/07_deployment/README.md`), so the money
  box's items expire after 30 days (`expire_days`), never later than their files go. Keeping items longer needs a
  lifecycle rule for `owner-inbox/` first, then the box's `expire_days`.

- **The user data export does not cover the owner inbox** (neither the items nor their files).

## Revise when

- A second box needs an envelope bigger than the call bound allows, or a read (the invariant, not the limit, would
  then need a decision).
- A sender needs to send a PDF or an image that must be checked for full numbers: the door would then need a parser or
  recognition, which it does not run.
- The consent picker lists enough boxes that a connection per box is a burden for the owner.
- A third credential kind is proposed: the credential matrix must grow with it before it ships (inbox keys have their
  own walk in `tests/unit/test_inbox_credential_matrix.py`).
- A box that admits keys needs a sorter with outward tools: the `wakes_bot` rule and the secretary's tool-less reading
  must be revisited first.
