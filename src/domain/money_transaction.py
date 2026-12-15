"""The `money_transaction` box of the owner inbox: anything a source knows about a movement of money, in the source's
own shape.

Sources describe money differently (a bank feed, a card notice, a statement, a shop's invoice or receipt, a screenshot),
so the box sets no record format: it takes envelopes (`inbox_envelope.py`) whose text and attachments are the source's
own, and the assistant sorts them later with the owner, duplicates included. It accepts, by content, PDF, JPEG, PNG,
HEIC, plain text (CSV and Markdown included), XLSX and XLS; it RECOMMENDS text, because the assistant reads text
directly and exactly, while a PDF or an image needs recognition (`MONEY_TRANSACTION_INTAKE.recommended`).

Programs send into it with an inbox key as well as through an OAuth grant (`bearer_keys`), which the owner allows
only for a box that stores only. The box stores only: the skill that sorts these items with the owner comes later, so its schedule is `on_demand` and it
is `store_only` (never offered in `$inbox`, never handed on by a run); its items are listed in the Cabinet's inbox and
expire after 30 days, no later than the media bucket deletes their files. They
are outside data (`Provenance.OUTSIDE`): a source's text is never the owner's words. Pure: no I/O.
"""
from .attachment_kind import AttachmentKind
from .owner_inbox_intake import IntakeBox, IntakeCaps, InboxIntakeSpec, RecommendedFormat
from .owner_inbox_policy import InboxInvariants, InboxSchedule, InboxSettings, InboxTypePolicy, Provenance

MONEY_TRANSACTION_TYPE_ID = "money_transaction"

MONEY_TRANSACTION_CAPS = IntakeCaps(per_call=25, per_connection_per_day=500, per_box_per_day=2000)

# A box that keeps files never outlives the media bucket's age rule (every object deleted after 30 days,
# `adapters/gcs_media_adapter.py`): an item kept longer would name files that are gone.
MONEY_TRANSACTION_POLICY = InboxTypePolicy(
    settings=InboxSettings(schedule=InboxSchedule.ON_DEMAND, expire_days=30),
    invariants=InboxInvariants(provenance=Provenance.OUTSIDE, store_only=True))

MONEY_TRANSACTION_BOX = IntakeBox(
    box=MONEY_TRANSACTION_TYPE_ID, title="Money transactions",
    consent_line="Records of money movements (payments, transfers, invoices) from this app's source.")

_ABOUT = (
    "The money transactions inbox accepts anything your source knows about a movement of money (a payment, a "
    "transfer, a card charge, an invoice, a receipt, a statement), in your source's own shape: there are no fields to "
    "fill and no format to convert to. The user's assistant sorts what arrives later, with the user, and recognises "
    "duplicates itself, so send what you have and do not check whether it was sent before."
)

MONEY_TRANSACTION_INTAKE = InboxIntakeSpec(
    box=MONEY_TRANSACTION_BOX, caps=MONEY_TRANSACTION_CAPS, about=_ABOUT,
    accepted=(AttachmentKind.TEXT, AttachmentKind.PDF, AttachmentKind.JPEG, AttachmentKind.PNG, AttachmentKind.HEIC,
              AttachmentKind.XLSX, AttachmentKind.XLS),
    bearer_keys=True,      # a bank feed or a forwarding Shortcut sends with an inbox key; the box is store_only
    recommended=(
        RecommendedFormat("the envelope's text, for a single operation",
                          "the assistant reads it directly, exactly as your source wrote it"),
        RecommendedFormat("a Markdown (.md) or CSV attachment, for several operations or a statement",
                          "the assistant reads text directly, and the rows and columns keep their structure"),
        RecommendedFormat("a PDF or an image (JPEG, PNG, HEIC), only when your source has nothing else, such as a "
                          "receipt or a screenshot",
                          "it needs recognition before the assistant can read it, which is slower and less exact"),
    ))
