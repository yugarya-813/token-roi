import pytest

from common.retry import RetryGaveUp, call_with_retry, retry_settings, server_delay_s, status_code


class ApiErr(Exception):
    def __init__(self, code, details=None):
        super().__init__(f"{code} error")
        self.code = code
        self.details = details


def flaky(errors, result="ok"):
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        if errors:
            raise errors.pop(0)
        return result
    return fn, calls


def run(fn, **kw):
    sleeps = []
    out = call_with_retry(fn, sleep=sleeps.append, log=lambda m: None, **kw)
    return out, sleeps


def test_success_after_503s():
    fn, calls = flaky([ApiErr(503), ApiErr(503)])
    out, sleeps = run(fn)
    assert out == "ok" and calls["n"] == 3 and len(sleeps) == 2


def test_429_is_retried():
    fn, calls = flaky([ApiErr(429)])
    assert run(fn)[0] == "ok" and calls["n"] == 2


@pytest.mark.parametrize("code", [400, 401, 402, 404, 500])
def test_other_errors_not_retried(code):
    fn, calls = flaky([ApiErr(code)])
    with pytest.raises(ApiErr):
        run(fn)
    assert calls["n"] == 1


def test_non_http_error_not_retried():
    fn, calls = flaky([ValueError("bad")])
    with pytest.raises(ValueError):
        run(fn)
    assert calls["n"] == 1


def test_attempts_cap_reraises_last_error():
    fn, calls = flaky([ApiErr(503)] * 10)
    with pytest.raises(ApiErr):
        run(fn, max_attempts=4)
    assert calls["n"] == 4


def test_backoff_is_exponential_and_capped():
    fn, _ = flaky([ApiErr(503)] * 7)
    sleeps = []
    assert call_with_retry(fn, max_attempts=8, base_delay_s=2, max_delay_s=10,
                           sleep=sleeps.append, log=lambda m: None) == "ok"
    caps = [min(10, 2 * 2 ** i) for i in range(7)]
    assert len(sleeps) == 7
    assert all(0 <= s <= c for s, c in zip(sleeps, caps))


def test_server_retry_delay_is_honored():
    fn, _ = flaky([ApiErr(429, details={"error": {"details": [{"retryDelay": "7s"}]}})])
    _, sleeps = run(fn, max_delay_s=60)
    assert sleeps[0] >= 7


def test_long_server_delay_gives_up_fast():
    fn, calls = flaky([ApiErr(429, details="{'retryDelay': '3600s'}")])
    with pytest.raises(RetryGaveUp):
        run(fn, max_delay_s=60)
    assert calls["n"] == 1


def test_helpers():
    assert status_code(ApiErr(503)) == 503
    assert status_code(ValueError()) is None
    assert server_delay_s(ApiErr(429, details="retryDelay: '12.5s'")) == 12.5
    s = retry_settings({"llm_retry": {"max_attempts": 3, "retry_on": [429]}})
    assert s["max_attempts"] == 3 and s["retry_on"] == (429,) and s["base_delay_s"] == 2.0


def test_real_genai_errors_carry_code():
    from google.genai import errors
    e = errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})
    assert status_code(e) == 503
    fn, calls = flaky([e])
    assert run(fn)[0] == "ok" and calls["n"] == 2
