"""Build a DSO panel from SEC XBRL frames and compute benchmarks.

DSO (days sales outstanding) = period-end accounts receivable / period revenue x days in period.
"""
import json
import math
import os
import statistics as st
from collections import defaultdict

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAMES = os.path.join(HERE, "data", "raw", "frames")
REV_TAGS = [
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
]
QUARTER_DAYS = 365.25 / 4
MIN_ANNUAL_REV = 10e6
MIN_QUARTER_REV = 2.5e6


def load_frame(tag, period):
    path = os.path.join(FRAMES, f"{tag}_{period}.json")
    if not os.path.exists(path):
        return {}
    return {r["cik"]: r for r in json.load(open(path))["data"]}


def revenue(period):
    """First revenue tag in priority order, per CIK."""
    out = {}
    for tag in REV_TAGS:
        for cik, r in load_frame(tag, period).items():
            if cik not in out and r["val"] and r["val"] > 0:
                out[cik] = r["val"]
    return out


def dso(ar, rev, days):
    if ar is None or rev is None or rev <= 0 or ar < 0:
        return None
    return ar / rev * days


def in_scope(sic):
    """Drop finance, insurance, and real estate (SIC 6000-6799) and blank SIC.

    Receivables there are loans or premiums, not trade credit."""
    if not sic:
        return False
    s = int(sic)
    return not (6000 <= s <= 6799) and s != 9995


def division(sic):
    s = int(sic)
    for lo, hi, name in [
        (100, 999, "Agriculture, forestry, fishing"),
        (1000, 1499, "Mining and oil and gas"),
        (1500, 1799, "Construction"),
        (2000, 3999, "Manufacturing"),
        (4000, 4999, "Transportation, communications, utilities"),
        (5000, 5199, "Wholesale trade"),
        (5200, 5999, "Retail trade"),
        (7000, 8999, "Services"),
        (9100, 9999, "Public administration / other"),
    ]:
        if lo <= s <= hi:
            return name
    return "Other"


def size_band(rev):
    if rev < 100e6:
        return "a. $10M-$100M"
    if rev < 1e9:
        return "b. $100M-$1B"
    if rev < 10e9:
        return "c. $1B-$10B"
    return "d. $10B+"


def quantiles(xs):
    xs = sorted(xs)
    n = len(xs)

    def q(p):
        k = (n - 1) * p
        lo, hi = math.floor(k), math.ceil(k)
        return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)
    return q(0.25), q(0.5), q(0.75)


def build_annual(sic):
    """{year: {cik: (dso, revenue, ar)}} for CY2023-CY2025."""
    out = {}
    for y in (2023, 2024, 2025):
        ar = load_frame("AccountsReceivableNetCurrent", f"CY{y}Q4I")
        rev = revenue(f"CY{y}")
        rows = {}
        for cik, r in ar.items():
            info = sic.get(str(cik), {})
            if not in_scope(info.get("sic")) or rev.get(cik, 0) < MIN_ANNUAL_REV:
                continue
            d = dso(r["val"], rev[cik], 365)
            if d is not None and 1 <= d <= 365:
                rows[cik] = (d, rev[cik], r["val"])
        out[y] = rows
    return out


def build_quarterly(sic):
    """{cik: {(year, q): dso}} for calendar quarters with a standalone 3-month revenue fact."""
    out = defaultdict(dict)
    for y in (2023, 2024, 2025, 2026):
        for q in (1, 2, 3, 4):
            if (y, q) == (2026, 4):
                continue
            ar = load_frame("AccountsReceivableNetCurrent", f"CY{y}Q{q}I")
            rev = revenue(f"CY{y}Q{q}")
            for cik, r in ar.items():
                info = sic.get(str(cik), {})
                if not in_scope(info.get("sic")) or rev.get(cik, 0) < MIN_QUARTER_REV:
                    continue
                d = dso(r["val"], rev[cik], QUARTER_DAYS)
                if d is not None and 1 <= d <= 365:
                    out[cik][(y, q)] = d
    return out


T95 = {1: 12.71, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36, 8: 2.31,
       9: 2.26, 10: 2.23, 12: 2.18, 15: 2.13, 20: 2.09, 30: 2.04}


def t95(dof):
    """Two-sided 95% Student t critical value (table, rounded down to nearest listed dof)."""
    keys = [k for k in sorted(T95) if k <= dof]
    return T95[keys[-1]] if keys else T95[1]


def residual_sd(series, return_dof=False):
    """Within-company SD of quarterly DSO after removing the company mean and its
    quarter-of-year (seasonal) means. Needs 2+ observations per quarter-of-year
    for at least two quarters-of-year; returns None otherwise."""
    by_q = defaultdict(list)
    for (y, q), v in series.items():
        by_q[q].append(v)
    resid = []
    for q, vals in by_q.items():
        if len(vals) >= 2:
            m = sum(vals) / len(vals)
            resid += [v - m for v in vals]
    groups = sum(1 for v in by_q.values() if len(v) >= 2)
    dof = len(resid) - groups
    if groups < 2 or dof < 3:
        return (None, 0) if return_dof else None
    sd = math.sqrt(sum(r * r for r in resid) / dof)
    return (sd, dof) if return_dof else sd


def min_detectable(sd, k, z=1.96):
    """Smallest true DSO drop a k-quarters-before vs k-quarters-after comparison
    can tell from noise at ~95% confidence (two-sample, equal variance)."""
    return z * sd * math.sqrt(2.0 / k)
