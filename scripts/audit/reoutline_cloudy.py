"""Redo today's outline (and its photo) for dams whose outline shows much less water than measured, using the
cloud-retry rule in ris.scene.water_now. Offline-safe list from data/benchmark/map_audit.csv (outline_area < 0.9)."""
import sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2])); warnings.filterwarnings("ignore")
import pandas as pd  # noqa: E402
from ris import catalog, scene, water  # noqa: E402

ids = sys.argv[1:] or list(pd.read_csv("data/benchmark/map_audit.csv").query("outline_area < 0.9").rid)
for rid in ids:
    try:
        res = catalog.get_reservoir(int(rid[4:]))
        o = scene.water_now(res, refresh=True) or {}
        water.day_photo(res, o["sensor"], o["date"])
        print(rid, o.get("date"), "seen", o.get("seen_km2"), "of", o.get("area_km2"), "share", o.get("seen_share"), flush=True)
    except Exception as e:  # noqa: BLE001
        print(rid, "FAIL", type(e).__name__, str(e)[:120], flush=True)
