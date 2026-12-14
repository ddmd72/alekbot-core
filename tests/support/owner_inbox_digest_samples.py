"""A digest to post in the adapter tests of the owner inbox's chat surface (invented transcripts only)."""
from src.domain.messaging import RichContent
from src.domain.owner_inbox_digest import DIGEST_CONTENT_TYPE, DigestEntry, DigestOption, InboxDigest

TRANSCRIPTS = ("Lukas Weber owns the Q3 budget", "roofing felt (10 m²) priced and ordered", "call dad")


def entry(number: int, lines=None, outcome: str = "", item_id: str = "", revision: int = 1) -> DigestEntry:
    return DigestEntry(
        number=number, item_id=item_id or f"item{number}", revision=revision, type_id="voice_note",
        type_name="Voice notes", time_label="08:30", lines=tuple(lines if lines is not None else (TRANSCRIPTS[(number - 1) % 3],)),
        options=() if outcome else (DigestOption(name="accept", label="Accept", accepts=True), DigestOption(name="defer", label="To Cabinet")),
        outcome=outcome)


def digest(count: int = 2, summary: int = 1, **kw) -> InboxDigest:
    fields = dict(header=f"Your inbox: {count} to decide", entries=tuple(entry(n) for n in range(1, count + 1)),
                  summary_lines=tuple(f"{n} new — Kind {n}: review in the Cabinet https://cab" for n in range(1, summary + 1)),
                  more_line="and 3 more in the Cabinet: https://cab", reply_hint="Reply 1 3 or cabinet 2")
    fields.update(kw)
    return InboxDigest(**fields)


def content(value: InboxDigest = None) -> RichContent:
    value = value or digest()
    return RichContent(content_type=DIGEST_CONTENT_TYPE, data=value.to_data(), fallback_text=value.plain_text(3000))
