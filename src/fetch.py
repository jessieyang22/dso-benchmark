"""Download SEC XBRL frames (AR and revenue) and SIC codes for every filer.

All data comes from SEC EDGAR public APIs on data.sec.gov (no key needed).
Raw responses are cached under data/raw/ and are not committed.
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
import subprocess

UA = "dso-benchmark research script"
BASE = "https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/{period}.json"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(HERE, "data", "raw")

AR_TAGS = ["AccountsReceivableNetCurrent"]
REV_TAGS = [
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
]
INSTANTS = [f"CY{y}Q{q}I" for y in (2023, 2024, 2025, 2026) for q in (1, 2, 3, 4)
            if not (y == 2026 and q == 4)]
QUARTERS = [f"CY{y}Q{q}" for y in (2023, 2024, 2025, 2026) for q in (1, 2, 3, 4)
            if not (y == 2026 and q == 4)]
YEARS = ["CY2023", "CY2024", "CY2025"]


def fetch_bytes(url):
    """GET with curl (uses the system trust store), retrying on errors."""
    for attempt in range(4):
        r = subprocess.run(["curl", "-s", "-A", UA, "-w", "\\n%{http_code}", url],
                           capture_output=True)
        body, _, code = r.stdout.rpartition(b"\n")
        if code == b"200":
            time.sleep(0.3)
            return body
        if code == b"404":
            return b'{"data": []}'
        # 429 means the SEC rate limit tripped; back off for a full minute
        time.sleep(60 if code == b"429" else 2 * (attempt + 1))
    raise RuntimeError(f"failed {url}")


def get(url, path):
    if os.path.exists(path):
        return
    body = fetch_bytes(url)
    with open(path, "wb") as f:
        f.write(body)


def fetch_frames():
    os.makedirs(os.path.join(RAW, "frames"), exist_ok=True)
    jobs = [(t, p) for t in AR_TAGS for p in INSTANTS]
    jobs += [(t, p) for t in REV_TAGS for p in QUARTERS + YEARS]
    for tag, period in jobs:
        get(BASE.format(tag=tag, period=period),
            os.path.join(RAW, "frames", f"{tag}_{period}.json"))
    print(f"frames: {len(jobs)} files")


def fetch_sic():
    """SIC code per CIK from the submissions API, for CIKs that report AR."""
    # Only CIKs that can enter the annual panel (AR reported and revenue >= $10M)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from dso import MIN_ANNUAL_REV, load_frame, revenue
    ciks = set()
    for y in (2023, 2024, 2025):
        rev = revenue(f"CY{y}")
        ciks |= {c for c in load_frame("AccountsReceivableNetCurrent", f"CY{y}Q4I")
                 if rev.get(c, 0) >= MIN_ANNUAL_REV}
    out_path = os.path.join(HERE, "data", "sic.json")
    sic = json.load(open(out_path)) if os.path.exists(out_path) else {}
    todo = sorted(c for c in ciks if str(c) not in sic)
    print(f"sic: {len(ciks)} ciks, {len(todo)} to fetch")
    def one(cik):
        url = f"https://data.sec.gov/submissions/CIK{cik:010d}.json"
        try:
            d = json.loads(fetch_bytes(url))
            return cik, {"sic": d.get("sic"), "sicDescription": d.get("sicDescription"),
                         "name": d.get("name"), "exchanges": d.get("exchanges")}
        except Exception as e:
            return cik, {"sic": None, "error": str(e)[:80]}

    # 2 workers keep us well under the SEC's 10 requests per second limit
    with ThreadPoolExecutor(max_workers=2) as ex:
        for i, (cik, rec) in enumerate(ex.map(one, todo)):
            sic[str(cik)] = rec
            if i % 500 == 0:
                print(i, flush=True)
                json.dump(sic, open(out_path, "w"))
    json.dump(sic, open(out_path, "w"))


if __name__ == "__main__":
    fetch_frames()
    if "--sic" in sys.argv:
        fetch_sic()
