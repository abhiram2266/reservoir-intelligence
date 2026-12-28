"""Data-availability check, analysis level, and evidence-based suggestions."""
from __future__ import annotations

from typing import Any

LEVELS = {
    1: "Level 1 - Satellite monitoring",
    2: "Level 2 - Hydrological assessment",
    3: "Level 3 - Sediment inflow assessment",
    4: "Level 4 - Spatial sedimentation assessment",
}


def availability(results: dict[str, Any]) -> dict[str, Any]:
    water = results.get("water_stats") or {}
    lv = results.get("levels_info") or {}
    pairs = results.get("pairs_count", 0)
    srcs = {k: v.get("status") for k, v in (lv.get("sources") or {}).items()}
    items = [
        {"data": "Satellite images (Landsat, Sentinel-2)", "status": "available" if water.get("usable_dates") else "missing",
         "detail": f"{water.get('usable_dates', 0)} usable dates, {water.get('first_year', '-')}-{water.get('last_year', '-')}"},
        {"data": "Water levels", "status": "available" if results.get("levels_count") else "missing",
         "detail": ", ".join(f"{k}: {v}" for k, v in srcs.items()) or "not checked"},
        {"data": "Image-level pairs for storage curves", "status": "available" if pairs >= 16 else ("limited" if pairs else "missing"),
         "detail": f"{pairs} pairs"},
        {"data": "Rainfall (CHIRPS / ERA5-Land)", "status": "available" if results.get("rain_days") else "missing",
         "detail": f"{results.get('rain_days', 0)} days"},
        {"data": "Catchment (HydroBASINS)", "status": "available" if results.get("catchment_km2") else "missing",
         "detail": f"{results.get('catchment_km2', 0):,.0f} km²" if results.get("catchment_km2") else ""},
        {"data": "Official capacity (Global Dam Watch)", "status": "available" if results.get("original_capacity_mcm") else "missing",
         "detail": f"{results.get('original_capacity_mcm')} MCM" if results.get("original_capacity_mcm") else ""},
        {"data": "River discharge (gauge)", "status": "missing", "detail": "not connected yet (Level 3)"},
        {"data": "Measured sediment concentration", "status": "missing", "detail": "not connected yet (Level 3)"},
        {"data": "Bathymetric survey", "status": "missing", "detail": "not connected yet (Level 4)"},
    ]
    level = 2 if (results.get("levels_count") and pairs >= 16 and results.get("rain_days")) else 1
    return {"items": items, "level": level, "level_name": LEVELS[level]}


def recommendations(r: dict[str, Any]) -> list[dict[str, str]]:
    """Plain-language suggestions, each tied to the evidence that triggered it."""
    out: list[dict[str, str]] = []
    bed = r.get("bed_change")
    if bed and bed.get("high_cells_near_inlet"):
        out.append({"text": "Prioritise a bathymetric (boat) survey near the main river inlet.",
                    "evidence": f"{bed['high_cells_near_inlet']} grid cells near an inlet show the exposed bed rising more than 2 m "
                                f"between {bed['old_era']} and {bed['new_era']} (satellite, measured in the drawdown zone)."})
    sat = (r.get("forecast") or {}).get("lines", {}).get("satellite")
    if sat and sat["rate"]["rate"] > 0:
        out.append({"text": "Storage is being lost in the satellite-observed level range; confirm with the next official capacity survey.",
                    "evidence": f"Satellite trend: about {sat['rate']['rate']:.1f} MCM per year lost (lower bound)."})
    subs = r.get("top_subbasin")
    if subs and (subs.get("share_pct") or 0) >= 20:
        out.append({"text": "Investigate soil conservation in the highest-eroding sub-basin (rank 1 on the sources page).",
                    "evidence": f"It produces about {subs['share_pct']:.0f}% of modelled soil loss in the catchment (RUSLE model)."})
    ev = r.get("turbidity_events")
    if ev and ev.get("events_with_images", 0) >= 3 and ev.get("typical_change_between_images") is not None \
            and ev.get("median_rise", 0) > ev["typical_change_between_images"]:
        out.append({"text": "Monitor the main inlet after heavy rain; muddy inflow follows storms.",
                    "evidence": f"After {ev['events_with_images']} heavy-rain events the muddiness indicator rose by a median of "
                                f"{ev['median_rise']:.3f}, more than its usual change between images "
                                f"({ev['typical_change_between_images']:.3f}). Indicator only, not calibrated."})
    if r.get("upstream_dams_count", 0) >= 3:
        out.append({"text": "Account for upstream dams when estimating sediment inflow.",
                    "evidence": f"{r['upstream_dams_count']} dams lie upstream and trap part of the sediment before it arrives."})
    if not r.get("levels_count"):
        out.append({"text": "Add water-level data to unlock storage-loss and bed-change analysis.",
                    "evidence": "No water levels found (upload a CSV, or add a free DAHITI key / NASA Earthdata login)."})
    out.append({"text": "Do not plan desilting from this dashboard alone.",
                "evidence": "Satellite and model results guide where to look; physical decisions need field surveys."})
    return out
