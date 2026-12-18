"""Shared office pipeline. Only a model prediction can contribute to accuracy."""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from vision.inspect import (
    REVIEW_THRESHOLD,
    cache_key,
    cached_prediction,
    inspect_photo,
    unavailable,
)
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
        "needs_review": confidence < REVIEW_THRESHOLD,
        "bounding_box": None,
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


def run(folder=FOLDER, *, demo=False, progress=lambda *args: None,
        live=False, cache_get=None, cache_put=None, registered_tower=None, existing=None,
        fixture_weather=False, clip_digest=None):
    folder = Path(folder)
    operational = registered_tower is not None
    if operational:
        if demo or folder.resolve() == SAMPLES.resolve():
            raise ValueError("Samples cannot be used for operational inspections")
        paths, labels = photos(folder), {}
        assets = {registered_tower["id"]: registered_tower}
        assigned = [registered_tower["id"]] * len(paths)
    elif demo or folder == SAMPLES:
        samples = json.loads((SAMPLES / "photos.json").read_text())
        paths = [SAMPLES / s["file"] for s in samples]
        labels = {s["file"]: LABELS.get(s["fault"]) for s in samples}
    else:
        paths = photos(folder)
        label_file = folder / "labels.json"
        labels = json.loads(label_file.read_text()) if label_file.exists() else {}
    if not paths:
        raise ValueError("No inspection photos")
    if not operational:
        assets = towers
        assigned = []
        for index, path in enumerate(paths):
            match = re.match(r"^(T-\d{3})\b", path.stem.replace("_", "-"), re.IGNORECASE)
            key = match[1].upper() if match else mock["towers"][index % len(towers)]["id"]
            if key not in towers:
                raise ValueError(f"Unknown tower {key}")
            assigned.append(key)

    total = len(paths)
    progress("inspecting", 0, total, "Inspecting photos")
    paid = live is True and bool(os.getenv("XAI_API_KEY", "").strip())
    findings, tasks, results = [], {}, {}
    # Only model calls run on inspection workers. Cache callbacks stay on the
    # caller's thread; a duplicate photo shares one result but keeps its own ID.
    with ThreadPoolExecutor(max_workers=3) as pool:
        inputs = []
        for index, (tower, path) in enumerate(zip(assigned, paths), 1):
            if demo:
                key = suffix = f"{index:03}"
                results[key] = demo_prediction(index, samples[index - 1])
            else:
                data = path.read_bytes()
                if operational:
                    # Identity must not depend on upload order, name or model version.
                    # Repeated frames are separate observations, but still share
                    # the ordinary image-content inference cache below.
                    identity = b"clip\0" + clip_digest + path.stem.encode() if clip_digest else data
                    suffix = sha256(tower.encode() + b"\0" + identity).hexdigest()[:24]
                    prior = existing.get(f"F-{suffix}") if existing else None
                    if prior and not (prior["source"] == "error" and prior["needs_review"]):
                        results[suffix] = prior
                        inputs.append((suffix, suffix, tower, path))
                        continue
                else:
                    suffix = sha256(tower.encode() + path.name.encode() + data).hexdigest()[:12]
                key = cache_key(sha256(data).digest())
                if key not in tasks and key not in results:
                    hit = cached_prediction(cache_get(key)) if cache_get else None
                    if hit:
                        results[key] = hit
                    elif paid:
                        tasks[key] = pool.submit(inspect_photo, path)
                    else:
                        results[key] = unavailable("Live inspection disabled or key missing. Review manually.")
            inputs.append((key, suffix, tower, path))

        for index, (key, suffix, tower, path) in enumerate(inputs, 1):
            if key in tasks:
                result = tasks.pop(key).result()
                if cache_put and result["source"] == "grok":
                    cache_put(key, result.copy())
                results[key] = result
            row = results[key].copy()
            if "id" not in row:
                label = labels.get(path.name)
                row.update(id=f"F-{suffix}", tower_id=tower,
                           label=label if label in (*PARTS, "none") else None,
                           prediction=row["defect"])
            row["image"] = path.name
            if clip_digest:
                row["frame_time"] = int(path.stem)
            findings.append(row)
            outcome = "Needs review" if row["needs_review"] else row["defect"].replace("_", " ")
            progress("inspecting", index, total, f"{tower} · {outcome}")

    progress("ranking", 0, total, "Checking forecasts")
    with ThreadPoolExecutor(max_workers=5) as pool:
        forecasts = {
            key: pool.submit(demo_weather if demo or fixture_weather else fetch_weather, assets[key])
            for key in {r["tower_id"] for r in findings if "weather" not in r}
        }
        for index, row in enumerate(findings, 1):
            tower = row["tower_id"]
            if "weather" not in row:
                row["weather"] = forecasts[tower].result()
                row.update(rank(row, assets[tower], row["weather"]))
            risk = (
                "Awaiting classification"
                if row["defect"] == "unknown"
                else f"Risk {row['risk_score']}/100"
            )
            progress("ranking", index, total, f"{tower} · {risk}")
    progress("planning", 0, total, "Preparing pending work")
    new_rows = [
        row for row in findings
        if not existing or row["id"] not in existing or existing[row["id"]]["needs_review"]
    ]
    count = len(work_orders(new_rows, operational=operational))
    if count:
        message = f"{count} new work order{'s' if count != 1 else ''} awaiting approval"
    elif any(row["needs_review"] for row in findings):
        message = "Manual review required before planning"
    else:
        message = "No new orders required"
    progress("planning", total, total, message)
    return findings


def work_orders(findings, *, operational=False):
    orders = {}
    for row in sorted(findings, key=lambda f: -f["risk_score"]):
        if row["needs_review"] or row["defect"] not in PARTS:
            continue
        procedure, part = PARTS[row["defect"]]
        order_id = row["id"].replace("F-", "WO-")
        technician_id = None
        if not operational:
            technician_id = mock["technicians"][len(orders) % len(mock["technicians"])]["id"]
        orders[order_id] = {
            "id": order_id,
            "tower_id": row["tower_id"],
            "defect": row["defect"],
            "severity": row["severity"],
            "procedure_id": procedure,
            "technician_id": technician_id,
            "part": part,
            "fix_by": row["fix_by"],
            "status": "pending",
        }
    return orders


def accuracy(findings):
    """Multiclass exact matches and binary defect detection, before human edits."""
    classes = ["none", *PARTS]
    matrix = [[0] * len(classes) for _ in classes]
    eligible = 0
    for row in findings:
        if row["source"] == "demo" or row.get("label") not in classes:
            continue
        eligible += 1
        if row["source"] == "grok" and row.get("prediction") in classes:
            matrix[classes.index(row["label"])][classes.index(row["prediction"])] += 1

    def ratio(a, b):
        return a / b if b else None

    def metrics(tp, actual, predicted):
        return {
            "precision": ratio(tp, predicted),
            "recall": ratio(tp, actual),
            "f1": ratio(2 * tp, actual + predicted),
        }

    labeled = sum(map(sum, matrix))
    correct = sum(row[i] for i, row in enumerate(matrix))
    defects = labeled - sum(matrix[0])
    missed = sum(row[0] for row in matrix[1:])
    caught = defects - missed
    alarms = sum(matrix[0][1:])
    return {
        "eligible": eligible,
        "failed": eligible - labeled,
        "coverage": ratio(labeled, eligible),
        "labeled": labeled,
        "correct": correct,
        "accuracy": ratio(correct, labeled),
        "defects": defects,
        "caught": caught,
        "false_alarms": alarms,
        "false_negatives": missed,
        **metrics(caught, defects, caught + alarms),
        "classes": classes,
        "matrix": matrix,
        "per_class": {
            name: {"support": sum(row), **metrics(row[i], sum(row), sum(col))}
            for i, (name, row, col) in enumerate(zip(classes, matrix, zip(*matrix)))
        },
    }
