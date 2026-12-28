"""Download every CWC weekly reservoir bulletin and build data/official/cwc_weekly.parquet."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ris import cwcweekly  # noqa: E402

if __name__ == "__main__":
    if "--parse-only" not in sys.argv:
        print("new files:", cwcweekly.download(lambda m: print(m, flush=True)), flush=True)
    t = cwcweekly.build_table()
    print(f"rows {len(t)}, reservoirs {t.name.nunique()}, {t.date.min().date()} .. {t.date.max().date()}")
    print("CWC-WEEKLY DONE", flush=True)
