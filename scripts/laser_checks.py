"""Run the ICESat-2 checks (storage curve, gauge datum, depth-map bed) for every reservoir with laser data."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ris import catalog, validate  # noqa: E402

if __name__ == "__main__":
    for p in sorted(validate.DATA.glob("gdw-*.parquet")):
        gid = int(p.stem.split("-")[1])
        res = catalog.get_reservoir(gid)
        try:
            c = validate.icesat2_curve(res) or {}
            fx = validate.laser_fix(res) or {}
            b = validate.icesat2_bed(res) or {}
        except Exception as e:  # noqa: BLE001
            print(f"{p.stem} {res.name}: FAILED {type(e).__name__}: {e}")
            continue
        dat = c.get("datum") or {}
        print(f"{p.stem:10} {res.name[:28]:28} curve: " +
              (f"{c['median_abs_error_m']:.2f} m (bias {c['bias_m']:+.2f}, {c['passes']} passes)" if c.get("usable")
               else c.get("reason", "-")) +
              (f" | datum {dat['offset_m']:+.2f} m" if dat else "") +
              (f" | bed {b['all']['median_abs_error_m']} m" if b.get("usable") else "") +
              (f" | deep fix {fx['points']} pts, {fx['median_gap_m']:+} m" if fx.get("applied") else ""))
