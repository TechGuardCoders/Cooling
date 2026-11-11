# Cooling

**Graceful degradation under failure — a stale answer beats a 500.**

When a backend degrades, the naive gateway hammers it until it dies, then errors at clients. Cooling does what production systems do:

```python
from cooling import CooldownGate, shed_load, degrade_or

gate = CooldownGate(cooldown_s=1.0, factor=2.0, max_s=60.0)
if gate.allow():
    try:
        result = call_backend(...)
        gate.record_success()          # closed again
    except Exception:
        gate.record_failure()          # cooling: 1s, 2s, 4s... capped
else:
    result = stale_cache_answer()      # degraded, not erroring
```

## The state machine (the point)

```
closed ──failure──▶ cooling ──cooldown elapses──▶ half-open (ONE probe)
   ▲                                                  │
   └────────────── probe succeeds ────────────────────┘
```

- **closed**: healthy, all requests pass
- **cooling**: requests denied for an exponentially growing cooldown (1s → 2s → 4s, capped at 60s) — the backend gets to actually recover instead of being DDoS'd by its own gateway
- **half-open**: exactly one probe request; success closes, failure re-cools longer

Plus two companions: `shed_load` (keep highest-priority work under capacity, preserve input order) and `degrade_or` (production path, or a named degraded fallback — never an unhandled 500).

## Part of the TechGuardCoders portfolio

- **Ball Knowledge**'s BackendChain is where this deploys: CooldownGate per backend replaces the naive consecutive-failure counter
- **Triage** routes; **Cooling** absorbs failure; **Forerunner** watches for the drift that caused it

## Tests

```bash
python -m pytest tests/ -q   # 13 tests
```

Tests caught two real bugs during the build: the first failure multiplied cooldown from base (2s instead of 1s), and shed lists came out priority-ordered instead of input-ordered.

## Docker

Multi-stage, multi-arch (amd64 + arm64), non-root runtime image.

```bash
docker build --target test .          # run the test suite in-container
docker build -t cooling .              # runtime image (smoke import)
docker run --rm cooling
```
