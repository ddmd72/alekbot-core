"""The owner inbox intake's shared pieces (`domain/owner_inbox_intake.py`): the liberal reading of the records a call
sent and the caps' own rule."""
import json

import pytest

from src.domain.attachment_kind import AttachmentKind
from src.domain.money_transaction import MONEY_TRANSACTION_INTAKE
from src.domain.owner_inbox_intake import (
    InboxIntakeSpec,
    IntakeAnswer,
    IntakeCaps,
    RefusalReason,
    Verdict,
    envelopes_sent,
)

INVOICE = {"source_id": "FA-0137", "occurred_at": "2026-09-15", "text": "FA-0137 249,00 EUR"}


@pytest.mark.parametrize("raw,expected", [
    ([INVOICE, INVOICE], (INVOICE, INVOICE)),
    (INVOICE, (INVOICE,)),
    (json.dumps([INVOICE]), (INVOICE,)),
    (json.dumps(INVOICE), (INVOICE,)),
    ("FA-0137 249,00 EUR", ("FA-0137 249,00 EUR",)),
    ("  ", ()),
    (None, ()),
    ([], ()),
])
def test_whatever_was_sent_is_read_as_records(raw, expected):
    assert envelopes_sent(raw).envelopes == expected


@pytest.mark.parametrize("caps", [(0, 10, 20), (5, 10, 10), (5, 10, 9)])
def test_every_cap_is_positive_and_the_box_cap_exceeds_the_connection_cap(caps):
    with pytest.raises(ValueError):
        IntakeCaps(*caps)



def test_a_refusal_carries_a_reason_and_nothing_else_does():
    assert Verdict.refused(RefusalReason.EMPTY).reason is RefusalReason.EMPTY
    with pytest.raises(ValueError):
        Verdict(IntakeAnswer.REFUSED)
    with pytest.raises(ValueError):
        Verdict(IntakeAnswer.ACCEPTED, RefusalReason.EMPTY)


@pytest.mark.parametrize("accepted", [(), (AttachmentKind.PDF, AttachmentKind.PDF)])
def test_a_box_accepts_at_least_one_kind_each_once(accepted):
    with pytest.raises(ValueError):
        InboxIntakeSpec(box=MONEY_TRANSACTION_INTAKE.box, caps=MONEY_TRANSACTION_INTAKE.caps, about="",
                        accepted=accepted, recommended=())


def test_a_box_that_admits_inbox_keys_must_not_wake_the_bot():
    # reviewer edit, inbox secretary: the owner rule is unchanged, its flag is (design E.1): `store_only` became
    # `wakes_bot`, declared by every type, and a box that admits inbox keys must not wake the bot
    from dataclasses import replace

    from src.domain.owner_inbox_policy import InboxInvariants, InboxTypePolicy, Provenance
    from src.domain.money_transaction import MONEY_TRANSACTION_POLICY
    keyed = replace(MONEY_TRANSACTION_INTAKE, bearer_keys=True)
    sorted_outward = InboxTypePolicy(settings=MONEY_TRANSACTION_POLICY.settings,
                                     invariants=InboxInvariants(provenance=Provenance.OUTSIDE, wakes_bot=True))
    with pytest.raises(ValueError, match="must not wake the bot"):
        keyed.check_policy(sorted_outward)
    keyed.check_policy(MONEY_TRANSACTION_POLICY)                              # does not wake the bot: admitted
    replace(keyed, bearer_keys=False).check_policy(sorted_outward)            # no keys: no wake rule
    assert InboxIntakeSpec(box=MONEY_TRANSACTION_INTAKE.box, caps=MONEY_TRANSACTION_INTAKE.caps, about="a",
                           accepted=(AttachmentKind.TEXT,), recommended=()).bearer_keys is False   # off by default


def test_every_registered_box_that_admits_keys_does_not_wake_the_bot():
    # reviewer edit, inbox secretary: `store_only` became `wakes_bot` (design E.1); the rule over the registry holds
    from src.composition.owner_inbox_types import OWNER_INBOX_TYPES, intake_specs
    keyed = {box for box, spec in intake_specs().items() if spec.bearer_keys}
    assert keyed                                                              # the walk is not vacuous
    policies = {r.type_id: r.policy for r in OWNER_INBOX_TYPES}
    assert [box for box in keyed if policies[box].invariants.wakes_bot] == []
    assert "memory_inbox" not in keyed and "voice_note" not in keyed
