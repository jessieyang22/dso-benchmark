"""Run every benchmark and write results/ (CSV tables + summary.json)."""
import csv
import json
import os
import statistics as st
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dso import (HERE, build_annual, build_quarterly, division, min_detectable,  # noqa: E402
                 quantiles, residual_sd, size_band)

RES = os.path.join(HERE, "results")
LIFT = 12  # days of DSO reduction to value


def write_csv(name, header, rows):
    with open(os.path.join(RES, name), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def r1(x):
    return round(x, 1)


def main():
    os.makedirs(RES, exist_ok=True)
    sic = json.load(open(os.path.join(HERE, "data", "sic.json")))
    annual = build_annual(sic)
    quarterly = build_quarterly(sic)
    a25 = annual[2025]
    summary = {"companies_cy2025": len(a25)}

    # 1. Benchmarks by division, by 4-digit SIC (n >= 15), and by size band
    def bench(groups, min_n):
        rows = []
        for g, items in sorted(groups.items()):
            if len(items) < min_n:
                continue
            ds = [d for d, _, _ in items]
            p25, p50, p75 = quantiles(ds)
            rev = sum(r for _, r, _ in items)
            ar = sum(a for _, _, a in items)
            rows.append([g, len(items), r1(p25), r1(p50), r1(p75), r1(ar / rev * 365),
                         round(rev / 1e9, 1), round(ar / 1e9, 1),
                         round(LIFT / 365 * rev / 1e9, 1), r1(LIFT / p50 * 100)])
        return rows
    hdr = ["group", "companies", "dso_p25", "dso_median", "dso_p75", "dso_revenue_weighted",
           "revenue_bn", "receivables_bn", "cash_freed_by_12_days_bn", "12_days_as_pct_of_median_dso"]
    by_div, by_sic, by_size = defaultdict(list), defaultdict(list), defaultdict(list)
    for cik, v in a25.items():
        info = sic[str(cik)]
        by_div[division(info["sic"])].append(v)
        by_sic[f'{info["sic"]} {info["sicDescription"]}'].append(v)
        by_size[size_band(v[1])].append(v)
    allrows = bench({"All in-scope companies": list(a25.values())}, 1)
    write_csv("dso_by_division_cy2025.csv", hdr, allrows + bench(by_div, 10))
    sic_rows = sorted(bench(by_sic, 15), key=lambda r: -r[3])
    write_csv("dso_by_sic_cy2025.csv", hdr, sic_rows)
    write_csv("dso_by_size_cy2025.csv", hdr, bench(by_size, 1))
    summary["overall"] = dict(zip(hdr, allrows[0]))

    # 2. Cash value of a 12-day cut by size band (median company in each band)
    val_rows = []
    for band, items in sorted(by_size.items()):
        revs = sorted(r for _, r, _ in items)
        med_rev = st.median(revs)
        val_rows.append([band, len(items), round(med_rev / 1e6, 1),
                         round(LIFT / 365 * med_rev / 1e6, 2)])
    write_csv("cash_value_12_days_by_size.csv",
              ["size_band", "companies", "median_revenue_m", "cash_freed_by_12_days_m"], val_rows)

    # 3. How much does DSO move on its own? Annual YoY change CY2024 -> CY2025
    both = [c for c in a25 if c in annual[2024]]
    chg = [a25[c][0] - annual[2024][c][0] for c in both]
    # industry-adjusted: subtract the median change of the company's 4-digit SIC (n >= 10)
    sic_chg = defaultdict(list)
    for c, x in zip(both, chg):
        sic_chg[sic[str(c)]["sic"]].append(x)
    adj = [x - st.median(sic_chg[sic[str(c)]["sic"]]) for c, x in zip(both, chg)
           if len(sic_chg[sic[str(c)]["sic"]]) >= 10]
    p25, p50, p75 = quantiles(chg)
    yoy = {
        "companies": len(both),
        "median_change_days": r1(p50), "p25": r1(p25), "p75": r1(p75),
        "share_moved_12plus_either_way": r1(100 * sum(abs(x) >= LIFT for x in chg) / len(chg)),
        "share_fell_12plus": r1(100 * sum(x <= -LIFT for x in chg) / len(chg)),
        "share_rose_12plus": r1(100 * sum(x >= LIFT for x in chg) / len(chg)),
        "industry_adjusted_companies": len(adj),
        "industry_adjusted_share_fell_12plus": r1(100 * sum(x <= -LIFT for x in adj) / len(adj)),
    }
    yoy_size = []
    for band in sorted(by_size):
        xs = [a25[c][0] - annual[2024][c][0] for c in both if size_band(a25[c][1]) == band]
        yoy_size.append([band, len(xs), r1(st.median(xs)),
                         r1(100 * sum(abs(x) >= LIFT for x in xs) / len(xs)),
                         r1(100 * sum(x <= -LIFT for x in xs) / len(xs))])
    write_csv("yoy_dso_change_by_size.csv",
              ["size_band", "companies", "median_change_days", "share_moved_12plus_pct",
               "share_fell_12plus_pct"], yoy_size)
    # same thing, but as a share of the starting DSO (a 12-day cut means more at 30 days than at 90)
    rel = [(a25[c][0] - annual[2024][c][0]) / annual[2024][c][0] for c in both]
    yoy["share_fell_by_20pct_or_more"] = r1(100 * sum(x <= -0.2 for x in rel) / len(rel))
    summary["yoy_cy2024_to_cy2025"] = yoy

    # 4. Quarterly noise and the smallest lift you can prove from the books
    sds = []
    for cik, series in quarterly.items():
        sd = residual_sd(series)
        if sd is not None:
            sds.append((cik, sd, st.median(series.values())))
    sd_vals = [s for _, s, _ in sds]
    p25, p50, p75 = quantiles(sd_vals)
    mde_rows = []
    for k in (1, 2, 4, 6, 8):
        m = [min_detectable(s, k) for s in sd_vals]
        mde_rows.append([k, r1(quantiles(m)[1]),
                         r1(100 * sum(x <= LIFT for x in m) / len(m))])
    write_csv("min_detectable_lift.csv",
              ["quarters_before_and_after", "median_min_detectable_drop_days",
               "share_of_companies_where_12_days_is_detectable_pct"], mde_rows)
    # same-quarter YoY change in quarterly DSO (seasonality cancels)
    sq = []
    for cik, series in quarterly.items():
        for (y, q), v in series.items():
            if (y - 1, q) in series:
                sq.append(v - series[(y - 1, q)])
    summary["quarterly"] = {
        "companies_with_noise_estimate": len(sds),
        "residual_sd_days_p25": r1(p25), "residual_sd_days_median": r1(p50),
        "residual_sd_days_p75": r1(p75),
        "same_quarter_yoy_pairs": len(sq),
        "same_quarter_yoy_share_moved_12plus": r1(100 * sum(abs(x) >= LIFT for x in sq) / len(sq)),
        "min_detectable": mde_rows,
    }
    # noise relative to DSO level
    lvl = defaultdict(list)
    for _, s, d in sds:
        lvl["a. under 30" if d < 30 else "b. 30-45" if d < 45 else "c. 45-60" if d < 60
            else "d. 60-90" if d < 90 else "e. 90+"].append(s)
    write_csv("noise_by_dso_level.csv", ["median_quarterly_dso", "companies", "median_residual_sd_days"],
              [[k, len(v), r1(st.median(v))] for k, v in sorted(lvl.items())])
    # 5. Placebo: pretend every company went live on 2025Q1 (none did). How often would a
    #    naive "DSO fell 12+ days" rule call a win, vs the seasonal + peer + noise test?
    from lift import lift
    verdicts, naive = defaultdict(int), 0
    tested = 0
    for cik in quarterly:
        r = lift(cik, (2025, 1), 4, quarterly, sic)
        if "error" in r or r["verdict"] == "not enough history":
            continue
        tested += 1
        verdicts[r["verdict"]] += 1
        naive += r["dso_change_days"] <= -LIFT
    summary["placebo_go_live_2025Q1"] = {
        "companies_tested": tested,
        "naive_rule_fell_12plus_pct": r1(100 * naive / tested),
        "controlled_test_real_drop_pct": r1(100 * verdicts["real drop"] / tested),
        "controlled_test_real_rise_pct": r1(100 * verdicts["real rise"] / tested),
        "controlled_test_inside_noise_pct": r1(100 * verdicts["inside noise"] / tested),
    }
    json.dump(summary, open(os.path.join(RES, "summary.json"), "w"), indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
