"""Open-Meteo Weather Service (zero API key, city-based, 10-minute cache, strictly https://)."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

log = logging.getLogger("john_wick.weather")

_WMO_DESCRIPTIONS = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Rime fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Dense drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    71: "Light snow",
    73: "Snow",
    75: "Heavy snow",
    80: "Rain showers",
    81: "Heavy showers",
    95: "Thunderstorm",
}


class WeatherService:
    """Fetches weather for a user-configured city without IP geolocation."""

    def __init__(self, cache_ttl_s: float = 600.0) -> None:
        self._ttl = cache_ttl_s
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def get_weather(self, city: str) -> dict[str, Any]:
        clean = (city or "").strip()
        if not clean:
            return {"configured": False, "error": "No weather city configured in Workshop."}

        now = time.monotonic()
        cached = self._cache.get(clean.lower())
        if cached and (now - cached[0]) < self._ttl:
            return dict(cached[1])

        try:
            with httpx.Client(timeout=8.0) as client:
                geo_resp = client.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": clean, "count": 1, "language": "en", "format": "json"},
                )
                geo_resp.raise_for_status()
                results = geo_resp.json().get("results") or []
                if not results:
                    return {"configured": True, "city": clean, "error": f"City '{clean}' not found."}
                place = results[0]
                lat = float(place["latitude"])
                lon = float(place["longitude"])
                resolved_name = f"{place.get('name', clean)}, {place.get('country_code', '')}".strip(", ")

                wx_resp = client.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": lat,
                        "longitude": lon,
                        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
                        "timezone": "auto",
                    },
                )
                wx_resp.raise_for_status()
                cur = wx_resp.json().get("current", {})
                code = int(cur.get("weather_code", 0))
                payload = {
                    "configured": True,
                    "city": resolved_name,
                    "temp_c": round(float(cur.get("temperature_2m", 0.0)), 1),
                    "humidity": int(cur.get("relative_humidity_2m", 0)),
                    "wind_kmh": round(float(cur.get("wind_speed_10m", 0.0)), 1),
                    "condition": _WMO_DESCRIPTIONS.get(code, "Clear"),
                    "code": code,
                }
                self._cache[clean.lower()] = (now, payload)
                return dict(payload)
        except Exception as exc:
            log.warning("Open-Meteo fetch failed for '%s': %s", clean, exc)
            return {"configured": True, "city": clean, "error": str(exc)}
