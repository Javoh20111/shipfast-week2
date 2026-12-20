"""T7: client for the ShipFast partner API (mock_api/server.py)."""
from __future__ import annotations

import datetime as dt
import time

import requests

RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_DAYS_BACK = 7


class ApiError(Exception):
    """Raised for API failures. `status` is the HTTP status code, or None for a timeout/connection error."""

    def __init__(self, status, message=""):
        super().__init__(f"API error {status}: {message}")
        self.status = status


class ApiClient:
    def __init__(self, base_url, api_key, timeout=2.0, max_retries=4, backoff=0.5, sleep=time.sleep):
        """Keep every argument. Always wait with self.sleep (never time.sleep directly): tests replace it."""
        self.base_url = base_url
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep
        self.rates_cache = {}

    def get_json(self, path, params=None):
        """GET base_url + path with retries. Returns the parsed JSON body."""
        for k in range(self.max_retries + 1):
            wait = self.backoff * 2 ** k
            try:
                response = requests.get(
                    self.base_url + path,
                    params=params,
                    headers={"X-API-Key": self.api_key},
                    timeout=self.timeout,
                )
            except (requests.Timeout, requests.ConnectionError):
                status = None
            else:
                status = response.status_code
                if status == 200:
                    return response.json()
                if status not in RETRY_STATUSES:
                    raise ApiError(status, path)
                retry_after = response.headers.get("Retry-After")
                if retry_after is not None:
                    wait = float(retry_after)

            if k < self.max_retries:  # no wait after the last attempt
                self.sleep(wait)

        raise ApiError(status, f"{path}: gave up after {self.max_retries + 1} requests")

    def get_rates(self, day: dt.date) -> dict:
        """Rates for `day` (or the closest earlier day that has rates, at most 7 days back). Cached."""
        if day in self.rates_cache:
            return self.rates_cache[day]

        for days_back in range(MAX_DAYS_BACK + 1):
            earlier = day - dt.timedelta(days=days_back)
            try:
                data = self.get_json("/rates", {"date": earlier.isoformat()})
            except ApiError as error:
                if error.status != 404:
                    raise
            else:
                self.rates_cache[day] = data["rates"]
                return data["rates"]

        raise ApiError(404, f"no rates for {day} or the {MAX_DAYS_BACK} days before")

    def get_rate(self, day: dt.date, currency: str) -> float:
        """Units of `currency` per 1 USD on `day`. USD is always 1.0 (no request)."""
        if currency == "USD":
            return 1.0
        return float(self.get_rates(day)[currency])

    def get_all_customers(self) -> list:
        """Every customer, following next_page until it is null."""
        customers = []
        page = 1
        while page is not None:
            data = self.get_json("/customers", {"page": page})
            customers.extend(data["items"])
            page = data["next_page"]
        return customers
