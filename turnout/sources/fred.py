"""FRED (St. Louis Fed) client for CPI series.

Everything that talks to FRED goes through `FredSource`. Tests use a fake.
"""

from __future__ import annotations

import os
import time
from typing import Protocol

import httpx

from turnout.config import ConfigError

OBSERVATIONS_URL = "https://api.stlouisfed.org/fred/series/observations"
RETRY_STATUSES = {429, 500, 502, 503, 504}


class FredSource(Protocol):
    def monthly(self, series_id: str, start: str) -> dict[str, float]:
        """Return {"YYYY-MM": value} for every month FRED has from `start` (YYYY-MM-DD)."""
        ...


class FredHttp:
    def __init__(self, api_key: str | None = None, timeout: float = 30.0, max_retries: int = 4):
        self.api_key = (api_key or os.environ.get("FRED_API_KEY", "")).strip()
        if not self.api_key:
            raise ConfigError("FRED_API_KEY is not set (add it as a repository secret).")
        self._client = httpx.Client(timeout=timeout)
        self._max_retries = max_retries

    def monthly(self, series_id: str, start: str) -> dict[str, float]:
        params = {"series_id": series_id, "api_key": self.api_key, "file_type": "json",
                  "observation_start": start, "frequency": "m"}
        for attempt in range(self._max_retries + 1):
            resp = self._client.get(OBSERVATIONS_URL, params=params)
            if resp.status_code not in RETRY_STATUSES:
                break
            time.sleep(2 ** attempt)
        if resp.status_code >= 400:
            # Never print the URL: it contains the API key.
            raise RuntimeError(f"FRED returned HTTP {resp.status_code} for {series_id}")
        out: dict[str, float] = {}
        for obs in resp.json().get("observations", []):
            if obs.get("value") not in (None, "", "."):  # "." = no value yet
                out[obs["date"][:7]] = float(obs["value"])
        return out
