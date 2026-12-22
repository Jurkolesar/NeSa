"""Three capabilities: the office session, a technician session, and the voice tool key.

A technician signs in with their roster id and CREW_PASSWORD. That session is not
the office user: it cannot approve, review, or run the chief.
"""

import asyncio
import base64
import os
import re
from secrets import compare_digest

from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from backend.calls import fingerprint
from backend.pipeline import ROOT
from backend.storage import now

# Only the standalone presentation and its bundled media. Never match a
# directory prefix: the same static mount also holds the office application.
SITE_FILES = {
    "/",
    "/index.html",
    "/favicon.ico",
    "/favicon.svg",
    "/apple-touch-icon.png",
    "/assets/elostirion-preview.jpg",
    "/home.css",
    "/home.js",
    "/theme.css",
    "/theme.js",
    "/landscape.js",
    "/worker.html",
    "/phone.js",
    "/phone.css",
    "/assets/inter-latin-ext-wght-normal.woff2",
    "/assets/grid.svg",
    "/assets/corridor.webp",
    "/assets/clouds.webp",
    "/assets/pylons.webp",
    "/assets/wind.webp",
    "/assets/transmission.webp",
    "/assets/inter-latin-wght-normal.woff2",
    "/assets/dispatcher.mp3",
    "/assets/wave.png",
    "/assets/credits.txt",
    "/assets/inter-license.txt",
    "/assets/lucide-license.txt",
    "/samples/CREDITS.txt",
    "/samples/insplad-glass-missing-cap.jpg",
    "/samples/insplad-shackle-rust.jpg",
    "/samples/insplad-grip-bird-nest.jpg",
}

FIELD_GET = re.compile(
    r"/(?:(?:work_order|tower|safety_checklist|weather_alert|weather_forecast|outage_windows|live_watch)/[^/]+|procedure/[^/]+/step/\d+|proposals|technicians)"
)
FIELD_POST = {
    "/dispatch",
    "/book_outage",
    "/reserve_part",
    "/purchase_request",
    "/report_defect",
    "/log_check",
    "/log_step",
    "/log_finding",
    "/handoff",
    "/confirm_fix",
    "/close_work_order",
    "/call_transcript",
    "/calls",
    "/propose_assignment",
    "/manager_assign",
    "/closeup",
    "/live_frame",
}
CREW_GET = re.compile(
    r"^/(?:technician\.html|technician_roster|dashboard|events|call_token|live_watch/[^/]+|photo/[^/]+)$"
)
CREW_ASSET = re.compile(r"^/(?:[\w.-]+\.(?:js|css|svg|woff2|mp3|png|txt|webp)|assets/[\w.-]+)$")


def paid_enabled():
    return bool(os.getenv("XAI_API_KEY", "").strip()) and os.getenv("ELO_ALLOW_PAID") == "1"


def crew_secret():
    """The mock crew password. It must not be the office key."""
    crew = os.getenv("CREW_PASSWORD", "").strip()
    office = os.getenv("OFFICE_API_KEY", "").strip()
    if not crew or not office or crew == office:
        return ""
    return crew


def match_crew(request, scheme, credential):
    secret = crew_secret()
    if scheme.lower() != "basic" or not secret:
        return None
    try:
        decoded = base64.b64decode(credential, validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None
    user, sep, password = decoded.partition(":")
    if not sep or not user or not compare_digest(password, secret):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", user):
        return None
    from backend.field import resources

    state = request.app.state.store.read()
    ids = {item.get("id") for item in resources(state, "technicians")}
    return user if user in ids else None


def roster_member(request, person_id):
    from backend.field import resources

    state = request.app.state.store.read()
    ids = {item.get("id") for item in resources(state, "technicians")}
    return person_id if person_id in ids else None


def worker_allowed(method, path):
    if (method, path) in {
        ("GET", "/events"),
        ("GET", "/call_token"),
        ("POST", "/closeup"),
        ("POST", "/live_frame"),
    }:
        return True
    return method == "GET" and path.startswith("/live_watch/") and path.count("/") == 2


def crew_allowed(method, path):
    if method in {"GET", "HEAD"} and (CREW_GET.fullmatch(path) or CREW_ASSET.fullmatch(path)):
        return True
    return method == "POST" and path in {"/calls", "/live_frame"}


async def authorize(request, call_next):
    if request.method in {"GET", "HEAD"} and request.scope["path"] in SITE_FILES:
        return await call_next(request)

    headers = request.headers
    path = request.url.path
    field = (request.method == "GET" and FIELD_GET.fullmatch(path)) or (
        request.method == "POST" and path in FIELD_POST
    )
    if (request.method not in {"GET", "HEAD", "OPTIONS"} or field) and headers.get(
        "sec-fetch-site"
    ) not in {None, "same-origin", "none"}:
        return JSONResponse({"detail": "Cross-site operation refused"}, 403)
    office = os.getenv("OFFICE_API_KEY", "").strip()
    token = os.getenv("FIELD_API_KEY", "").strip()
    if (token and token == office) or (
        os.getenv("VERCEL") and not (office and token and os.getenv("DATABASE_URL"))
    ):
        return JSONResponse({"detail": "Server access or shared storage is not configured"}, 503)
    auth = headers.get("authorization", "")
    scheme, _, credential = auth.partition(" ")
    request.state.simulated = False
    request.state.field_view = False
    request.state.worker = None
    request.state.field = False
    request.state.technician = None
    if field and headers.get("x-demo-call") == "1" and not request.app.state.store.demo:
        return JSONResponse({"detail": "Simulation is disabled in this workspace"}, 403)
    if scheme.lower() == "worker":
        if not worker_allowed(request.method, path):
            return JSONResponse({"detail": "Invitation does not grant this action"}, 403)
        state = await asyncio.to_thread(request.app.state.store.read)
        digest = fingerprint(credential)
        for person, grant in state.get("worker_access", {}).items():
            if grant["expires_at"] > now() and compare_digest(grant["digest"], digest):
                request.state.worker = person
                request.state.worker_grant = grant
                break
        if not request.state.worker:
            return JSONResponse({"detail": "Invalid or expired invitation"}, 401)
    elif scheme.lower() == "bearer":
        if not token or not compare_digest(credential.encode(), token.encode()):
            return JSONResponse({"detail": "Invalid field credentials"}, 401)
        request.state.field_view = request.method == "GET" and path == "/dashboard"
        request.state.field = True
        if not field and not request.state.field_view:
            return JSONResponse({"detail": "Office only"}, 403)
    else:
        local_demo = (
            not office
            and not token
            and not auth
            and not os.getenv("VERCEL")
            and request.client
            and request.client.host in {"127.0.0.1", "::1", "testclient"}
            and request.url.hostname in {"localhost", "127.0.0.1", "::1", "testserver"}
            and not any(
                key in headers for key in ("forwarded", "x-forwarded-for", "x-forwarded-host")
            )
        )
        user = os.getenv("OFFICE_USER", "").strip() or "office"
        expected = base64.b64encode(f"{user}:{office}".encode())
        office_ok = bool(
            office and scheme.lower() == "basic" and compare_digest(credential.encode(), expected)
        )
        view_as = headers.get("x-view-as", request.query_params.get("as"))
        if (office_ok or local_demo) and view_as is not None:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", view_as) or not await asyncio.to_thread(
                roster_member, request, view_as
            ):
                if path == "/technician.html" and "x-view-as" not in headers and request.method in {"GET", "HEAD"}:
                    return RedirectResponse("/technician.html", headers={"Cache-Control": "private, no-store"})
                return JSONResponse({"detail": "Unknown technician"}, 404)
            request.state.technician = view_as
        if not local_demo and not office_ok:
            person = await asyncio.to_thread(match_crew, request, scheme, credential)
            if person:
                request.state.technician = person
            else:
                challenge = {
                    "WWW-Authenticate": 'Basic realm="Elostirion office"',
                    "Cache-Control": "private, no-store",
                }
                if path in {"/office.html", "/technician.html"} and "text/html" in headers.get("accept", ""):
                    return FileResponse(
                        ROOT / "web/sign-in.html", status_code=401, headers=challenge
                    )
                return JSONResponse(
                    {"detail": "Authentication required"},
                    401,
                    headers=challenge,
                )
        if request.state.technician:
            if view_as is not None and view_as != request.state.technician:
                return JSONResponse({"detail": "Technician session cannot change identity"}, 403)
            if path == "/office.html" and request.method in {"GET", "HEAD"}:
                target = "/technician.html"
                if office_ok or local_demo:
                    target += f"?as={request.state.technician}"
                return RedirectResponse(target, headers={"Cache-Control": "private, no-store"})
            if not crew_allowed(request.method, path):
                return JSONResponse({"detail": "Technician session cannot do that"}, 403)
        elif field and headers.get("x-demo-call") == "1":
            request.state.simulated = True
        elif (
            field
            and path != "/calls"
            and not path.startswith(("/weather_alert/", "/weather_forecast/"))
        ):
            return JSONResponse({"detail": "Field credentials required"}, 401)
    if path.startswith("/resources/") and request.app.state.store.demo:
        return JSONResponse({"detail": "Demo resources are fixed"}, 409)
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    return response
