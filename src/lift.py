"""Was a DSO drop real? Before/after test for one company with seasonal and peer controls.

Usage: python3 src/lift.py --cik 1800 --go-live 2025Q1 [--quarters 4]

Compares the company's quarterly DSO in the k quarters before go-live to the k quarters
from go-live on, matching each after-quarter to the same quarter-of-year a year earlier
where possible (removes seasonality), subtracts the median change of its 4-digit SIC peers
over the same quarters (removes industry-wide moves), and reports the change against the
company's own pre-go-live noise band.
"""
import argparse
import json
import math
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dso import HERE, build_quarterly, min_detectable, residual_sd, t95  # noqa: E402

ORDER = [(y, q) for y in (2023, 2024, 2025, 2026) for q in (1, 2, 3, 4) if (y, q) != (2026, 4)]


def parse_q(s):
    y, q = s.upper().split("Q")
    return int(y), int(q)


def lift(cik, go_live, k, quarterly, sic):
    series = quarterly.get(cik, {})
    i = ORDER.index(go_live)
    after = [p for p in ORDER[i:i + k] if p in series]
    pairs = [(p, (p[0] - 1, p[1])) for p in after if (p[0] - 1, p[1]) in series]
    if not pairs:
        return {"cik": cik, "error": "no matching year-ago quarters"}
    own = st.mean(series[a] - series[b] for a, b in pairs)
    code = sic.get(str(cik), {}).get("sic")
    peers = [c for c in quarterly if c != cik and sic.get(str(c), {}).get("sic") == code]
    peer_chg = []
    for a, b in pairs:
        d = [quarterly[c][a] - quarterly[c][b] for c in peers if a in quarterly[c] and b in quarterly[c]]
        if len(d) >= 5:
            peer_chg.append(st.median(d))
    peer = st.mean(peer_chg) if len(peer_chg) == len(pairs) else None
    # noise comes from the pre-period only, so the shift being tested cannot inflate it
    sd, dof = residual_sd({p: v for p, v in series.items() if ORDER.index(p) < i}, return_dof=True)
    net = own - (peer or 0.0)
    # same-quarter YoY differences have noise sd*sqrt(2); averaging n of them divides by sqrt(n)
    # t multiplier because the noise estimate rests on only a few pre-period quarters
    band = t95(dof) * sd * math.sqrt(2.0 / len(pairs)) if sd else None
    return {
        "cik": cik, "name": sic.get(str(cik), {}).get("name"), "sic": code,
        "quarters_compared": [f"{a[0]}Q{a[1]} vs {b[0]}Q{b[1]}" for a, b in pairs],
        "dso_change_days": round(own, 1),
        "peer_median_change_days": None if peer is None else round(peer, 1),
        "peer_count": len(peers),
        "net_change_days": round(net, 1),
        "noise_band_95_days": None if band is None else round(band, 1),
        "noise_dof": dof,
        "verdict": ("not enough history" if band is None else
                    "real drop" if net < -band else "real rise" if net > band else "inside noise"),
        "min_detectable_with_k_quarters": None if sd is None else round(min_detectable(sd, k), 1),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cik", type=int, nargs="+", required=True)
    ap.add_argument("--go-live", required=True)
    ap.add_argument("--quarters", type=int, default=4)
    a = ap.parse_args()
    sic = json.load(open(os.path.join(HERE, "data", "sic.json")))
    quarterly = build_quarterly(sic)
    for c in a.cik:
        print(json.dumps(lift(c, parse_q(a.go_live), a.quarters, quarterly, sic), indent=2))


if __name__ == "__main__":
    main()
