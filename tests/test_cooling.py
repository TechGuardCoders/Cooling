"""Cooling tests — the state machine is the contract."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from cooling import CooldownGate, shed_load, degrade_or

T = 1000.0  # fixed clock


# ---------------------------------------------------------------- state machine

def test_closed_allows_all():
    g = CooldownGate()
    assert g.state == "closed"
    assert g.allow(now=T) and g.allow(now=T)


def test_failure_opens_cooling():
    g = CooldownGate(cooldown_s=1.0)
    g.record_failure(now=T)
    assert g.state == "cooling"
    assert g.allow(now=T + 0.5) is False


def test_cooldown_elapses_to_half_open_probe():
    g = CooldownGate(cooldown_s=1.0)
    g.record_failure(now=T)
    assert g.allow(now=T + 1.1) is True   # the probe
    assert g.allow(now=T + 1.2) is False  # only ONE probe


def test_probe_success_closes():
    g = CooldownGate(cooldown_s=1.0)
    g.record_failure(now=T)
    g.allow(now=T + 1.1)
    g.record_success()
    assert g.state == "closed"
    assert g.allow(now=T + 1.2) is True


def test_probe_failure_recools_longer():
    g = CooldownGate(cooldown_s=1.0, factor=2.0)
    g.record_failure(now=T)
    g.allow(now=T + 1.1)          # probe
    g.record_failure(now=T + 1.1)  # probe failed
    assert g.current_cooldown == 2.0
    assert g.allow(now=T + 2.0) is False
    assert g.allow(now=T + 3.2) is True  # next probe after 2s


def test_cooldown_grows_exponentially_capped():
    g = CooldownGate(cooldown_s=1.0, factor=2.0, max_s=5.0)
    for i in range(10):
        g.record_failure(now=T + i)
    assert g.current_cooldown == 5.0  # capped, not 1024


def test_success_resets_cooldown():
    g = CooldownGate(cooldown_s=1.0, factor=2.0)
    g.record_failure(now=T)
    g.record_success()
    assert g.current_cooldown == 1.0


def test_invalid_config_raises():
    with pytest.raises(ValueError):
        CooldownGate(cooldown_s=0)
    with pytest.raises(ValueError):
        CooldownGate(factor=0.5)


# ---------------------------------------------------------------- shedding

def test_shed_keeps_high_priority():
    kept, shed = shed_load([("a", 1), ("b", 9), ("c", 5)], capacity=2)
    assert kept == ["b", "c"]
    assert shed == ["a"]


def test_shed_everything_fits():
    kept, shed = shed_load([("a", 1)], capacity=10)
    assert kept == ["a"] and shed == []


def test_shed_capacity_zero_sheds_all():
    kept, shed = shed_load([("a", 1), ("b", 2)], capacity=0)
    assert kept == [] and shed == ["a", "b"]


# ---------------------------------------------------------------- degrade

def test_degrade_production_path():
    val, mode = degrade_or(lambda: 42, lambda: "stale")
    assert (val, mode) == (42, "production")


def test_degrade_fallback_path():
    def boom():
        raise RuntimeError("down")
    val, mode = degrade_or(boom, lambda: "stale-but-useful")
    assert (val, mode) == ("stale-but-useful", "degraded")
