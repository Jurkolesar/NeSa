"""Transactional single-workspace storage, shared by office and field processes.

Keep a small JSON working set under a row lock, with immutable events, photos
and provider cache entries outside the snapshot. Never hold a lock during IO
to a weather or model provider.
"""

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from backend.pipeline import DATA, SAMPLES, run, work_orders


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Workspace(dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Pre-merge office builds used maps where the Mazed API uses lists.
        for old, new in (("calls", "live_calls"), ("proposals", "assignments")):
            if isinstance(self.get(old), dict):
                self.setdefault(new, {}).update(self.pop(old))

    def emit(self, kind, message, order_id=None):
        self["sequence"] += 1
        event = {
            "id": self["sequence"],
            "timestamp": now(),
            "type": kind,
            "work_order_id": order_id,
            "message": message,
        }
        self["events"].append(event)


class Store:
    def __init__(self, folder=DATA, url=None, *, demo=None):
        self.folder = Path(folder)
        self.url = os.getenv("DATABASE_URL") if url is None else url
        self.demo = workspace_mode() == "demo" if demo is None else demo
        self._ready = False
        self._init_lock = threading.Lock()

    @contextmanager
    def connect(self, write=False):
        if self.url:
            import psycopg

            conn = psycopg.connect(self.url, connect_timeout=8, prepare_threshold=None)
        else:
            if os.getenv("VERCEL"):
                raise RuntimeError("Hosted instances require DATABASE_URL")
            self.folder.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.folder / "office.sqlite3", timeout=15)
        try:
            with conn:
                if write and not self.url:
                    conn.execute("BEGIN IMMEDIATE")

                def query(sql, args=()):
                    # Pre-cutover records mix real photos with invented tower and crew
                    # assignments. Keep that namespace intact, including photos and SSE.
                    if not self.demo:
                        sql = sql.replace("elo_", "elo_live_")
                    return conn.execute(sql.replace("?", "%s") if self.url else sql, args)

                yield query
        finally:
            conn.close()

    def initialize(self):
        if self._ready:
            return
        with self._init_lock:
            if self._ready:
                return
            with self.connect(write=True) as query:
                if self.url:
                    query("SELECT pg_advisory_xact_lock(83431921)")
                query(
                    "CREATE TABLE IF NOT EXISTS elo_state (id INTEGER PRIMARY KEY, body TEXT NOT NULL)"
                )
                query(
                    "CREATE TABLE IF NOT EXISTS elo_events (id BIGINT PRIMARY KEY, body TEXT NOT NULL)"
                )
                query(
                    "CREATE TABLE IF NOT EXISTS elo_assets (key TEXT PRIMARY KEY, content BYTEA NOT NULL)"
                )
                if query("SELECT id FROM elo_state WHERE id=1").fetchone() is None:
                    self.seed(query)
            self._ready = True
        if not self.demo:
            self.drop_unclassified_west_record()

    def drop_unclassified_west_record(self):
        """Remove the unclassified smoke-test tower and give the two placeholder crews their names.

        The live board had tower ``3`` / ``west`` at 45°N, 45°E, photo ``000.png``,
        source ``error``. Grok never classified it. Only that exact record is removed.
        """
        if self.demo:
            return
        finding_id = "F-32b7b434e216459285836da4"
        order_id = "WO-32b7b434e216459285836da4"
        state = self.read()
        row = next((item for item in state.get("findings") or [] if item.get("id") == finding_id), None)
        names = {item.get("id"): item.get("name") for item in state.get("technicians") or []}
        placeholders = names.get("TECH-01") == "Technician 1" or names.get("TECH-02") == "Technician 2"
        smoke = (
            row is not None
            and row.get("tower_id") == "3"
            and row.get("image") == "000.png"
            and row.get("source") == "error"
        )
        leftover = any((event.get("message") or "") == "Tower registered · 3" for event in state.get("events") or [])
        if not smoke and not placeholders and not leftover:
            return
        empty = False
        with self.edit() as state:
            if smoke:
                state["findings"] = [
                    item for item in state.get("findings") or [] if item.get("id") != finding_id
                ]
                state.get("orders", {}).pop(order_id, None)
                state.get("logs", {}).pop(order_id, None)
                state.get("reviews", {}).pop(finding_id, None)
                towers = state.get("towers")
                if isinstance(towers, dict) and (towers.get("3") or {}).get("name") == "west":
                    towers.pop("3", None)
                empty = not state["findings"] and not state["orders"]
                state["events"] = [
                    event
                    for event in state.get("events") or []
                    if not self._smoke_event(event, finding_id, order_id, empty)
                ]
                if empty:
                    state["progress"] = None
                    state["job"] = None
            if smoke or leftover:
                state["events"] = [
                    event
                    for event in state.get("events") or []
                    if (event.get("message") or "") != "Tower registered · 3"
                ]
            for tech in state.get("technicians") or []:
                if tech.get("id") == "TECH-01" and tech.get("name") == "Technician 1":
                    tech["name"] = "Martin Horváth"
                if tech.get("id") == "TECH-02" and tech.get("name") == "Technician 2":
                    tech["name"] = "Eva Nováková"
        if not smoke and not leftover:
            return
        with self.connect(write=True) as query:
            query("DELETE FROM elo_assets WHERE key=?", ("photo:" + finding_id,))
            for event_id, body in query("SELECT id, body FROM elo_events").fetchall():
                text = body.decode() if isinstance(body, bytes) else body
                try:
                    event = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if self._smoke_event(event, finding_id, order_id, empty):
                    query("DELETE FROM elo_events WHERE id=?", (event_id,))

    @staticmethod
    def _smoke_event(event, finding_id, order_id, empty):
        if (event.get("message") or "") == "Tower registered · 3":
            return True
        if event.get("type") == "resource":
            return False
        if event.get("work_order_id") == order_id:
            return True
        message = event.get("message") or ""
        if finding_id in message or order_id in message or "000.png" in message or "birds_nest" in message:
            return True
        return bool(empty and event.get("type") != "incoming_call")

    def seed(self, query):
        if not self.demo:
            state = Workspace(
                operational=True,
                mode="inspection",
                towers={},
                technicians=[],
                stock={},
                outages=[],
                findings=[],
                orders={},
                logs={},
                events=[],
                sequence=0,
                receipts={},
                reviews={},
                progress=None,
                job=None,
            )
            query("INSERT INTO elo_state VALUES (1, ?)", (json.dumps(state),))
            return

        # CLI exports may contain an unrelated inspection or approval history.
        # Only seed a new demo from the attributed, versioned InsPLAD set.
        rows = run(demo=True)
        for row in rows:
            path = SAMPLES / row["image"]
            if path.is_file() and not path.is_symlink():
                self._put(query, "photo:" + row["id"], path.read_bytes())
        state = Workspace(
            findings=rows,
            orders=work_orders(rows),
            logs={},
            events=[],
            sequence=0,
            receipts={},
            reviews={},
            progress=None,
            job=None,
            mode="demo",
        )
        query("INSERT INTO elo_state VALUES (1, ?)", (json.dumps(state),))

    @staticmethod
    def _flush_events(query, state, previous):
        for event in state["events"]:
            if event["id"] > previous:
                query("INSERT INTO elo_events VALUES (?, ?)", (event["id"], json.dumps(event)))
        state["events"] = state["events"][-100:]

    @contextmanager
    def edit(self):
        self.initialize()
        with self.connect(write=True) as query:
            lock = " FOR UPDATE" if self.url else ""
            body = query("SELECT body FROM elo_state WHERE id=1" + lock).fetchone()[0]
            state = Workspace(json.loads(body))
            old = state["sequence"]
            yield state
            self._flush_events(query, state, old)
            query("UPDATE elo_state SET body=? WHERE id=1", (json.dumps(state),))

    def read(self):
        self.initialize()
        with self.connect() as query:
            return Workspace(
                json.loads(query("SELECT body FROM elo_state WHERE id=1").fetchone()[0])
            )

    def after(self, offset):
        self.initialize()
        with self.connect() as query:
            return [
                json.loads(row[0])
                for row in query(
                    "SELECT body FROM elo_events WHERE id>? ORDER BY id LIMIT 100", (offset,)
                )
            ]

    @staticmethod
    def _put(query, key, content):
        query("INSERT INTO elo_assets VALUES (?, ?) ON CONFLICT (key) DO NOTHING", (key, content))

    def put(self, key, content):
        self.initialize()
        with self.connect(write=True) as query:
            self._put(query, key, content)

    def get(self, key):
        self.initialize()
        with self.connect() as query:
            row = query("SELECT content FROM elo_assets WHERE key=?", (key,)).fetchone()
            return bytes(row[0]) if row else None


def workspace_mode():
    """Keep local rehearsals isolated from the hosted operational workspace."""
    default = "operational" if os.getenv("VERCEL") else "demo"
    mode = os.getenv("ELO_WORKSPACE", "").strip().lower() or default
    if mode not in {"demo", "operational"}:
        raise RuntimeError("ELO_WORKSPACE must be demo or operational")
    return mode


store = Store(Path(os.getenv("ELO_DATA_DIR") or DATA), demo=workspace_mode() == "demo")
