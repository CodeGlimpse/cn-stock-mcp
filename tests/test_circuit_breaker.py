import pytest

from cn_stock_mcp.app.services.circuit_breaker import EndpointCircuitBreaker
from cn_stock_mcp.providers.errors import ProviderError


def test_endpoint_circuit_breaker_opens_after_threshold():
    breaker = EndpointCircuitBreaker(failure_threshold=2, reset_seconds=60)

    with pytest.raises(ValueError):
        breaker.call("endpoint-a", lambda: (_ for _ in ()).throw(ValueError("one")))
    with pytest.raises(ValueError):
        breaker.call("endpoint-a", lambda: (_ for _ in ()).throw(ValueError("two")))

    with pytest.raises(ProviderError) as exc:
        breaker.call("endpoint-a", lambda: "unreachable")

    assert exc.value.code == "PROVIDER_CIRCUIT_OPEN"
    assert breaker.is_open("endpoint-a") is True


def test_endpoint_circuit_breaker_success_resets_failures():
    breaker = EndpointCircuitBreaker(failure_threshold=2, reset_seconds=60)

    with pytest.raises(ValueError):
        breaker.call("endpoint-a", lambda: (_ for _ in ()).throw(ValueError("one")))
    assert breaker.call("endpoint-a", lambda: "ok") == "ok"
    with pytest.raises(ValueError):
        breaker.call("endpoint-a", lambda: (_ for _ in ()).throw(ValueError("again")))

    assert breaker.is_open("endpoint-a") is False


def _fail():
    raise ValueError("synthetic endpoint failure")


def _forbidden():
    raise AssertionError("blocked endpoint operation was executed")


def test_delayed_success_cannot_close_a_newly_opened_circuit(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    import cn_stock_mcp.app.services.circuit_breaker as module

    now = [100.0]
    monkeypatch.setattr(module, "monotonic", lambda: now[0])
    breaker = EndpointCircuitBreaker(failure_threshold=1, reset_seconds=10)
    started, release = Event(), Event()

    def old_operation():
        started.set()
        assert release.wait(10)
        return "older successful response"

    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(breaker.call, "endpoint-a", old_operation)
        try:
            assert started.wait(10)
            with pytest.raises(ValueError):
                breaker.call("endpoint-a", _fail)
            assert breaker.is_open("endpoint-a")
        finally:
            release.set()
        assert old.result(timeout=10) == "older successful response"

    assert breaker.is_open("endpoint-a")
    with pytest.raises(ProviderError) as exc:
        breaker.call("endpoint-a", _forbidden)
    assert exc.value.code == "PROVIDER_CIRCUIT_OPEN"
    assert exc.value.retryable


def test_delayed_failure_cannot_extend_an_already_open_cooldown(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    import cn_stock_mcp.app.services.circuit_breaker as module

    now = [100.0]
    monkeypatch.setattr(module, "monotonic", lambda: now[0])
    breaker = EndpointCircuitBreaker(failure_threshold=1, reset_seconds=10)
    started, release = Event(), Event()

    def old_operation():
        started.set()
        assert release.wait(10)
        return _fail()

    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(breaker.call, "endpoint-a", old_operation)
        try:
            assert started.wait(10)
            with pytest.raises(ValueError):
                breaker.call("endpoint-a", _fail)
            now[0] = 105.0
        finally:
            release.set()
        with pytest.raises(ValueError):
            old.result(timeout=10)

    now[0] = 110.0
    assert not breaker.is_open("endpoint-a")
    assert breaker.call("endpoint-a", lambda: "recovered") == "recovered"


def test_recovery_allows_one_probe_and_keeps_other_endpoints_available(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    import cn_stock_mcp.app.services.circuit_breaker as module

    now = [100.0]
    monkeypatch.setattr(module, "monotonic", lambda: now[0])
    breaker = EndpointCircuitBreaker(failure_threshold=1, reset_seconds=10)
    started, release = Event(), Event()
    with pytest.raises(ValueError):
        breaker.call("endpoint-a", _fail)
    now[0] = 110.0

    def probe():
        started.set()
        assert release.wait(10)
        return "recovered"

    with ThreadPoolExecutor(max_workers=1) as pool:
        recovery = pool.submit(breaker.call, "endpoint-a", probe)
        try:
            assert started.wait(10)
            # Even if another complete cooldown elapses, only the existing probe can recover this endpoint.
            now[0] = 120.0
            with pytest.raises(ProviderError) as exc:
                breaker.call("endpoint-a", _forbidden)
            assert exc.value.code == "PROVIDER_CIRCUIT_OPEN"
            assert exc.value.retryable
            assert breaker.is_open("endpoint-a")
            assert breaker.call("endpoint-b", lambda: "independent") == "independent"
        finally:
            release.set()
        assert recovery.result(timeout=10) == "recovered"
    assert not breaker.is_open("endpoint-a")
    assert breaker.call("endpoint-a", lambda: "normal") == "normal"


def test_delayed_failure_cannot_reopen_a_successfully_recovered_circuit(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    import cn_stock_mcp.app.services.circuit_breaker as module

    now = [100.0]
    monkeypatch.setattr(module, "monotonic", lambda: now[0])
    breaker = EndpointCircuitBreaker(failure_threshold=1, reset_seconds=10)
    started, release = Event(), Event()

    def old_operation():
        started.set()
        assert release.wait(10)
        return _fail()

    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(breaker.call, "endpoint-a", old_operation)
        try:
            assert started.wait(10)
            with pytest.raises(ValueError):
                breaker.call("endpoint-a", _fail)
            now[0] = 110.0
            assert breaker.call("endpoint-a", lambda: "recovery") == "recovery"
        finally:
            release.set()
        with pytest.raises(ValueError):
            old.result(timeout=10)
    assert not breaker.is_open("endpoint-a")
    assert breaker.call("endpoint-a", lambda: "new normal call") == "new normal call"


def test_failed_recovery_restarts_cooldown_and_cancellation_does_not_strand_probe(monkeypatch):
    import cn_stock_mcp.app.services.circuit_breaker as module

    now = [100.0]
    monkeypatch.setattr(module, "monotonic", lambda: now[0])
    breaker = EndpointCircuitBreaker(failure_threshold=1, reset_seconds=10)
    with pytest.raises(ValueError):
        breaker.call("endpoint-a", _fail)
    now[0] = 110.0

    def slow_failure():
        now[0] = 115.0
        return _fail()

    with pytest.raises(ValueError):
        breaker.call("endpoint-a", slow_failure)
    now[0] = 124.0
    with pytest.raises(ProviderError):
        breaker.call("endpoint-a", _forbidden)
    now[0] = 125.0

    class SyntheticCancellation(BaseException):
        pass

    def cancelled():
        raise SyntheticCancellation()

    with pytest.raises(SyntheticCancellation):
        breaker.call("endpoint-a", cancelled)
    assert not breaker.is_open("endpoint-a")
    assert breaker.call("endpoint-a", lambda: "retry probe") == "retry probe"


def test_closed_concurrent_failures_still_count_in_completion_order(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    import cn_stock_mcp.app.services.circuit_breaker as module

    monkeypatch.setattr(module, "monotonic", lambda: 100.0)
    breaker = EndpointCircuitBreaker(failure_threshold=2, reset_seconds=10)
    started, release = Event(), Event()

    def delayed_failure():
        started.set()
        assert release.wait(10)
        return _fail()

    with ThreadPoolExecutor(max_workers=1) as pool:
        delayed = pool.submit(breaker.call, "endpoint-a", delayed_failure)
        try:
            assert started.wait(10)
            assert breaker.call("endpoint-a", lambda: "ordinary success") == "ordinary success"
            with pytest.raises(ValueError):
                breaker.call("endpoint-a", _fail)
            assert not breaker.is_open("endpoint-a")
        finally:
            release.set()
        with pytest.raises(ValueError):
            delayed.result(timeout=10)
    assert breaker.is_open("endpoint-a")
