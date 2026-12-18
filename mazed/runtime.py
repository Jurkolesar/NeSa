"""Call metadata, the room transcript, and the dispatcher brief.

Room metadata is a JSON string. Later non-empty values win, so a connected
room can fill in what the job request already carried. The transcript prefers
lines captured from the room over a summary the model writes.
"""

import asyncio
import json

job = {}
transcript = None


def parse_metadata(*sources):
    merged = {}
    for raw in sources:
        if isinstance(raw, str):
            raw = raw.strip()
            if not raw:
                continue
            try:
                raw = json.loads(raw)
            except json.JSONDecodeError:
                continue
        if not isinstance(raw, dict):
            continue
        for key in ("work_order_id", "person_id", "kind", "reason", "call_id"):
            value = raw.get(key)
            if isinstance(value, str) and value.strip():
                merged[key] = value.strip()
    return merged


def begin_call(*sources):
    global job, transcript
    job = parse_metadata(*sources)
    transcript = Transcript()
    return job


def job_sources(ctx):
    sources = []
    assigned = getattr(ctx, "job", None)
    room = getattr(assigned, "room", None) if assigned is not None else None
    if room is not None:
        sources.append(getattr(room, "metadata", None))
    connected = getattr(ctx, "room", None)
    if connected is not None:
        sources.append(getattr(connected, "metadata", None))
    return sources


def order_id(given=""):
    meta = (job or {}).get("work_order_id") or ""
    if meta:
        return meta
    if isinstance(given, str) and given.strip():
        return given.strip()
    raise LookupError("This call has no work order id")


def person_id(given=""):
    meta = (job or {}).get("person_id") or ""
    if meta:
        return meta
    if isinstance(given, str) and given.strip():
        return given.strip()
    return ""


def job_block(meta=None, required=True):
    meta = job if meta is None else meta
    if not meta.get("work_order_id") or not meta.get("person_id"):
        if not required:
            return "This room has no work order id. Continue with the findings overview."
        return (
            "No work order was supplied in the call metadata. "
            "Say that in one sentence and stop. Do not guess an order or a person."
        )
    lines = [
        f"Call metadata: work_order_id {meta['work_order_id']}, "
        f"person_id {meta['person_id']}, kind {meta.get('kind') or 'job'}.",
        "Use these ids in every tool. Do not ask for them and do not substitute another id.",
    ]
    if meta.get("reason"):
        lines.append(f"Reason: {meta['reason']}.")
    return "\n".join(lines)


class Transcript:
    def __init__(self):
        self.lines = []
        self.closeup = None
        self.filed = False

    def add(self, speaker, text):
        text = " ".join(str(text or "").split())
        if text:
            self.lines.append(f"{speaker}: {text}")

    def absorb(self, raw):
        raw = str(raw or "").strip()
        if not raw:
            return
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            self.add("Room", raw)
            return
        if isinstance(data, dict):
            speaker = data.get("role") or data.get("speaker") or "Room"
            text = data.get("text") or data.get("transcript") or ""
            self.add(str(speaker), str(text) if text else raw)
        elif isinstance(data, list):
            for item in data:
                self.absorb(json.dumps(item) if not isinstance(item, str) else item)
        else:
            self.add("Room", raw)

    def note_closeup(self, result):
        if isinstance(result, dict):
            self.closeup = result

    def render(self, model_text=""):
        body = "\n".join(self.lines).strip()
        if not body:
            body = " ".join(str(model_text or "").split())
        if self.closeup is not None:
            extra = "Close-up:\n" + json.dumps(self.closeup, ensure_ascii=False)
            body = f"{body}\n\n{extra}" if body else extra
        return body[:32000]


def dispatch_brief(order, tower, windows):
    slots = [row for row in (windows or {}).get("windows") or [] if isinstance(row, dict)]
    open_slots = [row for row in slots if row.get("available") and not row.get("booked_by")]
    open_slots.sort(key=lambda row: row.get("start") or "")
    if open_slots:
        slot = open_slots[0]
        window = f"Outage {slot.get('id')} starts {slot.get('start')} for {slot.get('hours')} hours."
    else:
        window = "No outage window is available."
    return (
        f"Tower {tower.get('name')} ({tower.get('id')}), section {tower.get('section')}. "
        f"GPS {tower.get('lat')}, {tower.get('lon')}. "
        f"Defect {order.get('defect')}, severity {order.get('severity')}. "
        f"Part {order.get('part')}. "
        f"{window} "
        f"Deadline {order.get('fix_by')}."
    )


transcript = Transcript()


async def _read_room_text(reader):
    try:
        raw = await reader.read_all()
    except Exception:
        return
    transcript.absorb(raw)


def attach_transcript(percept, room):
    """Percept publishes segment text on percept.text. One handler is already registered."""
    conn = getattr(percept, "_conn", None)
    if conn is not None:

        def on_text(reader):
            asyncio.create_task(_read_room_text(reader))

        conn.on_text = on_text
    if room is None or not hasattr(room, "on"):
        return

    def on_transcription(*args):
        segments = args[0] if args else []
        for segment in segments or []:
            text = getattr(segment, "text", None)
            final = getattr(segment, "final", True)
            if text and final:
                transcript.add("Technician", text)

    room.on("transcription_received", on_transcription)
