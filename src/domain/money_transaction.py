"""The `money_transaction` box of the owner inbox: any record about a movement of money, from any source.

Sources describe money differently (a bank feed, a card notice, a shop's invoice), so a record keeps the source's own
description whole (`text`) and, when the source has them, a few structured fields. The box stores only: the skill that
sorts these records with the owner comes later, so its schedule is `on_demand` and it is `store_only` (never offered in
`$inbox`, never handed on by a run); its records are listed in the Cabinet's inbox. They are outside data
(`Provenance.OUTSIDE`): a source's text is never the owner's words.

A record (`parse_money_record`): `source_id` (required, the source's own id), `occurred_at` (required, ISO 8601; a time
without a zone is read as UTC), `text` (required), optional `amount` (a decimal string), `currency` (ISO 4217 code),
`account` (a masked label: at most `ACCOUNT_DIGITS_MAX` digits), `counterparty`, `description`. A field over its size,
a missing required field or a field outside its format refuses the whole record (`RecordRefused`); fields beyond these
are ignored and not stored. Pure: no I/O.
"""
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Mapping, Optional

from .owner_inbox_intake import IntakeBox, IntakeCaps, IntakeRecord, InboxIntakeSpec, RecordRefused, record_body_hash
from .owner_inbox_policy import InboxInvariants, InboxSchedule, InboxSettings, InboxTypePolicy, Provenance

MONEY_TRANSACTION_TYPE_ID = "money_transaction"

SOURCE_ID_MAX = 200
TEXT_MAX = 4000
AMOUNT_MAX = 40
ACCOUNT_MAX = 64
ACCOUNT_DIGITS_MAX = 4          # a masked label shows at most the last four digits
COUNTERPARTY_MAX = 200
DESCRIPTION_MAX = 1000
RECORD_MAX_CHARS = 16_000       # the record as sent, serialized: a bound on the work before any field is read

MONEY_TRANSACTION_CAPS = IntakeCaps(per_call=25, per_connection_per_day=500, per_box_per_day=2000)

MONEY_TRANSACTION_POLICY = InboxTypePolicy(
    settings=InboxSettings(schedule=InboxSchedule.ON_DEMAND, expire_days=90),
    invariants=InboxInvariants(provenance=Provenance.OUTSIDE, store_only=True))

_CURRENCY = re.compile(r"^[A-Z]{3}$")
_OPTIONAL_TEXTS = (("account", ACCOUNT_MAX), ("counterparty", COUNTERPARTY_MAX), ("description", DESCRIPTION_MAX))

_FORMAT_TEXT = (
    "A money transactions inbox keeps records about a movement of money, from any source: a bank, a card, a shop, an "
    "invoice. Sources describe money differently, so a record carries the source's own description whole and, when the "
    "source has them, a few structured fields; the user's assistant sorts the records later. Each record is an object "
    f"with: source_id (required: your own stable id of this record, at most {SOURCE_ID_MAX} characters); occurred_at "
    "(required: when the money moved, an ISO 8601 date or date and time; without a zone it is read as UTC); text "
    f"(required: the record as your source describes it, at most {TEXT_MAX} characters); and, only when your source "
    "has them: amount (a decimal number written as a string, with a dot before the decimals), currency (its ISO 4217 "
    f"code), account (a masked label of the account or card, with at most {ACCOUNT_DIGITS_MAX} digits: never a full "
    f"number), counterparty (who paid or was paid, at most {COUNTERPARTY_MAX} characters) and description (the "
    f"source's short description, at most {DESCRIPTION_MAX} characters). Fields beyond these are ignored. A record with "
    "a required field missing, a field over its size or a field outside its format is refused whole."
)

MONEY_TRANSACTION_BOX = IntakeBox(
    box=MONEY_TRANSACTION_TYPE_ID, title="Money transactions",
    consent_line="Records of money movements (payments, transfers, invoices) from this app's source.")


def _optional(raw: Mapping[str, Any], name: str, limit: int) -> Optional[str]:
    """The field as stripped text (a number is taken as its text), None when absent or empty; refused when it is not
    text or is over `limit`."""
    value = raw.get(name)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        raise RecordRefused(f"{name}_not_text")
    value = value.strip()
    if len(value) > limit:
        raise RecordRefused(f"{name}_too_long")
    return value


def _required(raw: Mapping[str, Any], name: str, limit: int) -> str:
    value = _optional(raw, name, limit)
    if value is None:
        raise RecordRefused(f"{name}_missing")
    return value


def _occurred_at(text: str) -> datetime:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise RecordRefused("occurred_at_format") from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _amount(text: str) -> str:
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise RecordRefused("amount_format") from None
    if not amount.is_finite():
        raise RecordRefused("amount_format")
    return str(amount)


def parse_money_record(raw: Any) -> IntakeRecord:
    """One record as sent into the box's record; `RecordRefused` (a fixed reason code) when it is not one."""
    if not isinstance(raw, Mapping):
        raise RecordRefused("not_an_object")
    try:
        size = len(json.dumps(raw, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        raise RecordRefused("not_serializable") from None
    if size > RECORD_MAX_CHARS:
        raise RecordRefused("too_large")
    source_id = _required(raw, "source_id", SOURCE_ID_MAX)
    occurred_at = _occurred_at(_required(raw, "occurred_at", 64))
    text = _required(raw, "text", TEXT_MAX)
    payload: Dict[str, Any] = {"source_id": source_id, "occurred_at": occurred_at.isoformat(), "text": text}
    amount = _optional(raw, "amount", AMOUNT_MAX)
    if amount is not None:
        payload["amount"] = _amount(amount)
    currency = _optional(raw, "currency", 3)
    if currency is not None:
        if not _CURRENCY.match(currency.upper()):
            raise RecordRefused("currency_format")
        payload["currency"] = currency.upper()
    for name, limit in _OPTIONAL_TEXTS:
        value = _optional(raw, name, limit)
        if value is not None:
            payload[name] = value
    if sum(ch.isdigit() for ch in payload.get("account", "")) > ACCOUNT_DIGITS_MAX:
        raise RecordRefused("account_not_masked")
    return IntakeRecord(source_id=source_id, occurred_at=occurred_at, payload=payload,
                        body_hash=record_body_hash(payload))


def money_record_lines(payload: Mapping[str, Any]) -> List[str]:
    """A stored record as the Cabinet shows it: plain text lines, shown literally. Unknown keys are not shown."""
    lines = [f"{payload.get('occurred_at', '')}"]
    amount = " ".join(str(payload[k]) for k in ("amount", "currency") if payload.get(k))
    if amount:
        lines.append(amount)
    for key in ("counterparty", "description", "account"):
        if payload.get(key):
            lines.append(str(payload[key]))
    lines.append(str(payload.get("text", "")))
    if payload.get("client_name"):
        lines.append(f"from: {payload['client_name']}")
    return lines


MONEY_TRANSACTION_INTAKE = InboxIntakeSpec(box=MONEY_TRANSACTION_BOX, caps=MONEY_TRANSACTION_CAPS,
                                           format_text=_FORMAT_TEXT, parse=parse_money_record)
