"""
Public front door: the landing page at `/`, its share image, the Alek avatar, the `/privacy` and `/terms` pages and `robots.txt`.

`/` used to redirect everyone to the login. A visitor without a session now gets a static page
(it is the GitHub repo's homepage); a signed-in owner still lands in the Cabinet. Nothing here
reads user data, so every route is public on purpose.
"""
import os

from quart import Blueprint, redirect, send_file

from src.web.cabinet_auth import CabinetSessionVerifier

_ROBOTS = "User-agent: *\nAllow: /$\nAllow: /privacy$\nAllow: /terms$\nDisallow: /\n"


def create_landing_blueprint(cabinet_sessions: CabinetSessionVerifier) -> Blueprint:
    bp = Blueprint("landing", __name__)
    static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

    async def _page(name: str):
        response = await send_file(os.path.join(static_dir, name), mimetype="text/html")
        response.headers["Cache-Control"] = "no-cache"
        return response

    @bp.route("/", methods=["GET"])
    async def root():
        # A live device session goes to the Cabinet. Without one (none, expired, forged, revoked: the verifier logs
        # why) the public page shows, and Sign in starts a fresh login.
        if await cabinet_sessions.identify() is not None:
            return redirect("/cabinet")
        response = await send_file(os.path.join(static_dir, "landing.html"), mimetype="text/html")
        # Revalidate on every load: send_file's 12 h max-age would serve a stale page after deploys.
        response.headers["Cache-Control"] = "no-cache"
        return response

    # The legal texts (decisions/consent_records_and_legal_pages.md): public, so the consent sheets and the sign-in can link them.
    @bp.route("/privacy", methods=["GET"])
    async def privacy():
        return await _page("privacy.html")

    @bp.route("/terms", methods=["GET"])
    async def terms():
        return await _page("terms.html")

    @bp.route("/og.png", methods=["GET"])
    async def og_image():
        return await send_file(os.path.join(static_dir, "og.png"), mimetype="image/png")

    # The brand avatar: the landing hero, nav mark and favicon (the main app has no static folder).
    @bp.route("/alek.jpg", methods=["GET"])
    async def avatar():
        return await send_file(os.path.join(static_dir, "alek.jpg"), mimetype="image/jpeg")

    # `Allow: /$` is the exact-root match (Google and Bing honour `$`); everything else stays closed.
    @bp.route("/robots.txt", methods=["GET"])
    async def robots():
        return _ROBOTS, 200, {"Content-Type": "text/plain"}

    return bp
