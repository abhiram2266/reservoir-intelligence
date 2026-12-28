"""Redraw today's water outline wherever the image chosen for it changes (after a change of the picking rule)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ris import catalog, scene, store  # noqa: E402


def main() -> None:
    n = 0
    for rid in store.processed_ids():
        old = store.read_json(rid, "water_now")
        if not rid.startswith("gdw-") or not old:
            continue
        try:
            new = scene.water_now(catalog.get_reservoir(int(rid.split("-")[1])))
        except Exception as e:  # noqa: BLE001
            print(f"{rid}: failed {type(e).__name__}: {str(e)[:120]}", flush=True)
            continue
        if new and new.get("date") != old.get("date"):
            n += 1
            print(f"{rid}: {old['date']} ({old['area_km2']} km2) -> {new['date']} ({new['area_km2']} km2)", flush=True)
    print(f"REFRESH-OUTLINES DONE, {n} changed", flush=True)


if __name__ == "__main__":
    main()
