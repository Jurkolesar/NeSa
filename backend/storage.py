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
    def __init__(self, folder=DATA, url=None, *, demo=False):
        self.folder = Path(folder)
        self.url = os.getenv("DATABASE_URL") if url is None else url
        self.demo = demo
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

        # Only import local artifacts when creating a local workspace. A hosted
        # deployment must never seed from whichever instance happens to boot first.
        def legacy(file):
            path = self.folder / file
            return json.loads(path.read_text()) if not self.url and path.is_file() else {}

        batch = legacy("batch.json")
        old = legacy("session.json")
        rows = batch.get("findings") or run(demo=True)
        folder = Path(batch.get("folder", SAMPLES))
        for row in rows:
            row.update(old.get("reviews", {}).get(row["id"], {}))
            path = folder / row["image"]
            if path.is_file() and not path.is_symlink():
                self._put(query, "photo:" + row["id"], path.read_bytes())
        orders = work_orders(rows)
        for oid, order in old.get("orders", {}).items():
            if order["status"] != "pending":
                orders[oid] = order
        state = Workspace(
            findings=rows,
            orders=orders,
            logs=old.get("logs", {}),
            events=[],
            sequence=0,
            receipts={},
            reviews=old.get("reviews", {}),
            progress=None,
            job=None,
            mode="demo" if rows[0]["source"] == "demo" else "inspection",
        )
        for entry in old.get("events", []):
            state["sequence"] += 1
            state["events"].append({**entry, "id": state["sequence"]})
            if entry["type"] == "approve":
                state["logs"].setdefault(entry["work_order_id"], {})["approved_at"] = entry[
                    "timestamp"
                ]
        self._flush_events(query, state, 0)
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
    """ELO_WORKSPACE=demo (default) or operational. Each mode has its own tables,
    so switching never deletes or overwrites the other workspace."""
    mode = os.getenv("ELO_WORKSPACE", "").strip().lower() or "demo"
    if mode not in {"demo", "operational"}:
        raise RuntimeError("ELO_WORKSPACE must be demo or operational")
    return mode


store = Store(Path(os.getenv("ELO_DATA_DIR") or DATA), demo=workspace_mode() == "demo")
