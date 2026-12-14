# dso-benchmark

What is a 12-day cut in DSO worth, and how do you prove one happened?

This repo builds days sales outstanding (DSO) benchmarks for 2,289 US public companies from SEC XBRL data, values a 12-day reduction in cash terms, measures how much DSO moves on its own, and ships a small before/after checker that strips out seasonality and industry-wide moves.

## Why this exists

[Rex](https://www.rex.inc) (YC Summer 2026, San Francisco, founders Merlin Kafka and Lewis Blackwood) runs accounts receivable and order-to-cash as a managed AI service. AI agents and finance experts handle collections, the shared AR inbox, customer portals, disputes, and cash application inside the customer's ERP ([YC profile](https://www.ycombinator.com/companies/rex-inc)). Rex's site says customers typically see about a 12-day DSO improvement and that pricing is outcome-based.

Outcome-based pricing on DSO needs two things. One is a fair benchmark for where a customer starts. The other is a way to tell a real improvement from the normal swing in the number. This repo is a public starting point for both. It is independent work and does not use or test Rex's product.

## Data

- Source: SEC EDGAR [XBRL frames API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) (`data.sec.gov/api/xbrl/frames`), which returns one value per filer for a tag and calendar period, and the EDGAR submissions API for each filer's SIC code. SEC EDGAR data is public and free to reuse.
- Pulled December 14, 2026. `python3 src/fetch.py --sic` downloads it again. Raw frames are not committed. `data/sic.json` (SIC code per CIK) is committed.
- Receivables: `AccountsReceivableNetCurrent` at each calendar quarter end, Q1 2023 to Q3 2026.
- Revenue: the first available of `RevenueFromContractWithCustomerExcludingAssessedTax`, `Revenues`, `RevenueFromContractWithCustomerIncludingAssessedTax`, and `SalesRevenueNet`, for calendar years 2023 to 2025 and standalone calendar quarters.
- DSO = period-end receivables / period revenue x days in period (365 for a year, 91.3 for a quarter).
- Scope. Finance, insurance, and real estate (SIC 6000 to 6799) are dropped because their receivables are loans or premiums. Companies need at least $10M of annual revenue ($2.5M a quarter), and DSO must be between 1 and 365 days.

## Results

### 1. Benchmarks (calendar 2025, 2,289 companies)

| Group | Companies | DSO p25 | Median | p75 |
|---|---|---|---|---|
| All in scope | 2,289 | 28.2 | 48.4 | 69.8 |
| Manufacturing | 1,080 | 35.5 | 53.2 | 72.6 |
| Services | 628 | 27.9 | 51.2 | 77.6 |
| Transportation, communications, utilities | 243 | 23.7 | 39.8 | 57.5 |
| Retail trade | 127 | 3.7 | 7.8 | 17.7 |

By industry (4-digit SIC with 15+ companies), prepackaged software sits at a median of 63.8 days (165 companies) and pharmaceuticals at 67.6 (129). Full tables are in `results/dso_by_division_cy2025.csv`, `results/dso_by_sic_cy2025.csv`, and `results/dso_by_size_cy2025.csv`.

### 2. What 12 days is worth

Cash freed = 12 / 365 x annual revenue. For the median company in each size band:

| Revenue band | Companies | Median revenue | Cash freed by 12 days |
|---|---|---|---|
| $10M to $100M | 492 | $35.8M | $1.2M |
| $100M to $1B | 745 | $395.3M | $13.0M |
| $1B to $10B | 803 | $2.7B | $90.1M |
| $10B+ | 249 | $21.5B | $705.4M |

At the overall median DSO of 48.4 days, 12 days is a 24.8% cut.

### 3. DSO moves a lot on its own

From calendar 2024 to 2025 (2,170 companies with both years), the median change was +0.5 days. But 23.5% of companies moved 12 or more days in one direction or the other. 12.1% fell 12+ days and 11.3% rose 12+ days.

| Revenue band | Companies | Moved 12+ days | Fell 12+ days |
|---|---|---|---|
| $10M to $100M | 409 | 49.6% | 24.0% |
| $100M to $1B | 727 | 25.3% | 14.2% |
| $1B to $10B | 787 | 12.7% | 6.5% |
| $10B+ | 247 | 8.9% | 4.5% |

Smaller companies swing far more, because one large customer paying late or early moves the whole number.

### 4. Quarterly noise and the smallest provable lift

For each company I removed its average DSO and its quarter-of-year pattern, then took the standard deviation of what was left. The median is 5.1 days (p25 2.7, p75 10.0). Noise grows with the DSO level, from 2.8 days for companies under 30 days DSO to 18.3 days for companies above 90.

| Quarters compared before and after | Median smallest detectable drop | Companies where 12 days is detectable |
|---|---|---|
| 1 | 14.3 days | 42.8% |
| 2 | 10.1 days | 57.7% |
| 4 | 7.1 days | 70.4% |
| 8 | 5.0 days | 79.7% |

So for most companies, one quarter of data cannot separate a 12-day gain from noise. Four quarters can for about 70%.

### 5. Placebo test

I pretended all 1,808 companies with enough history went live on a new AR process in Q1 2025, a made-up date. A plain "DSO fell 12+ days year over year" rule calls 6.7% of them wins. The controlled check in `src/lift.py` (same-quarter comparison, minus the median change of SIC peers, against the company's own pre-period noise) flags 4.9% as real drops and 9.7% as real rises. The rest (85.5%) sit inside noise. The flagged ones likely reflect other causes, like mix shifts, acquisitions, or factoring, which is why any outcome contract also needs a named baseline.

## How to run

```bash
python3 src/fetch.py --sic      # about 90 frame files plus ~3,000 SIC lookups (rate limited)
python3 src/analyze.py          # writes results/*.csv and results/summary.json
python3 src/lift.py --cik 1800 796343 --go-live 2025Q1 --quarters 4
python3 -m pytest -q tests
```

`src/lift.py` prints the company's DSO change, the peer median change, the net change, the 95% noise band, and a verdict (`real drop`, `real rise`, or `inside noise`). `results/lift_examples.json` is a sample run.

## Limits

- Public companies only. Private mid-market companies, where an AR service would most likely start, are not in EDGAR.
- Q4 is mostly missing from the quarterly panel because most filers report Q4 only inside the annual 10-K, not as a standalone quarter. Annual DSO uses year-end receivables over full-year revenue.
- XBRL frames map fiscal periods to the nearest calendar period, so fiscal years that end far from a calendar quarter are approximate.
- Year-end DSO uses one balance-sheet date. An average of monthly receivables (what an AR team would use internally) is smoother.
- The noise estimate in `lift.py` rests on two pre-period years, so it uses a Student t multiplier and is wide.
- Receivables in XBRL are net of allowance and include all trade receivables, not only invoices an AR team works.

## License

MIT for the code. SEC EDGAR data is public.
