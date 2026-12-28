"""Check every analysed reservoir for new satellite images once (the server also does this daily).

    python scripts/monitor.py              # all analysed reservoirs
    python scripts/monitor.py --ids 343    # just these
    python scripts/monitor.py --ids 343 --rewind 30
        # test: forget the last 30 days of images first, so the check finds them again as "new"
        # and draws the change map (the record ends up exactly as before)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ris import catalog, monitor, scene, store, water  # noqa: E402


def rewind(res, days: int) -> None:
    import pandas as pd
    raw = store.read_df(res.id, "water_raw", ["date"])
    raw = raw[raw.date <= raw.date.max() - pd.Timedelta(days=days)]
    store.write_df(res.id, "water_raw", raw)
    store.write_df(res.id, "water", water.clean_series(raw))
    old = scene.water_now(res, refresh=True)
    print(f"{res.id}: rewound to {raw.date.max().date()}, outline of {old['date']} ({old['area_km2']} km2)", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*", type=int, default=[])
    ap.add_argument("--rewind", type=int, default=0, help="test: forget this many recent days first")
    a = ap.parse_args()
    if a.ids:
        for gid in a.ids:
            res = catalog.get_reservoir(gid)
            if a.rewind:
                rewind(res, a.rewind)
            print(f"gdw-{gid}:", monitor.check(res).get("message"), flush=True)
            ch = store.read_json(res.id, "water_change")
            if ch:
                print(f"  {ch['from_date']} -> {ch['to_date']}: {ch['from_km2']} -> {ch['to_km2']} km2 "
                      f"({ch['change_km2']:+} km2), exposed {ch['exposed_km2']} km2, flooded {ch['flooded_km2']} km2")
    else:
        print(monitor.check_all(log=lambda m: print(m, flush=True)))


if __name__ == "__main__":
    main()
