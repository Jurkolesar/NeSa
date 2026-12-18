"""Wind watchdog for the field call.

While a repair is in progress, this checks the office weather route every minute.
Gusts over 50 km/h interrupt Percept-1 and hand the job to the duty engineer.
The model does not have to remember to poll.
"""

import asyncio
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
BASE = os.environ.get("GRIDMIND_API", "http://127.0.0.1:8765").rstrip("/")
HEADERS = {"Authorization": f"Bearer {os.environ.get('FIELD_API_KEY', '')}"}
INTERVAL_S = 60
GUST_LIMIT_KMH = 50


def over_limit(report):
    """Stop on a real alert, gusts above 50, or no forecast (alert null).

    The office API latches a weather stop on true or null, so the call must stop too.
    """
    if not isinstance(report, dict):
        return False
    gusts = report.get("gusts_kmh")
    if isinstance(gusts, (int, float)) and gusts > GUST_LIMIT_KMH:
        return True
    return report.get("alert") is not False


class Watch:
    def __init__(self):
        self.tower_id = None
        self.work_order_id = None
        self.in_repair = False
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

    async def run(self, percept):
        while not self._stop.is_set():
            if not self.in_repair:
                self._wake.clear()
                await self._wake.wait()
                continue
            await self._check(percept)
            if self._stop.is_set():
                return
            try:
                await asyncio.wait_for(self._stop.wait(), INTERVAL_S)
            except TimeoutError:
                pass

    async def _check(self, percept):
        tower_id = self.tower_id
        work_order_id = self.work_order_id
        if not self.in_repair or not tower_id:
            return
        try:
            async with httpx.AsyncClient(base_url=BASE, timeout=20, headers=HEADERS) as client:
                response = await client.get(f"/weather_alert/{tower_id}")
                response.raise_for_status()
                report = response.json()
        except (httpx.HTTPError, ValueError):
            return
        if not self.in_repair or not over_limit(report):
            return
        self.end()
        gusts = report.get("gusts_kmh")
        reason = report.get("reason") or (
            "No live wind forecast" if report.get("alert") is None else "Forecast gusts exceed 50 km/h"
        )
        if work_order_id:
            try:
                async with httpx.AsyncClient(base_url=BASE, timeout=20, headers=HEADERS) as client:
                    await client.post(
                        "/handoff",
                        json={
                            "work_order_id": work_order_id,
                            "who": "Duty engineer",
                            "reason": reason,
                        },
                    )
            except httpx.HTTPError:
                pass
        gust_line = f" Gusts are {gusts} kilometres per hour." if isinstance(gusts, (int, float)) else ""
        await percept.interrupt()
        await percept.generate_reply(
            instructions=(
                "Stop the repair immediately. A wind watchdog, not the technician, just measured the forecast. "
                f"{reason}.{gust_line} Tell them in one short sentence to secure what is open and descend now. "
                "Say the job is handed to the duty engineer. Do not ask them to keep working. "
                "Do not call confirm_fix or close_work_order. Then call call_transcript with the weather stop."
            )
        )


watch = Watch()
