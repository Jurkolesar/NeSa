"""Weather and deterministic demo triage. Scores never authorize field work."""

import time
from datetime import UTC, datetime, timedelta
from math import isfinite

import httpx


def _number(value, minimum: float, maximum: float = float("inf")) -> float:
    if type(value) not in (float, int) or not isfinite(value) or not minimum <= value <= maximum:
        raise ValueError("Invalid measurement")
    return float(value)


def _forecast(tower: dict) -> dict:
    response = httpx.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": _number(tower["lat"], -90, 90),
            "longitude": _number(tower["lon"], -180, 180),
            "current": "wind_speed_10m,wind_gusts_10m,relative_humidity_2m,temperature_2m",
            "hourly": "wind_gusts_10m",
            "wind_speed_unit": "kmh",
            "temperature_unit": "celsius",
            "forecast_hours": 2,
        },
        timeout=5,
    )
    response.raise_for_status()
    data = response.json()
    current = data["current"]
    humidity = _number(current["relative_humidity_2m"], 0, 100)
    temperature = _number(current["temperature_2m"], -273.15)
    return {
        "wind": _number(current["wind_speed_10m"], 0),
        "gusts": _number(current["wind_gusts_10m"], 0),
        "humidity": humidity,
        "temperature": temperature,
        "ice_risk": temperature <= 0 and humidity >= 85,
        # forecast_hours starts at the current hour, not midnight.
        "next_hour_gusts": _number(data["hourly"]["wind_gusts_10m"][1], 0),
        "source": "open-meteo",
    }


def warning_from_slots(slots):
    """First wind or rain hazard whose lead time is 15 to 30 minutes.

    Gusts over 50 km/h, or at least 0.2 mm of rain in that slot. A slot at
    45 minutes is too far out to page someone off the tower.
    """
    for slot in slots:
        minutes = slot.get("minutes")
        if not isinstance(minutes, (int, float)) or not 15 <= minutes <= 30:
            continue
        gusts = slot.get("gusts_kmh")
        rain = slot.get("rain_mm")
        wind = isinstance(gusts, (int, float)) and gusts > 50
        wet = isinstance(rain, (int, float)) and rain >= 0.2
        if not wind and not wet:
            continue
        kind = "wind_rain" if wind and wet else "wind" if wind else "rain"
        parts = []
        if wind:
            parts.append(f"gusts {gusts:g} km/h")
        if wet:
            parts.append(f"rain {rain:g} mm")
        return {
            "kind": kind,
            "minutes": minutes,
            "gusts_kmh": gusts,
            "rain_mm": rain,
            "reason": f"{' and '.join(parts)} expected in about {minutes:g} minutes",
        }
    return None


def _half_hour_payload(tower, data):
    current = data["current"]
    gusts = data["minutely_15"]["wind_gusts_10m"]
    rain = data["minutely_15"]["precipitation"]
    slots = [
        {"minutes": 15 * index, "gusts_kmh": _number(gusts[index], 0), "rain_mm": _number(rain[index], 0)}
        for index in range(min(len(gusts), len(rain), 3))
    ]
    outlook = next((slot for slot in slots if slot["minutes"] == 30), slots[-1] if slots else None)
    return {
        "tower_id": tower["id"],
        "source": "open-meteo",
        "current": {
            "wind_kmh": _number(current["wind_speed_10m"], 0),
            "gusts_kmh": _number(current["wind_gusts_10m"], 0),
            "rain_mm": _number(current.get("precipitation", 0), 0),
        },
        "next_30_min": {
            "gusts_kmh": None if outlook is None else outlook["gusts_kmh"],
            "rain_mm": None if outlook is None else outlook["rain_mm"],
        },
        "warning": warning_from_slots(slots),
    }


def half_hour(tower: dict) -> dict:
    """Current wind and the next 30 minutes, plus a 15–30 minute warning."""
    missing = {
        "tower_id": tower.get("id"),
        "source": "unavailable",
        "current": {"wind_kmh": None, "gusts_kmh": None, "rain_mm": None},
        "next_30_min": {"gusts_kmh": None, "rain_mm": None},
        "warning": {
            "kind": "unavailable",
            "minutes": None,
            "gusts_kmh": None,
            "rain_mm": None,
            "reason": "Forecast unavailable",
        },
    }
    for attempt in range(2):
        try:
            response = httpx.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": _number(tower["lat"], -90, 90),
                    "longitude": _number(tower["lon"], -180, 180),
                    "current": "wind_speed_10m,wind_gusts_10m,precipitation",
                    "minutely_15": "wind_gusts_10m,precipitation",
                    "forecast_minutely_15": 3,
                    "wind_speed_unit": "kmh",
                    "timezone": "UTC",
                },
                timeout=5,
            )
            response.raise_for_status()
            return _half_hour_payload(tower, response.json())
        except (httpx.HTTPError, LookupError, ValueError, TypeError, OverflowError):
            if not attempt:
                time.sleep(0.5)
    return missing


def fetch_weather(tower: dict) -> dict:
    """Current wind and gusts (km/h), humidity (%), temperature (°C) and outlook."""
    for attempt in range(2):
        try:
            return _forecast(tower)
        except (httpx.HTTPError, LookupError, ValueError, TypeError, OverflowError):
            if not attempt:
                time.sleep(0.5)
    return {
        "wind": None,
        "gusts": None,
        "humidity": None,
        "temperature": None,
        "ice_risk": None,
        "next_hour_gusts": None,
        "source": "unavailable",
    }


def rank(finding: dict, tower: dict, weather: dict) -> dict:
    """Prioritize review/repair by severity, asset history and weather exposure.

    For unassessed images the deadline is for review, not a claim of damage.
    Uncertainty must not lower the score of a potentially severe defect.
    """
    defect = finding["defect"]
    review = finding["needs_review"] or defect == "unknown"
    severity = finding["severity"]
    score = 0 if defect == "none" else 15 * severity
    reasons = [f"Severity {severity}/5"]
    if review:
        score = max(score, 40)
        reasons.append("manual review required")

    if defect != "none" or review:
        age = tower.get("age")
        repairs = len(tower["history"])
        if age is not None and age >= 20:
            score += 10 if age >= 40 else 5
            reasons.append(f"tower age {age} years")
        if repairs:
            score += min(6, 2 * repairs)
            reasons.append(f"prior repairs: {repairs}")

        if weather["source"] in ("open-meteo", "demo"):
            peak = max(weather["wind"], weather["gusts"], weather["next_hour_gusts"])
            if peak > 30:
                score += 15 if peak > 50 else 5
                reasons.append(f"peak wind {peak:g} km/h")
            if weather["ice_risk"]:
                score += 10
                reasons.append("possible icing")
            if defect == "corrosion" and weather["humidity"] >= 80 and weather["temperature"] > 0:
                score += 10 if weather["temperature"] >= 20 else 5
                reasons.append(
                    f"corrosion exposure at {weather['humidity']:g}% humidity "
                    f"and {weather['temperature']:g} °C"
                )
        else:
            score += 5
            reasons.append("weather unavailable; verify conditions")

    score = min(100, max(0, score))
    if review or score >= 75:
        days = 1
    elif score >= 50:
        days = 3
    elif score >= 25:
        days = 7
    else:
        days = 30
    return {
        "risk_score": score,
        "fix_by": (datetime.now(UTC).date() + timedelta(days=days)).isoformat(),
        "risk_reason": "; ".join(reasons),
    }
