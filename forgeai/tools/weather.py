"""Current weather from Open-Meteo (free, no key). GET only, one allowlisted host."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

import requests

from .base import Tool, ToolError, require

API_URL = "https://api.open-meteo.com/v1/forecast"
ALLOWED_HOSTS = {"api.open-meteo.com"}
TIMEOUT_S = 10
MAX_RESPONSE_BYTES = 64 * 1024


def fetch_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    """GET `url` if its host is allowlisted; cap the body size; return parsed JSON."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise ToolError(f"host '{parsed.hostname}' is not allowed.")
    try:
        # No redirects: a redirect could point at a host outside the allowlist.
        with requests.get(url, params=params, timeout=TIMEOUT_S, stream=True,
                          allow_redirects=False) as response:
            if response.status_code != 200:
                raise ToolError(f"weather service returned HTTP {response.status_code}.")
            body = b""
            for block in response.iter_content(8192):
                body += block
                if len(body) > MAX_RESPONSE_BYTES:
                    raise ToolError("weather response was unexpectedly large.")
    except requests.RequestException as exc:
        raise ToolError(f"weather service unreachable ({type(exc).__name__}).")
    try:
        return json.loads(body)
    except ValueError:
        raise ToolError("weather service returned something that is not JSON.")


def _coordinate(args: dict[str, Any], key: str, limit: float) -> float:
    value = require(args, key, (int, float, str))
    try:
        number = float(value)
    except ValueError:
        raise ToolError(f"'{key}' must be a number.")
    if not -limit <= number <= limit:
        raise ToolError(f"'{key}' must be between -{limit:g} and {limit:g}.")
    return number


class WeatherLookup(Tool):
    name = "weather_lookup"
    description = ("Current weather (temperature, wind) at a latitude/longitude. Needed only when "
                   "users ask about live weather or sea/port conditions.")
    when_needed = ["weather", "temperature", "forecast", "sea conditions", "sea state",
                   "port conditions"]
    args_schema = {
        "type": "object",
        "properties": {"latitude": {"type": "number", "description": "-90 to 90"},
                       "longitude": {"type": "number", "description": "-180 to 180"}},
        "required": ["latitude", "longitude"],
    }

    def _run(self, args: dict[str, Any]) -> str:
        lat = _coordinate(args, "latitude", 90)
        lon = _coordinate(args, "longitude", 180)
        data = fetch_json(API_URL, {"latitude": lat, "longitude": lon, "current_weather": "true"})
        current = data.get("current_weather") if isinstance(data, dict) else None
        if not isinstance(current, dict):
            raise ToolError("weather service response had no current weather.")
        return (f"Current weather at ({lat:g}, {lon:g}) as of {current.get('time', '?')}: "
                f"temperature {current.get('temperature', '?')} °C, "
                f"wind {current.get('windspeed', '?')} km/h from {current.get('winddirection', '?')}°, "
                f"weather code {current.get('weathercode', '?')}.")
