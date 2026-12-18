"""Weather watchdog for the field worker.

During a call it reads /weather_forecast and, once per warning, interrupts
the technician and tells them to climb down. Outside a call it asks the
office to record a weather call for each in-progress job. The office does
not open the LiveKit room; this process does, when local LiveKit keys exist.
"""

import asyncio
import json
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
BASE = os.environ.get("GRIDMIND_API", "http://127.0.0.1:8765").rstrip("/")
INTERVAL_S = 60


def auth_headers():
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("FIELD_API_KEY", "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def active_warning(report):
    """A 15–30 minute wind or rain warning, or a missing forecast.

    A missing forecast is not treated as safe. A slot outside that window is ignored.
    """
    if not isinstance(report, dict):
        return None
    warning = report.get("warning")
    if not isinstance(warning, dict):
        return None
    kind = warning.get("kind")
    minutes = warning.get("minutes")
    if kind in {"wind", "rain", "wind_rain"} and isinstance(minutes, (int, float)) and 15 <= minutes <= 30:
        return warning
    if kind == "unavailable":
        return warning
    return None


def warning_signature(warning):
    return "|".join(
        str(warning.get(key)) for key in ("kind", "minutes", "gusts_kmh", "rain_mm", "reason")
    )


def forecast_speech(report):
    current = (report or {}).get("current") or {}
    upcoming = (report or {}).get("next_30_min") or {}
    wind = current.get("wind_kmh")
    gusts = upcoming.get("gusts_kmh")
    rain = upcoming.get("rain_mm")
    if isinstance(wind, (int, float)):
        gust_bit = f"{gusts:g}" if isinstance(gusts, (int, float)) else "unknown"
        rain_bit = f"{rain:g}" if isinstance(rain, (int, float)) else "unknown"
        line = (
            f"Wind now is {wind:g} kilometres per hour. "
            f"In 30 minutes, gusts are {gust_bit} kilometres per hour "
            f"and rain is {rain_bit} millimetres."
        )
    else:
        line = "I do not have a live wind reading."
    warning = active_warning(report)
    if warning:
        reason = warning.get("reason") or "Weather warning"
        line += f" {reason}. Secure what is open and climb down now."
    return line, warning


def descend_instructions(warning):
    reason = (warning or {}).get("reason") or "Weather warning"
    return (
        "Stop the repair. A weather watchdog, not the technician, just read the forecast. "
        f"{reason}. Tell them in one short sentence to secure what is open and climb down now. "
        "Say the job is handed to the duty engineer. Do not ask them to keep working. "
        "Do not call confirm_fix or close_work_order."
    )


class Watch:
    def __init__(self):
        self.tower_id = None
        self.work_order_id = None
        self.in_repair = False
        self.busy = False
        self.weather_only = False
        self.seen = None
        self._wake = asyncio.Event()
        self._stop = asyncio.Event()

    def note_order(self, order):
        if not isinstance(order, dict):
            return
        if order.get("id"):
            self.work_order_id = order["id"]
        if order.get("tower_id"):
            self.tower_id = order["tower_id"]

    def note_tower(self, tower):
        if isinstance(tower, dict) and tower.get("id"):
            self.tower_id = tower["id"]

    def begin(self, work_order_id):
        self.work_order_id = work_order_id or self.work_order_id
        self.in_repair = True
        self._wake.set()

    def end(self):
        self.in_repair = False

    async def stop(self):
        self._stop.set()
        self._wake.set()

    async def run(self, percept, fetch=None):
        while not self._stop.is_set():
            if not self.busy or self.weather_only:
                self._wake.clear()
                await self._wake.wait()
                continue
            await patrol_once(percept, fetch or api_fetch, self)
            if self._stop.is_set():
                return
            try:
                await asyncio.wait_for(self._stop.wait(), INTERVAL_S)
            except TimeoutError:
                pass


watch = Watch()
outbound_stop = asyncio.Event()


async def api_fetch(method, path, body=None):
    async with httpx.AsyncClient(base_url=BASE, timeout=20, headers=auth_headers()) as client:
        response = await client.request(method, path, json=body)
        response.raise_for_status()
        return response.json()


async def patrol_once(percept, fetch, current=None):
    current = watch if current is None else current
    if current.weather_only or not current.busy or not current.tower_id or not current.work_order_id:
        return None
    try:
        report = await fetch("GET", f"/weather_forecast/{current.tower_id}")
    except (httpx.HTTPError, ValueError, TypeError):
        return None
    warning = active_warning(report)
    if not warning:
        return None
    signature = warning_signature(warning)
    if signature == current.seen:
        return None
    current.seen = signature
    reason = warning.get("reason") or "Weather warning"
    try:
        await fetch(
            "POST",
            "/handoff",
            {"work_order_id": current.work_order_id, "who": "Duty engineer", "reason": reason},
        )
    except (httpx.HTTPError, ValueError, TypeError):
        pass
    current.end()
    if percept is not None:
        await percept.interrupt()
        await percept.generate_reply(instructions=descend_instructions(warning))
    return signature


async def outbound_once(fetch):
    """Record a weather call for every in-progress job while nobody is on a call."""
    if watch.busy:
        return []
    try:
        dashboard = await fetch("GET", "/dashboard")
    except (httpx.HTTPError, ValueError, TypeError):
        return []
    made = []
    for order in dashboard.get("orders") or []:
        if not isinstance(order, dict) or order.get("status") != "in_progress":
            continue
        tower_id = order.get("tower_id")
        if not tower_id:
            continue
        try:
            report = await fetch("GET", f"/weather_forecast/{tower_id}")
        except (httpx.HTTPError, ValueError, TypeError):
            continue
        warning = active_warning(report)
        if not warning:
            continue
        body = {
            "kind": "weather",
            "work_order_id": order["id"],
            "reason": warning.get("reason") or "Weather warning",
        }
        if order.get("technician_id"):
            body["person_id"] = order["technician_id"]
        try:
            result = await fetch("POST", "/calls", body)
        except (httpx.HTTPError, ValueError, TypeError):
            continue
        for call in result.get("calls") or []:
            await dispatch_livekit(call)
            made.append(call)
    return made


async def dispatch_livekit(call):
    """Ask LiveKit to put the field agent in a weather room. Missing keys are a no-op."""
    url = os.environ.get("LIVEKIT_URL", "")
    key = os.environ.get("LIVEKIT_API_KEY", "")
    secret = os.environ.get("LIVEKIT_API_SECRET", "")
    if not (url and key and secret):
        return None
    try:
        from livekit import api

        metadata = json.dumps(
            {
                "work_order_id": call.get("work_order_id"),
                "person_id": call.get("person_id"),
                "kind": "weather",
                "reason": call.get("reason") or "Weather warning",
            }
        )
        room = f"weather-{call.get('work_order_id')}"
        client = api.LiveKitAPI(url, key, secret)
        try:
            await client.agent_dispatch.create_dispatch(
                api.CreateAgentDispatchRequest(
                    agent_name="field",
                    room=room,
                    metadata=metadata,
                )
            )
        finally:
            await client.aclose()
        return room
    except Exception:
        return None


async def outbound_loop(stop_event, fetch=None):
    while not stop_event.is_set():
        try:
            await outbound_once(fetch or api_fetch)
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop_event.wait(), INTERVAL_S)
        except TimeoutError:
            pass


def attach(server):
    @server.on("worker_started")
    def _started(*_args):
        asyncio.get_running_loop().create_task(outbound_loop(outbound_stop))
