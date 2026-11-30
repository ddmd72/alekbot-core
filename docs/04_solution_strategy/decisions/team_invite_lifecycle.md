# Team invite lifecycle: checked at creation, revoked by deletion, kept seven days

Human docs: docs/05_building_blocks/identity_and_access/README.md, docs/05_building_blocks/user_cabinet/README.md

Status: decided 2026-11-30 (owner decided the behaviour).

## Decision

- **Creation checks the address.** `InviteCodeService.generate_team_invite` stores only a plausible, lowercased address
  (`normalise_invitee_email`) that the whitelist already allows, and refuses a second active invite of the same creator
  for it. The whitelist is checked again when the code is redeemed, as before.
- **Revoke deletes.** An unused invite of its creator (same user and account) is deleted in one transaction that reads
  the record the claim reads, so a concurrent claim and revoke serialize and exactly one takes effect; a claimed invite
  is never deleted. Regenerate replaces in one transaction: the same rule removes the old record and the new code for
  the same email and role is stored in the same commit, so a failure never leaves the invitee with neither. It also
  refuses when another active invite for the address exists.
- **The duplicate rule is a read before the write, by decision:** two simultaneous creates for one address may both
  pass; no marker document or lock guards it.
- **The list handle is the doc id** (the keyed digest of the code): it addresses every record, legacy ones included,
  needs no index, and cannot redeem the code.
- **Retention.** A finished invite stays listed for 7 days after its accept or its expiry (`FINISHED_RETENTION`).
  Storage drops it by a TTL policy on `purge_after`: expiry plus the 1-day accept-resume grace plus retention at
  creation, completion plus retention once the accept completes. Records stored before the field carry none and stay.

## Rejected alternatives

- **A `revoked` state kept in the list:** a revoked code has no use, and a kept record is one more state every reader
  must refuse.
- **Adding the invitee to the whitelist at creation:** it would let an account owner widen system access, bypassing the
  administration area's fresh-proof requirement.
- **Sending the invitation by email now:** no mail sender exists for it; the owner shares the code or link.

## Triggers to revisit

- Owners need several open invites for one address (different roles), or an audit trail of revoked invites.
- The system gets an outbound mail channel for invitations.
