"""Cabinet account-level write routes through the Quart client on stores that evaluate (P19): the platform links, the
invite codes and the team join.

Each write is read back through the store; the caller is always the token's user (never a body field); a refusal leaves
the stored documents unchanged, and a positive control keeps a route that refuses everyone from passing.
"""
import pytest

from src.web.cabinet_auth import ACCESS_COOKIE
from tests.support.firestore_eval import eval_transactions
from tests.support.redelivery_world import Rendezvous, require
from tests.unit.web.cabinet_routes_world import ALEX, CLARA, CabinetWorld, race


@pytest.fixture(autouse=True)
def _transactions():
    with eval_transactions():
        yield


@pytest.fixture
async def world():
    w = CabinetWorld()
    await w.seed(ALEX)
    await w.seed(CLARA)
    return w


def _identities(w: CabinetWorld, user_id: str) -> dict:
    return w.user_doc(user_id)["platform_identities"]


# --------------------------------------------------------------------------- /api/user/link-platform

class TestLinkPlatform:
    async def test_the_callers_slack_id_is_stored_on_the_callers_user(self, world):
        resp = await world.client.post("/api/user/link-platform", headers=world.token(ALEX),
                                       json={"platform": "slack", "platform_user_id": "U0ALEX01"})
        assert resp.status_code == 200
        assert _identities(world, "usr-1") == {"slack": "U0ALEX01"}
        assert _identities(world, "usr-2") == {}

    async def test_an_id_held_by_another_user_is_409_and_neither_user_changes(self, world):
        await world.client.post("/api/user/link-platform", headers=world.token(CLARA),
                                json={"platform": "slack", "platform_user_id": "U0CLARA1"})
        before = {u: dict(world.user_doc(u)) for u in ("usr-1", "usr-2")}
        resp = await world.client.post("/api/user/link-platform", headers=world.token(ALEX),
                                       json={"platform": "slack", "platform_user_id": "U0CLARA1"})
        assert resp.status_code == 409
        assert {u: world.user_doc(u) for u in ("usr-1", "usr-2")} == before

    @pytest.mark.parametrize("body", [{}, {"platform": "slack"}, {"platform_user_id": "U0ALEX01"},
                                      {"platform": "", "platform_user_id": ""}])
    async def test_a_missing_field_is_400_and_nothing_is_written(self, world, body):
        before = dict(world.user_doc("usr-1"))
        resp = await world.client.post("/api/user/link-platform", headers=world.token(ALEX), json=body)
        assert resp.status_code == 400
        assert world.user_doc("usr-1") == before

    async def test_a_token_of_a_user_with_no_record_is_400_and_creates_none(self, world):
        ghost = ("usr-9", "acc-9", "ghost@example.com")
        resp = await world.client.post("/api/user/link-platform", headers=world.token(ghost),
                                       json={"platform": "slack", "platform_user_id": "U0GHOST1"})
        assert resp.status_code == 400
        assert "usr-9" not in world.db.collection("users").docs

    @pytest.mark.parametrize("path", ["/api/user/link-platform", "/api/user/link-telegram", "/api/user/join-team"])
    @pytest.mark.parametrize("data", ["{nope", "[1, 2]", "null"])
    async def test_a_body_that_is_not_a_json_object_is_400(self, world, path, data):
        resp = await world.client.post(path, headers={**world.token(ALEX), "Content-Type": "application/json"}, data=data)
        assert resp.status_code == 400

    @pytest.mark.parametrize("platform", ["telegram", "discord"])
    async def test_only_slack_links_here_other_platforms_are_refused(self, world, platform):
        before = dict(world.user_doc("usr-1"))
        resp = await world.client.post("/api/user/link-platform", headers=world.token(ALEX),
                                       json={"platform": platform, "platform_user_id": "not-numeric"})
        assert resp.status_code == 400
        assert world.user_doc("usr-1") == before

    async def test_slack_still_links(self, world):
        resp = await world.client.post("/api/user/link-platform", headers=world.token(ALEX),
                                       json={"platform": "slack", "platform_user_id": "U0ALEX01"})
        assert resp.status_code == 200
        assert _identities(world, "usr-1") == {"slack": "U0ALEX01"}

    async def test_a_phone_cannot_be_linked_without_the_otp_proof(self, world):
        resp = await world.client.post("/api/user/link-platform", headers=world.token(ALEX),
                                       json={"platform": "phone", "platform_user_id": "+12025550142"})
        assert resp.status_code >= 400
        assert "phone" not in _identities(world, "usr-1")


class TestUnlinkPlatform:
    async def test_the_callers_link_is_removed_and_another_users_stays(self, world):
        for who, ident in ((ALEX, "U0ALEX01"), (CLARA, "U0CLARA1")):
            await world.client.post("/api/user/link-platform", headers=world.token(who),
                                    json={"platform": "slack", "platform_user_id": ident})
        resp = await world.client.delete("/api/user/link-platform?platform=slack", headers=world.token(ALEX))
        assert resp.status_code == 200
        assert _identities(world, "usr-1") == {}
        assert _identities(world, "usr-2") == {"slack": "U0CLARA1"}

    async def test_a_missing_platform_is_400_and_the_links_stay(self, world):
        await world.client.post("/api/user/link-platform", headers=world.token(ALEX),
                                json={"platform": "slack", "platform_user_id": "U0ALEX01"})
        resp = await world.client.delete("/api/user/link-platform", headers=world.token(ALEX))
        assert resp.status_code == 400
        assert _identities(world, "usr-1") == {"slack": "U0ALEX01"}


# --------------------------------------------------------------------------- /api/user/link-telegram

class TestLinkTelegram:
    async def test_a_numeric_id_is_stored_trimmed_on_the_callers_user(self, world):
        resp = await world.client.post("/api/user/link-telegram", headers=world.token(ALEX),
                                       json={"telegram_user_id": " 4242001 "})
        assert resp.status_code == 200
        assert _identities(world, "usr-1") == {"telegram": "4242001"}
        assert _identities(world, "usr-2") == {}

    @pytest.mark.parametrize("body, error", [({}, "required"), ({"telegram_user_id": "@alex"}, "numeric"),
                                             ({"telegram_user_id": "12a4"}, "numeric"), ({"telegram_user_id": "-5"}, "numeric")])
    async def test_a_missing_or_non_numeric_id_is_400_and_nothing_is_written(self, world, body, error):
        before = dict(world.user_doc("usr-1"))
        resp = await world.client.post("/api/user/link-telegram", headers=world.token(ALEX), json=body)
        assert resp.status_code == 400 and error in (await resp.get_json())["error"]
        assert world.user_doc("usr-1") == before

    async def test_an_id_held_by_another_user_is_409_and_neither_user_changes(self, world):
        await world.client.post("/api/user/link-telegram", headers=world.token(CLARA), json={"telegram_user_id": "777"})
        before = {u: dict(world.user_doc(u)) for u in ("usr-1", "usr-2")}
        resp = await world.client.post("/api/user/link-telegram", headers=world.token(ALEX), json={"telegram_user_id": "777"})
        assert resp.status_code == 409
        assert {u: world.user_doc(u) for u in ("usr-1", "usr-2")} == before


async def test_the_platforms_read_shows_only_the_callers_links(world):
    await world.client.post("/api/user/link-telegram", headers=world.token(CLARA), json={"telegram_user_id": "777"})
    await world.client.post("/api/user/link-telegram", headers=world.token(ALEX), json={"telegram_user_id": "555"})
    resp = await world.client.get("/api/user/platforms", headers=world.token(ALEX))
    assert (await resp.get_json())["platforms"] == {"telegram": "555"}


# --------------------------------------------------------------------------- /api/user/invite-codes

class TestInviteCodes:
    async def test_an_owner_creates_a_code_stored_for_the_tokens_account_and_user(self, world):
        await world.allow("clara@example.com")
        resp = await world.client.post("/api/user/invite-codes", headers=world.token(ALEX, role="owner"),
                                       json={"type": "team_invite", "email": "clara@example.com", "role": "VIEWER"})
        body = await resp.get_json()
        assert resp.status_code == 201 and body["code"] and body["type"] == "team_invite"
        (stored,) = world.db.collection("invites").docs.values()
        assert (stored["user_id"], stored["account_id"], stored["role"], stored["type"]) == (
            "usr-1", "acc-1", "VIEWER", "team_invite")
        assert body["code"] not in str(stored)                        # shown once, never stored in the clear

    @pytest.mark.parametrize("role", ["member", "viewer"])
    async def test_a_non_owner_is_403_and_no_code_is_stored(self, world, role):
        resp = await world.client.post("/api/user/invite-codes", headers=world.token(ALEX, role=role),
                                       json={"type": "team_invite", "email": "clara@example.com"})
        assert resp.status_code == 403
        assert world.db.collection("invites").docs == {}

    @pytest.mark.parametrize("body, status", [
        ({"type": "team_invite"}, 400),                                                    # no email
        ({"type": "team_invite", "email": "c@example.com", "role": "ADMIN"}, 400),         # unknown role
        ({"type": "self_link", "email": "c@example.com"}, 400),                            # not creatable here
    ])
    async def test_malformed_input_is_4xx_and_no_code_is_stored(self, world, body, status):
        resp = await world.client.post("/api/user/invite-codes", headers=world.token(ALEX), json=body)
        assert resp.status_code == status
        assert world.db.collection("invites").docs == {}

    async def test_the_list_shows_only_the_callers_codes_and_never_a_code_value(self, world):
        await world.allow("a@example.com", "b@example.com")
        mine = await world.client.post("/api/user/invite-codes", headers=world.token(ALEX),
                                       json={"email": "a@example.com"})
        theirs = await world.client.post("/api/user/invite-codes", headers=world.token(CLARA),
                                         json={"email": "b@example.com"})
        resp = await world.client.get("/api/user/invite-codes", headers=world.token(ALEX))
        invites = (await resp.get_json())["invites"]
        assert [i["hint"] for i in invites] == [(await mine.get_json())["hint"]]
        assert (await theirs.get_json())["hint"] not in [i["hint"] for i in invites]
        assert all("code" not in i for i in invites)


class TestInviteLifecycleRoutes:
    """Refusal codes at creation, the list's rows, revoke and regenerate (decisions/team_invite_lifecycle.md)."""

    async def _create(self, world, email="clara@example.com", who=ALEX, role="owner"):
        return await world.client.post("/api/user/invite-codes", headers=world.token(who, role=role),
                                       json={"email": email, "role": "VIEWER"})

    async def test_create_answers_the_handle_address_and_role(self, world):
        await world.allow("clara@example.com")
        resp = await self._create(world, "  Clara@Example.com ")
        body = await resp.get_json()
        assert resp.status_code == 201
        (doc_id,) = world.db.collection("invites").docs
        assert (body["id"], body["email"], body["role"]) == (doc_id, "clara@example.com", "VIEWER")

    @pytest.mark.parametrize("email, status, error", [
        ("clara@", 400, "invalid_email"), ("clara example.com", 400, "invalid_email"), (None, 400, "invalid_email"),
        ("robin@example.net", 400, "email_not_whitelisted"),
    ])
    async def test_create_refusals_carry_their_code_and_store_nothing(self, world, email, status, error):
        await world.allow("clara@example.com")
        resp = await self._create(world, email)
        assert (resp.status_code, await resp.get_json()) == (status, {"error": error})
        assert world.db.collection("invites").docs == {}
        assert world.db.collection("whitelist").docs["config"]["allowed_emails"] == ["clara@example.com"]

    async def test_a_second_active_invite_for_the_address_is_409(self, world):
        await world.allow("clara@example.com")
        await self._create(world)
        resp = await self._create(world, "CLARA@example.com")
        assert (resp.status_code, await resp.get_json()) == (409, {"error": "invite_exists"})
        assert len(world.db.collection("invites").docs) == 1

    async def test_the_list_row_names_who_and_what_state(self, world):
        await world.allow("clara@example.com")
        created = await (await self._create(world)).get_json()
        resp = await world.client.get("/api/user/invite-codes", headers=world.token(ALEX))
        (row,) = (await resp.get_json())["invites"]
        assert row == {"id": created["id"], "email": "clara@example.com", "role": "VIEWER", "hint": created["hint"],
                       "status": "active", "created_at": row["created_at"], "expires_at": created["expires_at"],
                       "used_at": None}

    async def test_revoke_deletes_the_invite_and_its_code_no_longer_joins(self, world):
        await world.allow("clara@example.com")
        created = await (await self._create(world)).get_json()
        resp = await world.client.delete(f"/api/user/invite-codes/{created['id']}", headers=world.token(ALEX))
        assert resp.status_code == 204
        assert world.db.collection("invites").docs == {}
        join = await world.client.post("/api/user/join-team", headers=world.token(CLARA), json={"code": created["code"]})
        assert join.status_code == 400 and world.user_doc("usr-2")["account_id"] == "acc-2"

    async def test_revoke_of_an_accepted_invite_is_404_and_keeps_it(self, world):
        await world.allow("clara@example.com")
        created = await (await self._create(world)).get_json()
        await world.client.post("/api/user/join-team", headers=world.token(CLARA), json={"code": created["code"]})
        resp = await world.client.delete(f"/api/user/invite-codes/{created['id']}", headers=world.token(ALEX))
        assert resp.status_code == 404
        (stored,) = world.db.collection("invites").docs.values()
        assert stored["used_by_user_id"] == "usr-2"

    @pytest.mark.parametrize("invite_id", ["0" * 64, "not-an-id"])
    async def test_revoke_and_regenerate_of_an_unknown_handle_are_404(self, world, invite_id):
        delete = await world.client.delete(f"/api/user/invite-codes/{invite_id}", headers=world.token(ALEX))
        regen = await world.client.post(f"/api/user/invite-codes/{invite_id}/regenerate", headers=world.token(ALEX))
        assert (delete.status_code, regen.status_code) == (404, 404)

    async def test_another_owners_invite_is_404_to_revoke_and_regenerate_and_is_kept(self, world):
        await world.allow("robin@example.net")
        theirs = await (await self._create(world, "robin@example.net", who=CLARA)).get_json()
        before = {k: dict(v) for k, v in world.db.collection("invites").docs.items()}
        delete = await world.client.delete(f"/api/user/invite-codes/{theirs['id']}", headers=world.token(ALEX))
        regen = await world.client.post(f"/api/user/invite-codes/{theirs['id']}/regenerate", headers=world.token(ALEX))
        assert (delete.status_code, regen.status_code) == (404, 404)
        assert world.db.collection("invites").docs == before

    async def test_regenerate_issues_a_new_code_for_the_same_address_and_role_once(self, world):
        await world.allow("clara@example.com")
        old = await (await self._create(world)).get_json()
        resp = await world.client.post(f"/api/user/invite-codes/{old['id']}/regenerate", headers=world.token(ALEX))
        new = await resp.get_json()
        assert resp.status_code == 201
        assert (new["email"], new["role"], new["type"]) == ("clara@example.com", "VIEWER", "team_invite")
        assert new["code"] != old["code"] and new["id"] != old["id"]
        assert list(world.db.collection("invites").docs) == [new["id"]]
        listed = (await (await world.client.get("/api/user/invite-codes", headers=world.token(ALEX))).get_json())["invites"]
        assert [i["id"] for i in listed] == [new["id"]] and "code" not in listed[0]

    async def test_regenerate_for_an_address_no_longer_allowed_is_refused_and_keeps_the_old(self, world):
        await world.allow("clara@example.com")
        old = await (await self._create(world)).get_json()
        await world.allow("robin@example.net")
        resp = await world.client.post(f"/api/user/invite-codes/{old['id']}/regenerate", headers=world.token(ALEX))
        assert (resp.status_code, await resp.get_json()) == (400, {"error": "email_not_whitelisted"})
        assert list(world.db.collection("invites").docs) == [old["id"]]

    async def test_regenerate_while_another_invite_for_the_address_is_active_is_409(self, world):
        await world.allow("clara@example.com")
        old = await (await self._create(world)).get_json()
        stored = world.db.collection("invites").docs[old["id"]]
        stored["expires_at"] = stored["created_at"]                     # the first invite has expired
        active = await (await self._create(world)).get_json()
        resp = await world.client.post(f"/api/user/invite-codes/{old['id']}/regenerate", headers=world.token(ALEX))
        assert (resp.status_code, await resp.get_json()) == (409, {"error": "invite_exists"})
        assert set(world.db.collection("invites").docs) == {old["id"], active["id"]}

    @pytest.mark.parametrize("role", ["member", "viewer"])
    async def test_a_non_owner_is_403_on_revoke_and_regenerate_and_nothing_changes(self, world, role):
        await world.allow("clara@example.com")
        created = await (await self._create(world)).get_json()
        before = {k: dict(v) for k, v in world.db.collection("invites").docs.items()}
        delete = await world.client.delete(f"/api/user/invite-codes/{created['id']}",
                                           headers=world.token(ALEX, role=role))
        regen = await world.client.post(f"/api/user/invite-codes/{created['id']}/regenerate",
                                        headers=world.token(ALEX, role=role))
        assert (delete.status_code, regen.status_code) == (403, 403)
        assert world.db.collection("invites").docs == before

    async def test_the_new_routes_refuse_an_anonymous_caller(self, world):
        assert (await world.client.delete("/api/user/invite-codes/" + "0" * 64)).status_code == 401
        assert (await world.client.post("/api/user/invite-codes/" + "0" * 64 + "/regenerate")).status_code == 401


# --------------------------------------------------------------------------- /api/user/join-team and /join

async def _invite(world: CabinetWorld, role: str = "MEMBER") -> str:
    resp = await world.client.post("/api/user/invite-codes", headers=world.token(ALEX),
                                   json={"email": "clara@example.com", "role": role})
    return (await resp.get_json())["code"]


class TestJoinTeam:
    async def test_a_whitelisted_user_joins_and_the_code_is_spent(self, world):
        await world.allow("clara@example.com")
        code = await _invite(world, "VIEWER")
        resp = await world.client.post("/api/user/join-team", headers=world.token(CLARA), json={"code": code})
        assert resp.status_code == 200
        assert world.user_doc("usr-2")["account_id"] == "acc-1"
        assert world.db.collection("accounts").docs["acc-1"]["iam_policy"]["usr-2"] == "viewer"
        (stored,) = world.db.collection("invites").docs.values()
        assert stored["used_by_user_id"] == "usr-2"
        again = await world.client.post("/api/user/join-team", headers=world.token(CLARA), json={"code": code})
        assert again.status_code == 400

    async def test_a_user_outside_the_whitelist_is_400_and_nothing_changes(self, world):
        await world.allow("alex@example.com", "clara@example.com")
        code = await _invite(world)
        await world.allow("alex@example.com")                  # the invitee's address leaves the list before the join
        accounts_before = {k: dict(v) for k, v in world.db.collection("accounts").docs.items()}
        resp = await world.client.post("/api/user/join-team", headers=world.token(CLARA), json={"code": code})
        assert resp.status_code == 400
        assert world.user_doc("usr-2")["account_id"] == "acc-2"
        assert world.db.collection("accounts").docs == accounts_before
        (stored,) = world.db.collection("invites").docs.values()
        assert "used_by_user_id" not in stored

    @pytest.mark.parametrize("body", [{}, {"code": ""}, {"code": "NOT-A-CODE"}])
    async def test_a_missing_or_unknown_code_is_400_and_nothing_changes(self, world, body):
        await world.allow("clara@example.com")
        resp = await world.client.post("/api/user/join-team", headers=world.token(CLARA), json=body)
        assert resp.status_code == 400
        assert world.user_doc("usr-2")["account_id"] == "acc-2"

    async def test_the_owner_of_the_account_cannot_join_it_again(self, world):
        await world.allow("alex@example.com", "clara@example.com")
        code = await _invite(world)
        resp = await world.client.post("/api/user/join-team", headers=world.token(ALEX), json={"code": code})
        assert resp.status_code == 400
        (stored,) = world.db.collection("invites").docs.values()
        assert "used_by_user_id" not in stored


class TestJoinKeepsAConcurrentProfileChange:
    async def test_a_join_during_a_timezone_save_keeps_both(self, world):
        """The join writes only the user's `account_id`, so a Cabinet save that read the profile first is kept."""
        await world.allow("alex@example.com")
        invite = await world.client.post("/api/user/invite-codes", headers=world.token(CLARA),
                                         json={"email": "alex@example.com", "role": "MEMBER"})
        code = (await invite.get_json())["code"]
        rv = Rendezvous()
        rv.wrap(world.users, "get_user")
        h = world.token(ALEX)
        joined, saved = await race(
            rv,
            lambda: world.client.post("/api/user/join-team", headers=h, json={"code": code}),
            lambda: world.client.put("/api/user/timezone", headers=h, json={"timezone": "Europe/Lisbon"}))
        require(rv.met and not rv.stalled, "the join and the save read the profile before either wrote it")
        assert (joined.status_code, saved.status_code) == (200, 200)
        stored = world.user_doc("usr-1")
        assert (stored["account_id"], stored["config"]["timezone"]) == ("acc-2", "Europe/Lisbon")


class TestJoinLink:
    async def test_without_a_code_it_is_400(self, world):
        assert (await world.client.get("/join")).status_code == 400

    async def test_an_anonymous_visitor_goes_to_the_sign_in_with_the_code_and_nothing_is_consumed(self, world):
        await world.allow("clara@example.com")
        code = await _invite(world)
        resp = await world.client.get(f"/join?code={code}")
        assert resp.status_code == 302 and resp.headers["Location"].startswith("/auth/login?next=/cabinet&code=")
        (stored,) = world.db.collection("invites").docs.values()
        assert "used_by_user_id" not in stored


class TestJoinConfirmPage:
    async def test_the_invite_stores_the_email_the_owner_named(self, world):
        await world.allow("clara@example.com")
        await _invite(world)
        (stored,) = world.db.collection("invites").docs.values()
        assert stored["email"] == "clara@example.com"

    async def test_a_signed_in_user_gets_the_confirm_page_and_nothing_changes(self, world):
        await world.allow("clara@example.com")
        code = await _invite(world)
        accounts_before = {k: dict(v) for k, v in world.db.collection("accounts").docs.items()}
        world.client.set_cookie("localhost", ACCESS_COOKIE, world.token(CLARA)["Authorization"][7:])
        resp = await world.client.get(f"/join?code={code}")
        assert resp.status_code == 200 and resp.mimetype == "text/html"
        body = (await resp.get_data()).decode()
        assert "/api/user/join-team" in body and code not in body          # the page reads the code from its URL
        assert resp.headers["X-Frame-Options"] == "DENY" and "frame-ancestors 'none'" in resp.headers[
            "Content-Security-Policy"]
        assert (resp.headers["Referrer-Policy"], resp.headers["Cache-Control"]) == ("no-referrer", "no-store")
        assert world.user_doc("usr-2")["account_id"] == "acc-2"
        assert world.db.collection("accounts").docs == accounts_before
        (stored,) = world.db.collection("invites").docs.values()
        assert "used_by_user_id" not in stored

    async def test_the_confirm_pages_post_joins_and_spends_the_code(self, world):
        await world.allow("clara@example.com")
        code = await _invite(world)
        world.client.set_cookie("localhost", ACCESS_COOKIE, world.token(CLARA)["Authorization"][7:])
        assert (await world.client.get(f"/join?code={code}")).status_code == 200
        resp = await world.client.post("/api/user/join-team", json={"code": code})      # the session cookie only
        assert resp.status_code == 200
        assert world.user_doc("usr-2")["account_id"] == "acc-1"
        (stored,) = world.db.collection("invites").docs.values()
        assert stored["used_by_user_id"] == "usr-2"

    async def test_the_code_is_encoded_into_the_sign_in_link(self, world):
        resp = await world.client.get("/join", query_string={"code": "AB&next=/x y"})
        assert resp.status_code == 302
        assert resp.headers["Location"] == "/auth/login?next=/cabinet&code=AB%26next%3D%2Fx+y"

    async def test_an_invite_for_another_email_is_refused_and_nothing_changes(self, world):
        await world.allow("alex@example.com", "clara@example.com", "b@example.com")
        resp = await world.client.post("/api/user/invite-codes", headers=world.token(ALEX),
                                       json={"email": "b@example.com"})
        code = (await resp.get_json())["code"]
        resp = await world.client.post("/api/user/join-team", headers=world.token(CLARA), json={"code": code})
        assert resp.status_code == 400
        assert world.user_doc("usr-2")["account_id"] == "acc-2"
        (stored,) = world.db.collection("invites").docs.values()
        assert "used_by_user_id" not in stored


# --------------------------------------------------------------------------- error bodies

class TestErrorBodiesCarryNoExceptionText:
    async def test_a_refused_join_names_no_email_and_no_reason(self, world):
        await world.allow("alex@example.com", "clara@example.com")
        code = await _invite(world)
        await world.allow("alex@example.com")                  # the invitee's address leaves the list before the join
        resp = await world.client.post("/api/user/join-team", headers=world.token(CLARA), json={"code": code})
        assert resp.status_code == 400
        assert await resp.get_json() == {"error": "This invite cannot be used"}

    @pytest.mark.parametrize("path, body", [
        ("/api/user/link-platform", {"platform": "slack", "platform_user_id": "U0GHOST1"}),
        ("/api/user/link-telegram", {"telegram_user_id": "4242001"}),
    ])
    async def test_a_refused_link_names_no_user(self, world, path, body):
        ghost = ("usr-9", "acc-9", "ghost@example.com")
        resp = await world.client.post(path, headers=world.token(ghost), json=body)
        assert resp.status_code == 400
        assert "usr-9" not in (await resp.get_data()).decode()

    async def test_a_failed_unlink_is_a_generic_500(self, world, monkeypatch):
        async def down(*_args):
            raise RuntimeError("backend down at users/usr-1")

        monkeypatch.setattr(world.users, "remove_platform_id", down)
        resp = await world.client.delete("/api/user/link-platform?platform=slack", headers=world.token(ALEX))
        assert resp.status_code == 500
        assert await resp.get_json() == {"error": "Internal server error"}


class TestJoinInviteForAnotherEmail:
    async def test_the_refusal_is_a_fixed_code_the_page_can_branch_on(self, world):
        await world.allow("clara@example.com", "alex@example.com")
        made = await world.client.post("/api/user/invite-codes", headers=world.token(ALEX),
                                       json={"email": "alex@example.com", "role": "MEMBER"})
        code = (await made.get_json())["code"]
        resp = await world.client.post("/api/user/join-team", headers=world.token(CLARA), json={"code": code})
        assert resp.status_code == 400
        assert await resp.get_json() == {"error": "invite_other_email"}
        assert world.user_doc("usr-2")["account_id"] == "acc-2"
