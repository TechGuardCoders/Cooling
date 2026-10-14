"""
Cooling — graceful degradation under failure.

When a backend degrades, the naive gateway hammers it until it dies and
then errors at clients. Cooling does what production systems do:

1. COOL DOWN — a failing backend gets exponentially increasing cooldown
   (1s, 2s, 4s... capped). Half-open probes let it back in when it recovers.
2. SHED — under load, shed the least important work first (priority lanes).
3. DEGRADE — when nothing healthy remains, return a degraded response
   instead of an error. A stale answer beats a 500.

Public API:
    CooldownGate(cooldown_s=1.0, factor=2.0, max_s=60.0)
        .allow() -> bool          (token-bucket style gate per backend)
        .record_failure() / .record_success()
        .state -> "closed" | "cooling" | "half-open"

    shed_load(items, capacity) -> (kept, shed)
        priority-sorted keep/shed split

    degrade_or(payload_fn, fallback_fn) -> result
        try production; on failure return the degraded fallback

The state machine is the point: closed -> cooling -> half-open -> closed.
"""
from __future__ import annotations

import time

__version__ = "0.1.0"


class CooldownGate:
    """Per-backend cooldown state machine.

    closed:    healthy — all requests allowed
    cooling:   failing — requests denied until cooldown elapses
    half-open: cooldown elapsed — ONE probe request allowed
    """

    def __init__(self, cooldown_s: float = 1.0, factor: float = 2.0,
                 max_s: float = 60.0):
        if cooldown_s <= 0 or factor < 1.0:
            raise ValueError("cooldown_s > 0 and factor >= 1 required")
        self.base_cooldown = cooldown_s
        self.factor = factor
        self.max_s = max_s
        self._cooldown = cooldown_s
        self._opened_at: float | None = None
        self._probe_in_flight = False
        self.state = "closed"

    def allow(self, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        if self.state == "closed":
            return True
        if self.state == "cooling":
            if self._opened_at is not None and now - self._opened_at >= self._cooldown:
                self.state = "half-open"
                self._probe_in_flight = True
                return True  # the one probe
            return False
        # half-open: only the single probe passes
        if not self._probe_in_flight:
            self._probe_in_flight = True
            return True
        return False

    def record_failure(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self._opened_at = now
        if self.state == "closed":
            self._cooldown = self.base_cooldown  # first failure: base cooldown
        else:
            self._cooldown = min(self._cooldown * self.factor, self.max_s)
        self._probe_in_flight = False
        self.state = "cooling"

    def record_success(self) -> None:
        self._cooldown = self.base_cooldown
        self._opened_at = None
        self._probe_in_flight = False
        self.state = "closed"

    @property
    def current_cooldown(self) -> float:
        return self._cooldown


def shed_load(items: list[tuple[str, int]], capacity: int) -> tuple[list[str], list[str]]:
    """Keep the highest-priority items that fit capacity; shed the rest.

    items: [(name, priority)] — higher priority number = kept first.
    Returns (kept_names, shed_names).
    """
    ranked = sorted(items, key=lambda x: -x[1])
    keep_set = {name for name, _ in ranked[:max(0, capacity)]}
    kept = [n for n, _ in items if n in keep_set]
    shed = [n for n, _ in items if n not in keep_set]
    return kept, shed


def degrade_or(payload_fn, fallback_fn) -> tuple[object, str]:
    """Try production; on ANY failure return the degraded fallback.

    Returns (result, mode) where mode is "production" | "degraded".
    A stale answer beats a 500.
    """
    try:
        return payload_fn(), "production"
    except Exception:
        return fallback_fn(), "degraded"
