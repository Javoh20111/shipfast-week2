"""Tests for T7. The fake `requests.get` replays prepared answers, so most tests need no server."""
import datetime as dt
import threading

import pytest
import requests

from mock_api.server import make_server
from shipfast.api import ApiClient, ApiError

DAY = dt.date(2026, 11, 3)


class FakeResponse:
    def __init__(self, status, body=None, headers=None):
        self.status_code = status
        self.body = body
        self.headers = headers or {}

    def json(self):
        return self.body


@pytest.fixture
def fake(monkeypatch):
    """fake(answers) -> (client, calls, waits). The last answer repeats forever."""
    def build(answers, **options):
        answers, calls, waits = list(answers), [], []

        def get(url, **kwargs):
            calls.append((url, kwargs))
            answer = answers.pop(0) if len(answers) > 1 else answers[0]
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(requests, "get", get)
        return ApiClient("http://api", "key", sleep=waits.append, **options), calls, waits
    return build


def rates(value):
    return FakeResponse(200, {"rates": {"USD": 1, "UZS": value}})


def test_sends_url_key_params_and_timeout(fake):
    client, calls, waits = fake([FakeResponse(200, {"a": 1})], timeout=3.0)
    assert client.get_json("/x", {"p": 1}) == {"a": 1}
    assert calls == [("http://api/x", {"params": {"p": 1}, "headers": {"X-API-Key": "key"}, "timeout": 3.0})]
    assert waits == []


@pytest.mark.parametrize("failure", [
    *[FakeResponse(s) for s in (429, 500, 502, 503, 504)],
    requests.Timeout(), requests.ConnectionError(),
])
def test_retries_temporary_failures(fake, failure):
    client, calls, waits = fake([failure, failure, FakeResponse(200, "ok")])
    assert client.get_json("/x") == "ok"
    assert len(calls) == 3
    assert waits == [0.5, 1.0]


def test_retry_after_replaces_the_backoff(fake):
    client, _, waits = fake([FakeResponse(503), FakeResponse(429, headers={"Retry-After": "7"}),
                             FakeResponse(503), FakeResponse(200, "ok")])
    assert client.get_json("/x") == "ok"
    assert waits == [0.5, 7, 2.0]


def test_gives_up_after_max_retries(fake):
    client, calls, waits = fake([FakeResponse(503)])
    with pytest.raises(ApiError) as error:
        client.get_json("/x")
    assert error.value.status == 503
    assert len(calls) == 5
    assert waits == [0.5, 1.0, 2.0, 4.0]


@pytest.mark.parametrize("answers, status", [
    ([FakeResponse(503), requests.Timeout()], None),
    ([requests.Timeout(), FakeResponse(500)], 500),
])
def test_status_comes_from_the_last_attempt(fake, answers, status):
    client, _, _ = fake(answers, max_retries=1)
    with pytest.raises(ApiError) as error:
        client.get_json("/x")
    assert error.value.status == status


@pytest.mark.parametrize("status", [400, 401, 404])
def test_other_statuses_fail_at_once(fake, status):
    client, calls, waits = fake([FakeResponse(status)])
    with pytest.raises(ApiError) as error:
        client.get_json("/x")
    assert error.value.status == status
    assert len(calls) == 1
    assert waits == []


def test_rates_go_back_and_are_cached(fake):
    client, calls, _ = fake([FakeResponse(404), FakeResponse(404), rates(12800)])
    assert client.get_rate(DAY, "UZS") == 12800.0
    assert client.get_rate(DAY, "UZS") == 12800.0
    assert [c[1]["params"]["date"] for c in calls] == ["2026-11-03", "2026-11-02", "2026-11-01"]


def test_rates_seven_days_back_is_allowed(fake):
    client, calls, _ = fake([FakeResponse(404)] * 7 + [rates(5)])
    assert client.get_rates(DAY)["UZS"] == 5
    assert len(calls) == 8


def test_rates_stop_after_seven_days_back(fake):
    client, calls, _ = fake([FakeResponse(404)])
    with pytest.raises(ApiError) as error:
        client.get_rates(DAY)
    assert error.value.status == 404
    assert len(calls) == 8


def test_rates_go_back_only_on_404(fake):
    client, calls, _ = fake([FakeResponse(401)])
    with pytest.raises(ApiError):
        client.get_rates(DAY)
    assert len(calls) == 1


def test_usd_needs_no_request(fake):
    client, calls, _ = fake([FakeResponse(500)])
    assert client.get_rate(DAY, "USD") == 1.0
    assert calls == []


def test_against_the_mock_api():
    server = make_server(port=0, slow_seconds=1.0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    waits = []
    client = ApiClient(f"http://127.0.0.1:{server.server_address[1]}", "dev-key", timeout=0.5, sleep=waits.append)
    try:
        assert len({c["customer_id"] for c in client.get_all_customers()}) == 2500
        assert waits == [0.5, 0.5]                                  # page 2: 500, page 3: too slow
        sunday, saturday = dt.date(2026, 11, 8), dt.date(2026, 11, 7)
        assert client.get_rates(sunday) == client.get_rates(saturday)
        waits.clear()
        client.get_rates(dt.date(2026, 11, 6))                      # 429 with Retry-After: 1
        assert waits == [1.0]
    finally:
        server.shutdown()
        server.server_close()
