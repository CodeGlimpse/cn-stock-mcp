from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from typing import TypeVar

from cn_stock_mcp.providers.errors import ProviderError


T = TypeVar("T")


@dataclass
class _CircuitState:
    failures: int = 0
    opened_until: float | None = None
    in_flight: int = 0
    probing: bool = False


class EndpointCircuitBreaker:
    """Small in-process breaker for unstable upstream endpoints.

    Closed endpoints retain concurrent calls. After opening, only one recovery
    probe can change the open state. Replacing the state object at transitions
    retires older calls without cancelling their actual results.
    """

    def __init__(self, failure_threshold: int = 3, reset_seconds: int = 60) -> None:
        self.failure_threshold = max(int(failure_threshold or 3), 1)
        self.reset_seconds = max(int(reset_seconds or 60), 1)
        self._states: dict[str, _CircuitState] = {}
        self._lock = RLock()

    def call(self, endpoint: str, operation: Callable[[], T]) -> T:
        with self._lock:
            now = monotonic()
            state = self._states.setdefault(endpoint, _CircuitState())
            probe = state.opened_until is not None
            if probe:
                if state.opened_until > now:
                    remaining = max(1, int(state.opened_until - now))
                    raise ProviderError(
                        "PROVIDER_CIRCUIT_OPEN",
                        f"Provider endpoint circuit is open: {endpoint} ({remaining}s remaining)",
                        retryable=True,
                    )
                if state.probing:
                    raise ProviderError(
                        "PROVIDER_CIRCUIT_OPEN",
                        f"Provider endpoint recovery probe is in progress: {endpoint}",
                        retryable=True,
                    )
                state.probing = True
            else:
                state.in_flight += 1

        try:
            result = operation()
        except BaseException as exc:
            # A cancellation or process interrupt is not an upstream failure,
            # but it must release the admitted call or recovery-probe slot.
            self._finish(endpoint, state, probe, failed=True if isinstance(exc, Exception) else None)
            raise

        self._finish(endpoint, state, probe, failed=False)
        return result

    def _open(self, endpoint: str) -> None:
        # Retire every admission from the old closed/probing state. Late
        # results must neither extend this cooldown nor close this circuit.
        self._states[endpoint] = _CircuitState(
            failures=self.failure_threshold, opened_until=monotonic() + self.reset_seconds,
        )

    def _finish(self, endpoint: str, state: _CircuitState, probe: bool, *, failed: bool | None) -> None:
        with self._lock:
            if self._states.get(endpoint) is not state:
                return
            if probe:
                if failed is True:
                    self._open(endpoint)
                elif failed is False:
                    self._states.pop(endpoint, None)
                else:
                    state.probing = False
                return

            state.in_flight -= 1
            if failed is True:
                state.failures += 1
                if state.failures >= self.failure_threshold:
                    self._open(endpoint)
                    return
            elif failed is False:
                state.failures = 0
            if state.in_flight == 0 and state.failures == 0:
                self._states.pop(endpoint, None)

    def is_open(self, endpoint: str) -> bool:
        with self._lock:
            state = self._states.get(endpoint)
            return bool(state and state.opened_until is not None and
                        (state.probing or state.opened_until > monotonic()))
