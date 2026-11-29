"""Public landing at `/`: static page without a session, Cabinet redirect with one."""
import pytest
from quart import Quart

from src.web.cabinet_auth import ACCESS_COOKIE
from src.web.landing_app import create_landing_blueprint
from tests.support.cabinet_session_kit import CabinetSessionKit
from tests.unit.web.cabinet_source import cabinet_source


_KIT = CabinetSessionKit()


def _app():
    app = Quart(__name__)
    app.register_blueprint(create_landing_blueprint(_KIT.verifier))
    return app


@pytest.mark.asyncio
async def test_root_without_session_serves_the_landing_page_not_the_login():
    resp = await _app().test_client().get("/")

    assert resp.status_code == 200
    assert resp.mimetype == "text/html"
    body = (await resp.get_data()).decode()
    assert "Alek-Core" in body
    assert 'href="/auth/login"' in body
    assert resp.headers["Cache-Control"] == "no-cache"


@pytest.mark.asyncio
async def test_root_with_valid_login_cookie_redirects_to_cabinet():
    client = _app().test_client()
    _KIT.set_cookies(client, _KIT.sign_in_now("user-1", "acc-1"), refresh=False)

    resp = await client.get("/")

    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/cabinet")


@pytest.mark.asyncio
async def test_root_with_invalid_cookie_shows_the_landing_page():
    client = _app().test_client()
    client.set_cookie("localhost", ACCESS_COOKIE, "expired")

    resp = await client.get("/")

    assert resp.status_code == 200
    assert "Alek-Core" in (await resp.get_data()).decode()


@pytest.mark.asyncio
async def test_share_image_is_a_public_png():
    resp = await _app().test_client().get("/og.png")

    assert resp.status_code == 200
    assert resp.mimetype == "image/png"
    assert (await resp.get_data())[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.asyncio
async def test_avatar_is_a_public_jpeg():
    resp = await _app().test_client().get("/alek.jpg")

    assert resp.status_code == 200
    assert resp.mimetype == "image/jpeg"
    assert (await resp.get_data())[:3] == b"\xff\xd8\xff"


def test_every_root_relative_asset_on_the_page_is_served_by_the_blueprint():
    import re
    from pathlib import Path
    html = Path("src/web/static/landing.html").read_text()
    rules = {r.rule for r in _app().url_map.iter_rules()}

    assets = set(re.findall(r'(?:src|href)="(/[^"#]+\.(?:png|jpg|webp|svg|ico))"', html))

    assert assets, "the page references no root-relative image"
    assert assets <= rules, f"not served: {sorted(assets - rules)}"


@pytest.mark.asyncio
async def test_robots_opens_only_the_root():
    resp = await _app().test_client().get("/robots.txt")

    text = (await resp.get_data()).decode()
    assert "Allow: /$" in text
    assert "Disallow: /\n" in text


def test_landing_page_has_no_placeholders_or_external_assets():
    from pathlib import Path
    html = Path("src/web/static/landing.html").read_text()

    assert "data-todo" not in html and 'href="#"' not in html
    assert "<script src" not in html and "fonts.googleapis" not in html


def test_every_external_link_opens_in_a_new_tab():
    import re
    from pathlib import Path
    html = Path("src/web/static/landing.html").read_text()
    anchors = re.findall(r"<a [^>]*href=\"https://[^>]*>", html)

    assert anchors
    assert all('target="_blank"' in a and "noopener" in a for a in anchors)


def test_cabinet_logout_lands_on_the_public_page_not_the_login():
    js = cabinet_source()
    body = js[js.index("async function logout()"):]
    body = body[:body.index("</script>")]

    assert 'window.location.href = "/";' in body


@pytest.mark.asyncio
@pytest.mark.parametrize("path, heading", [("/privacy", "Privacy Policy"), ("/terms", "Terms of Use")])
async def test_the_legal_pages_are_public_and_never_cached(path, heading):
    resp = await _app().test_client().get(path)

    assert resp.status_code == 200
    assert resp.mimetype == "text/html"
    assert resp.headers["Cache-Control"] == "no-cache"
    body = (await resp.get_data()).decode()
    assert f"<h1>{heading}</h1>" in body
    assert "2026-12-01" in body


@pytest.mark.asyncio
async def test_the_privacy_page_says_who_we_are_the_contact_and_the_limited_use_policy():
    body = (await (await _app().test_client().get("/privacy")).get_data()).decode()
    assert "1. Who we are" in body and "privacy@alekbot.app" in body
    assert "https://developers.google.com/terms/api-services-user-data-policy" in body
    for name in ("Microsoft", "Slack", "Telegram", "Firebase Authentication", "Geocoding"):
        assert name in body


@pytest.mark.asyncio
async def test_robots_also_opens_the_two_legal_pages():
    text = (await (await _app().test_client().get("/robots.txt")).get_data()).decode()
    assert "Allow: /privacy$" in text and "Allow: /terms$" in text


@pytest.mark.parametrize("page", ["landing.html", "sign_in.html"])
def test_the_landing_footer_and_the_sign_in_page_link_the_legal_pages(page):
    from tests.unit.web.cabinet_source import STATIC
    html = (STATIC / page).read_text(encoding="utf-8")
    assert 'href="/privacy"' in html and 'href="/terms"' in html
