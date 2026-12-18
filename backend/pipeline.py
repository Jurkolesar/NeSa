"""Shared office pipeline. Only a model prediction can contribute to accuracy."""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from vision.inspect import inspect_photo
from vision.rank import fetch_weather, rank

ROOT = Path(__file__).resolve().parents[1]
# Vercel functions can only write to /tmp; local runs keep backend/data.
DATA = Path("/tmp/gridmind") if os.environ.get("VERCEL") else ROOT / "backend/data"
FOLDER = ROOT / "data/images"
SAMPLES = ROOT / "web/samples"
mock = json.loads((ROOT / "backend/mock.json").read_text())
towers = {row["id"]: row for row in mock["towers"]}
PARTS = {
    "broken_insulator": ("P-01", "insulator"),
    "corrosion": ("P-02", "coating"),
    "birds_nest": ("P-03", None),
    "missing_part": ("P-03", "fastener"),
}
LABELS = {
    "good": "none",
    "missing_cap": "broken_insulator",
    "rust": "corrosion",
    "bird_nest": "birds_nest",
}
EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def save(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(value, f, indent=2, ensure_ascii=False)
    Path(f.name).replace(path)


def photos(folder):
    return sorted(
        p
        for p in folder.iterdir()
        if p.suffix.lower() in EXTENSIONS and p.is_file() and not p.is_symlink()
    )


def demo_prediction(index, sample):
    # Explicit fixtures, never passed to Grok or scored as model predictions.
    severity, confidence = {
        1: (5, 0.97),
        2: (4, 0.92),
        3: (3, 0.89),
        4: (3, 0.54),
        5: (2, 0.81),
        6: (2, 0.87),
        11: (4, 0.95),
        13: (2, 0.48),
    }.get(index, (1, 0.96))
    defect = LABELS.get(sample["fault"], "none")
    if index == 13:
        defect = "missing_part"
    return {
        "defect": defect,
        "severity": severity,
        "confidence": confidence,
        "reason": sample["description"],
        "needs_review": confidence < 0.6,
        "source": "demo",
    }


def demo_weather(tower):
    gusts = 57 if tower["id"] == "T-001" else 27
    return {
        "wind": 18,
        "gusts": 25,
        "next_hour_gusts": gusts,
        "humidity": 78,
        "temperature": 3,
        "ice_risk": False,
        "source": "demo",
    }


def run(folder=FOLDER, *, demo=False, progress=lambda message: None):
    samples = json.loads((SAMPLES / "photos.json").read_text())
    if demo or folder == SAMPLES:
        paths = [SAMPLES / s["file"] for s in samples]
        labels = {s["file"]: LABELS.get(s["fault"]) for s in samples}
    else:
        paths = photos(folder)
        label_file = folder / "labels.json"
        labels = json.loads(label_file.read_text()) if label_file.exists() else {}
    if not paths:
        raise ValueError("No inspection photos")
    assigned = []
    for index, path in enumerate(paths):
        match = re.match(r"^(T-\d{3})\b", path.stem.replace("_", "-"), re.IGNORECASE)
        key = match[1].upper() if match else mock["towers"][index % len(towers)]["id"]
        if key not in towers:
            raise ValueError(f"Unknown tower {key}")
        assigned.append(key)

    findings = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        forecasts = {
            key: pool.submit(demo_weather if demo else fetch_weather, towers[key])
            for key in set(assigned)
        }
        predictions = None if demo else pool.map(inspect_photo, paths)
        for index, (key, path) in enumerate(zip(assigned, paths), 1):
            row = demo_prediction(index, samples[index - 1]) if demo else next(predictions)
            weather = forecasts[key].result()
            label = labels.get(path.name)
            if label not in {*PARTS, "none"}:
                label = None
            # Real batch identifiers cannot accidentally reuse a demo approval.
            suffix = (
                f"{index:03}"
                if demo
                else sha256(key.encode() + path.name.encode() + path.read_bytes()).hexdigest()[:12]
            )
            row.update(
                id=f"F-{suffix}",
                tower_id=key,
                image=path.name,
                label=label,
                prediction=row["defect"],
                weather=weather,
            )
            row.update(rank(row, towers[key], weather))
            findings.append(row)
            progress(f"{index}/{len(paths)} · {key} · {row['defect']} ({row['source']})")
    return findings


def work_orders(findings):
    orders = {}
    for row in sorted(findings, key=lambda f: -f["risk_score"]):
        if row["needs_review"] or row["defect"] not in PARTS:
            continue
        procedure, part = PARTS[row["defect"]]
        order_id = row["id"].replace("F-", "WO-")
        tech = mock["technicians"][len(orders) % len(mock["technicians"])]
        orders[order_id] = {
            "id": order_id,
            "tower_id": row["tower_id"],
            "defect": row["defect"],
            "severity": row["severity"],
            "procedure_id": procedure,
            "technician_id": tech["id"],
            "part": part,
            "fix_by": row["fix_by"],
            "status": "pending",
        }
    return orders


def accuracy(findings):
    rows = [f for f in findings if f["source"] == "grok" and f["label"] is not None]
    defects = [f for f in rows if f["label"] != "none"]
    return {
        "labeled": len(rows),
        "correct": sum(f["prediction"] == f["label"] for f in rows),
        "defects": len(defects),
        "caught": sum(f["prediction"] != "none" for f in defects),
        "false_alarms": sum(f["label"] == "none" and f["prediction"] != "none" for f in rows),
    }
