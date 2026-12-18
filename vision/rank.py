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
