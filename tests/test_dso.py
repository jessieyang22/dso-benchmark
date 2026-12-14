import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from dso import dso, in_scope, min_detectable, quantiles, residual_sd, size_band  # noqa: E402


def test_dso_formula():
    # $10M receivables on $120M annual revenue = 30.4 days
    assert math.isclose(dso(10e6, 120e6, 365), 30.416666, rel_tol=1e-5)
    assert dso(1, 0, 365) is None
    assert dso(-1, 10, 365) is None


def test_scope_drops_financials():
    assert in_scope("7372")
    assert not in_scope("6022")  # banks
    assert not in_scope("6798")  # REITs
    assert not in_scope(None)


def test_size_band_edges():
    assert size_band(99e6).startswith("a")
    assert size_band(100e6).startswith("b")
    assert size_band(10e9).startswith("d")


def test_quantiles():
    assert quantiles([1, 2, 3, 4, 5]) == (2, 3, 4)


def test_residual_sd_removes_seasonality():
    # Q4 always 20 days higher than Q1-Q3: seasonal pattern only, so noise is zero
    s = {}
    for y in (2023, 2024, 2025):
        for q in (1, 2, 3, 4):
            s[(y, q)] = 50 + (20 if q == 4 else 0)
    assert residual_sd(s) == 0


def test_residual_sd_needs_history():
    assert residual_sd({(2025, 1): 40, (2025, 2): 41}) is None


def test_min_detectable_shrinks_with_more_quarters():
    assert min_detectable(10, 1) > min_detectable(10, 4) > min_detectable(10, 8)
    assert math.isclose(min_detectable(10, 2), 1.96 * 10, rel_tol=1e-9)


def test_lift_flags_real_drop_and_ignores_peer_move():
    from lift import lift
    quarters = [(y, q) for y in (2023, 2024, 2025) for q in (1, 2, 3)]
    sic = {str(c): {"sic": "7372", "name": f"co{c}"} for c in range(1, 8)}
    qd = {}
    for c in range(1, 8):
        # small wiggle so noise is not zero, everyone drifts down 3 days in 2025
        qd[c] = {p: 50 + (0.5 if p[1] == 2 else -0.5) * (1 if p[0] % 2 else -1)
                 - (3 if p[0] == 2025 else 0) for p in quarters}
    for p in quarters:  # company 1 also cuts 15 extra days from 2025Q1
        if p[0] == 2025:
            qd[1][p] -= 15
    r = lift(1, (2025, 1), 3, qd, sic)
    assert abs(r["peer_median_change_days"] + 3.0) < 0.5
    assert r["net_change_days"] == -15.0
    assert r["verdict"] == "real drop"
    r2 = lift(2, (2025, 1), 3, qd, sic)
    assert r2["net_change_days"] == 0.0 and r2["verdict"] == "inside noise"
