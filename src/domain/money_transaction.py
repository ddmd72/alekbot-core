"""The `money_transaction` box of the owner inbox: anything a source knows about a movement of money, in the source's
own shape.

Sources describe money differently (a bank feed, a card notice, a statement, a shop's invoice or receipt, a screenshot),
so the box sets no record format: it takes envelopes (`inbox_envelope.py`) whose text and attachments are the source's
own. It accepts, by content, PDF, JPEG, PNG, HEIC, plain text (CSV and Markdown included), XLSX and XLS; it RECOMMENDS
text, because text is read directly and exactly, while a PDF or an image needs recognition
(`MONEY_TRANSACTION_INTAKE.recommended`).

Programs send into it with an inbox key as well as through an OAuth grant (`bearer_keys`), which the owner allows only
for a box that does not wake the bot. Once a day (07:00 owner-local, changed per user in Admin -> Inbox) the inbox
secretary reads the box's new envelopes, one model call each and no tools, and writes them as one read-only batch file
under `references/inbox/money_transaction/` (`inbox_secretary.py`, `InboxSecretaryService`); the bot reads the batches
on its own reminder, guided by the seeded `money-inbox` skill. A run takes at most 20 envelopes; the rest wait for the
next. They are outside data (`Provenance.OUTSIDE`): a source's text is never the owner's words. A handed item is kept 60
days (`purge_after_final`), the window in which a file sent again is recognised (the item keeps its text and its
attachments' hashes), and the batch files are deleted after the same time; the originals stay in the media bucket until
its 30-day rule, so a failed item also expires after 30 days. Pure: no I/O.
"""
from datetime import time, timedelta

from .attachment_kind import AttachmentKind
from .inbox_secretary import ATTACHMENT_TEXT_MAX
from .owner_inbox_intake import IntakeBox, IntakeCaps, InboxIntakeSpec, RecommendedFormat
from .owner_inbox_policy import InboxInvariants, InboxSchedule, InboxSettings, InboxTypePolicy, Provenance

MONEY_TRANSACTION_TYPE_ID = "money_transaction"

MONEY_TRANSACTION_CAPS = IntakeCaps(per_call=25, per_connection_per_day=500, per_box_per_day=2000)

# A failed item expires no later than the media bucket deletes its files (every object deleted 30 days after it was
# stored, a bucket rule): a retry after that would name files that are gone. A handed item is kept 60 days: its text and
# its attachments' hashes are what the secretary recognises a file sent again by, and the batch files go after the same
# time, so every identity note names a batch that still exists (`inbox_secretary.py`).
MONEY_TRANSACTION_POLICY = InboxTypePolicy(
    settings=InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(7, 0),), expire_days=30),
    invariants=InboxInvariants(provenance=Provenance.OUTSIDE, wakes_bot=False, purge_after_final=timedelta(days=60),
                               run_max_items=20))

MONEY_TRANSACTION_BOX = IntakeBox(
    box=MONEY_TRANSACTION_TYPE_ID, title="Money transactions",
    consent_line="Records of money movements (payments, transfers, invoices) from this app's source.")

_ABOUT = (
    "The money transactions inbox accepts anything your source knows about a movement of money (a payment, a "
    "transfer, a card charge, an invoice, a receipt, a statement), in your source's own shape: there are no fields to "
    "fill and no format to convert to. Each envelope is read once and recorded for the user's assistant, which is told "
    "when a file was sent before, so send what you have and do not check whether it was sent before."
)

MONEY_TRANSACTION_INTAKE = InboxIntakeSpec(
    box=MONEY_TRANSACTION_BOX, caps=MONEY_TRANSACTION_CAPS, about=_ABOUT,
    accepted=(AttachmentKind.TEXT, AttachmentKind.PDF, AttachmentKind.JPEG, AttachmentKind.PNG, AttachmentKind.HEIC,
              AttachmentKind.XLSX, AttachmentKind.XLS),
    bearer_keys=True,      # a bank feed or a forwarding shortcut sends with an inbox key; the box never wakes the bot
    recommended=(
        RecommendedFormat("the envelope's text, for a single operation",
                          "it is read exactly as your source wrote it, with no recognition step"),
        RecommendedFormat("a Markdown (.md) or CSV attachment, for several operations or a statement",
                          "it is read exactly as your source wrote it, with no recognition step, and the rows and "
                          f"columns keep their structure; a text over {ATTACHMENT_TEXT_MAX:,} characters is cut, so "
                          "split a long statement across several envelopes"),
        RecommendedFormat("a PDF or an image (JPEG, PNG, HEIC), only when your source has nothing else, such as a "
                          "receipt or a screenshot",
                          "it needs recognition before it can be read, which is slower and less exact"),
    ))
