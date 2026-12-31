import numpy as np
import pandas as pd

from ris import catalog, erosion, forecast, levels, rainfall, turbidity, water


def test_search_finds_major_dams():
    assert catalog.search("Mettur", 3).iloc[0].display_name.startswith("Mettur")
    assert catalog.search("Mettur dam", 3).iloc[0].display_name.startswith("Mettur")
    assert "Bhakra" in catalog.search("bhakra", 3).iloc[0].display_name
    m = catalog.get_reservoir(367)
    assert m.attrs["cap_mcm"] == 2708.8 and m.polygon is not None


def test_level_alignment_removes_datum_offset():
    d = pd.date_range("2023-01-01", periods=30, freq="7D")
    a = pd.DataFrame({"date": d, "level_m": np.linspace(230, 240, 30), "level_unc_m": .1, "source": "A"})
    b = a.iloc[5:20].copy()
    b["level_m"] = b.level_m - 12.3      # same water, different height reference
    b["source"] = "B"
    merged, notes = levels.align_sources([b, a])
    assert notes[1]["role"] == "aligned" and abs(notes[1]["offset_m"] + 12.3) < 1e-9 or \
        abs(notes[1]["offset_m"] - 12.3) < 1e-9
    assert np.allclose(merged.sort_values("date").level_m, a.level_m)


def test_unalignable_source_is_not_mixed():
    a = pd.DataFrame({"date": pd.date_range("2023-01-01", periods=10), "level_m": 1.0, "level_unc_m": 0, "source": "A"})
    b = pd.DataFrame({"date": pd.date_range("1999-01-01", periods=5), "level_m": 50.0, "level_unc_m": 0, "source": "B"})
    merged, notes = levels.align_sources([a, b])
    assert (merged.source == "A").all() and "not used" in notes[1]["role"]


def test_parse_upload_feet_and_names():
    df = levels.parse_upload("Date,Water Level (ft)\n2024-01-01,100\n2024-01-02,101\n")
    assert np.isclose(df.level_m.iloc[0], 30.48)


def test_pairing_tolerance():
    areas = pd.DataFrame({"date": pd.to_datetime(["2024-01-01", "2024-02-01"]), "area_km2": [10, 11],
                          "sensor": "S2", "clear_frac": 1.0})
    lv = pd.DataFrame({"date": pd.to_datetime(["2024-01-02", "2024-02-20"]), "level_m": [5, 6], "source": "SWOT"})
    p = levels.pair_with_areas(areas, lv, max_days=2)
    assert len(p) == 1 and p.level_m.iloc[0] == 5


def test_heavy_rain_events_declustered():
    d = pd.date_range("2000-01-01", periods=400)
    r = np.where(np.arange(400) % 3 == 0, 5.0, 0.0)
    r[100] = r[101] = 80
    r[103] = 70
    r[300] = 90
    ev = rainfall.heavy_rain_events(pd.DataFrame({"date": d, "rain_mm": r}), pct=99)
    assert len(ev) == 2      # the 100-103 spell counts once


def test_clean_series_dedup_and_outlier():
    d = pd.date_range("2020-01-01", periods=60, freq="5D")
    ts = pd.DataFrame({"date": d, "sensor": "L8", "area_km2": 100.0, "area_visible_km2": 90,
                       "clear_frac": 0.9, "usable": True})
    ts.loc[30, "area_km2"] = 10.0                       # glitch
    dup = ts.iloc[[5]].assign(sensor="S2", area_km2=101.0)
    empty = pd.DataFrame(columns=["date", "sensor", "area_km2", "area_visible_km2", "clear_frac", "usable"])
    c = water.clean_series(pd.concat([empty, ts, dup]))
    assert c.date.is_unique and 10.0 not in c.area_km2.values
    assert c[c.date == d[5]].sensor.iloc[0] == "S2"


def test_brune_and_sdr():
    te = erosion.brune_trap_efficiency(2708.8, 207.613 * 31.5576)   # Mettur-like numbers
    assert 0.9 < te < 0.97
    assert 0.1 < erosion.delivery_ratio(42979) < 0.3


def test_forecast_lines():
    change = pd.DataFrame([{"from_era": "a", "to_era": "b", "loss_mcm": 50.0, "loss_p05_mcm": 30.0,
                            "loss_p95_mcm": 70.0, "years_between": 10.0, "mid_year": 2020.0,
                            "base_mid_year": 2010.0, "loss_rate_mcm_per_year": 5.0,
                            "level_lo_m": 220.0, "level_hi_m": 235.0}])
    fc = forecast.build(change, None, None, 2700, 1934, 2026)
    p = pd.DataFrame(fc["lines"]["satellite"]["normal"])
    assert np.isclose(p[p.year == 2030].loss_mcm.iloc[0], 50 + 5 * 10)
    assert forecast.threshold_year(2700, 1934, 5.0, 80) == 1934 + 540 / 5


def test_turbidity_event_pairing():
    nd = pd.DataFrame({"date": pd.to_datetime(["2024-05-01", "2024-05-20", "2024-06-05", "2024-06-12"]),
                       "zone": "inlet 1", "ndti": [-0.2, -0.18, 0.05, -0.1], "sensor": "S2", "pixels": 100})
    ev = pd.DataFrame({"date": pd.to_datetime(["2024-06-01"]), "rain_3day_mm": [120.0]})
    pe = turbidity.pair_events(nd, ev, "inlet 1")
    assert len(pe) == 1 and pe.rise.iloc[0] > 0.2


def test_swot_consistency_filter_drops_off_track_readings():
    import pandas as pd
    from ris.levels import consistent
    dates = pd.date_range("2024-01-01", periods=12, freq="5D")
    lv = [224.0 + 0.1 * i for i in range(12)]
    lv[5] = 236.0                        # swath that also caught the river upstream
    df = pd.DataFrame({"date": dates, "level_m": lv, "level_unc_m": 0.01, "source": "SWOT"})
    out = consistent(df)
    assert len(out) == 11 and out.level_m.max() < 226


def test_cea_name_split_and_validation():
    import numpy as np
    import pandas as pd
    from ris.official import _name_of
    from ris.storage import Curve, validate_official
    assert _name_of("METTUR Tamil Nadu") == "METTUR"
    assert _name_of("SARDAR SAROVAR Gujarat") == "SARDAR SAROVAR"
    assert _name_of("RIHAND Uttar Pradesh") == "RIHAND"
    # a reservoir with constant area 50 km2: storage grows 50 MCM per metre
    c = Curve("2020-2029", 2020, 2029, np.array([0.0, 50.0]), 220.0, 240.0, 100, 1.0)
    days = pd.date_range("2021-01-01", periods=60, freq="7D")
    lv = np.linspace(215, 240, 60)
    off = pd.DataFrame({"date": days, "level_m": lv, "live_storage_mcm": (lv - 211) * 50})
    s, d = validate_official(c, off)
    assert abs(s["bias_mcm"]) < 1 and s["error_pct_of_range"] < 1


def test_wet_dry_split_recovers_level():
    import numpy as np
    from ris.waterline import _best_split
    lo, nb = 200.0, 160                       # 0.25 m bins, 200-240 m
    z = np.random.default_rng(1).uniform(205, 235, 5000)
    level = 222.6
    wet = np.histogram(z[z < level], bins=nb, range=(lo, lo + nb * 0.25))[0]
    dry = np.histogram(z[z >= level], bins=nb, range=(lo, lo + nb * 0.25))[0]
    to_h = lambda c: [[lo + 0.25 * i, float(v)] for i, v in enumerate(c)]  # noqa: E731
    out = _best_split(to_h(wet), to_h(dry), lo)
    assert abs(out["level_m"] - level) <= 0.3 and out["error_share"] < 0.01


def test_live_capacity_bridges_short_gaps():
    import numpy as np
    import pandas as pd
    from ris import storage
    rng = np.random.default_rng(1)
    z = rng.uniform(205, 238, 200)                      # never quite reaches 200 (bottom) or 240 (top)
    a = 2.0 * (z - 190)                                 # area grows linearly: volume is analytic
    p = pd.DataFrame({"date": pd.date_range("2018-01-01", periods=200, freq="7D"), "level_m": z, "area_km2": a})
    r = storage.live_capacity(p, 200.0, 240.0, n_boot=30)
    truth = (50 ** 2 - 10 ** 2)                         # integral of 2(z-190) from 200 to 240
    assert abs(r["live_mcm"] - truth) / truth < 0.02
    assert 0.7 < r["measured_share"] < 1.0 and r["extended_mcm"] > 0
    assert storage.live_capacity(p, 150.0, 240.0, n_boot=5) is None   # mostly unobserved -> refused


def test_calibrate_split_matches_nearby_days():
    import pandas as pd
    from ris import waterline
    d = pd.date_range("2020-01-01", periods=30, freq="10D")
    split = pd.DataFrame({"date": d, "sensor": "L8", "level_m": 100.5, "level_lo_m": 100, "level_hi_m": 101,
                          "error_share": 0.0, "points": 500})
    obs = pd.DataFrame({"date": d + pd.Timedelta(days=1), "level_m": 100.0})
    s, cal = waterline.calibrate_split(split, obs)
    assert s["matched_days"] == 30 and s["bias_m"] == 0.5 and abs(cal.level_cal_m.iloc[0] - 100.0) < 1e-9


def test_dam_facts_pick_prefers_measured_evidence():
    import sys
    from ris.config import ROOT
    sys.path.insert(0, str(ROOT / "scripts"))
    from build_dam_facts import fix_units, pick
    nan = float("nan")
    assert pick(419.1, True, 2180.4, 1251, 1700) == (2180.4, "impossible")     # Mahi: satellites see 1,251 MCM of space
    assert pick(6430, True, 3485, 2857, 3105) == (3485, "too large")           # Almatti
    assert pick(604.2, False, 91.49, 91.9, nan) == (91.49, "estimated")        # Poondi: no build year in GDW
    assert pick(8722, True, 6110.9, 5687, 6010) == (8722, "gdw")               # Srisailam: register holds a revised figure
    assert pick(1100, True, 504, 583, nan) == (1100, "gdw")                    # Nizam Sagar: register below the measured space
    assert pick(270, True, nan, 200, nan) == (270, "gdw")
    assert fix_units(0.539, 539.0) == 539.0 and fix_units(97.4, 72.9) == 97.4


def test_satellite_correction_moves_toward_a_good_reading_and_ignores_none():
    from ris import satsilt
    v, lo, hi = satsilt.fuse(100, 200, 1000)             # model 100, satellites 200 MCM
    assert 100 < v < 230 and lo <= v <= hi
    assert abs(satsilt.fuse(200, 200, 1000)[0] - 200) < 10    # both agree: the answer stays there
    est = {"loss_mcm": 100.0, "dead_loss_mcm": 20.0}
    assert satsilt.correct("no-such-lake", est, 1970, 1000, 500, 2026.5, 800, None) is est        # no reading: model kept
    assert satsilt.correct("no-such-lake", est, 1970, 1000, 500, 2026.5, 800, None, "too large") is est


def test_capacity_is_total_not_usable_part():
    from ris.catalog import dam_facts
    f = dam_facts()
    assert f[6951]["cap_mcm"] == 12220 and f[1911]["cap_mcm"] == 664          # Indirasagar, Kalamwadi: two proofs each
    assert f[1883]["cap_mcm"] == 752.76
    assert 1950 not in f or f[1950]["cap_mcm"] < 600                          # Kabini: one list alone is not proof


def test_levels_use_the_current_satellite_lake():
    """Levels must be rebuilt when a dam's SWOT lake link changes (43 dams were stale on 2026-12-29)."""
    from ris import store
    stale = []
    for rid in store.processed_ids():
        s = ((store.read_json(rid, "levels_info") or {}).get("sources") or {}).get("SWOT") or {}
        link = (store.read_json(rid, "swot_lake") or {}).get("lake_id")
        if link and s.get("lake_id") != link and not str(s.get("status", "")).startswith("left out"):
            stale.append(rid)
    assert set(stale) <= {"gdw-7663"}, stale      # Mylavaram: its SWOT link is Gandikota, kept out on purpose


def test_no_lake_is_measured_far_beyond_its_own_outline():
    """Kadra once measured the Arabian Sea (9,700 km2), Mylavaram also Gandikota: areas must fit the dam's possible-water zone,
    and a dam without level/area pairs must not show storage curves from older ones."""
    from ris import store
    for rid in store.processed_ids():
        w, z = store.read_df(rid, "water"), store.read_json(rid, "zone") or {}
        if w is not None and len(w) and z.get("zone_km2"):
            assert w.area_km2.median() <= 1.3 * z["zone_km2"], (rid, w.area_km2.median(), z["zone_km2"])
        p = store.read_df(rid, "pairs")
        assert p is not None and len(p) >= 8 or not store.exists(rid, "curves"), rid


def test_same_slice_uses_only_original_tables_and_gives_sane_silt():
    """Level tables must be the original design ones (never lowered by a survey), and the slice silt must stay inside the lake."""
    from ris import catalog, satsilt, scene, store
    done = 0
    for rid, t in satsilt._tables().items():
        assert t.level_m.is_monotonic_increasing and t.live_mcm.diff().dropna().ge(-1e-6).all()
        live0 = scene._design_live(catalog.Reservoir.from_dict(store.read_json(rid, "reservoir")))
        m = satsilt.sliced(rid, live0)
        if m:
            done += 1
            assert abs(m["loss_mcm"]) < 0.6 * t.live_mcm.iloc[-1] and m["seen_share"] >= satsilt.MIN_COVER
            assert satsilt.sliced(rid, live0 * 1.2 if live0 else float(t.live_mcm.iloc[-1]) * 1.2) is None
    assert done >= 5


def test_official_gauge_is_the_zero_point():
    """A longer satellite record must not shift the official gauge (Sathanur was 2.6 m off, silt error 173 % instead of 11 %)."""
    import pandas as pd
    from ris import levels, store
    d = pd.date_range("2024-01-01", periods=60)
    sat = pd.DataFrame({"date": d, "level_m": 102.0, "level_unc_m": .1, "source": "SWOT"})
    gauge = pd.DataFrame({"date": d[:20], "level_m": 100.0, "level_unc_m": .01, "source": "CWC weekly bulletin"})
    assert abs(levels.align_sources([sat, gauge])[0].level_m - 100).max() < 1e-6
    assert abs(levels.align_sources([sat])[0].level_m - 102).max() < 1e-6
    for rid in store.processed_ids():
        al = (store.read_json(rid, "levels_info") or {}).get("alignment") or []
        assert not any(n["role"] == "aligned" and n["source"].startswith(levels.OFFICIAL) and abs(n["offset_m"]) > 0.3
                       for n in al[1:] if not al[0]["source"].startswith(levels.OFFICIAL)), rid


def test_zone_takes_in_water_seen_after_the_old_map(tmp_path, monkeypatch):
    """Lake water found beyond the 1984-2021 water map joins the boundary, and its area and box grow with it."""
    from shapely.geometry import box, shape
    from types import SimpleNamespace
    from ris import store, water
    saved = {"zone_extra": {"geojson": box(1, 0, 1.5, 1).__geo_interface__, "km2": 50}}
    monkeypatch.setattr(store, "read_json", lambda rid, n: saved.get(n))
    monkeypatch.setattr(store, "write_json", lambda rid, n, d: saved.__setitem__(n, d))
    z = water.add_extra(SimpleNamespace(id="x"), {"geojson": box(0, 0, 1, 1).__geo_interface__, "zone_km2": 100.0, "bbox": [0, 0, 1, 1]})
    assert 149 < z["zone_km2"] < 151 and z["bbox"][2] > 1.5 and shape(z["geojson"]).geom_type == "Polygon"
    saved.pop("zone_extra")
    assert water.add_extra(SimpleNamespace(id="x"), {"geojson": box(0, 0, 1, 1).__geo_interface__, "zone_km2": 100.0})["zone_km2"] == 100.0


def test_split_fetch_halves_only_on_timeout():
    """Every day is fetched exactly once however often the server times out; other errors are not swallowed."""
    from datetime import date, timedelta
    import ee
    import pytest
    from ris import water

    def fetch(a, b):
        if (b - a).days > 40:
            raise ee.EEException("Computation timed out.")
        return [{"d": a + timedelta(days=i)} for i in range((b - a).days)]
    limit = {"days": 366}
    got = [r["d"] for r in water.split_fetch(fetch, date(2020, 1, 1), date(2021, 1, 1), limit)]
    assert got == [date(2020, 1, 1) + timedelta(days=i) for i in range(366)] and limit["days"] <= 46

    def broken(a, b):
        raise ee.EEException("Invalid geometry")
    with pytest.raises(ee.EEException):
        water.split_fetch(broken, date(2020, 1, 1), date(2021, 1, 1), {"days": 366})


def test_no_stored_water_record_enters_the_silt_answer(monkeypatch):
    """Lowest levels are the published ones only, and the department's stored-water table is never read (user's rule)."""
    from ris import satsilt
    m = satsilt._mddl()
    assert m["gdw-1789"] == 287.16 and "gdw-1799" not in m and "gdw-1868" not in m

    def forbidden(*a):
        raise AssertionError("stored-water table read")
    monkeypatch.setattr(satsilt, "_tables", forbidden)
    est = {"loss_mcm": 10.0, "dead_loss_mcm": 2.0}
    assert satsilt.correct("gdw-1821", est, 1980.0, 151.2, 300.0, 2026.0, 140.0, None) is not None


def test_split_tile_gives_every_pixel_once():
    import ee
    import numpy as np
    from ris import gee
    full = np.arange(100 * 70).reshape(100, 70)

    def fetch(r, c, h, w):
        if max(h, w) > 30:
            raise ee.EEException("Computation timed out.")
        return full[r:r + h, c:c + w]
    seen, got, limit = np.zeros_like(full), np.zeros_like(full), {"px": 512}
    for r, c, a in gee.split_tile(fetch, 0, 0, 100, 70, limit):
        got[r:r + a.shape[0], c:c + a.shape[1]] = a
        seen[r:r + a.shape[0], c:c + a.shape[1]] += 1
    assert (got == full).all() and (seen == 1).all() and limit["px"] <= 30


def test_swot_only_dams_use_the_dam_scale(monkeypatch):
    import pandas as pd
    from ris import satsilt, store
    df = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=5), "level_m": [90., 92, 95, 98, 100.47], "area_km2": 1., "level_source": "SWOT"})
    monkeypatch.setattr(store, "read_df", lambda *a, **k: df)
    monkeypatch.setattr(satsilt, "_found", lambda: {"x": (100., 90.), "far": (110., 90.)})
    assert abs(satsilt.pairs("x").level_m.max() - 100) < 1e-6 and satsilt.pairs("far") is None
    assert satsilt.pairs("other").level_m.max() == 100.47


def test_new_data_always_reaches_the_silt_answer(monkeypatch):
    """No new image, levels last asked for two days ago: levels, storage and silt are still refreshed; an error is kept, not hidden."""
    from datetime import datetime, timedelta
    from types import SimpleNamespace
    import pandas as pd
    from ris import gee, monitor, pipeline, scene, store, water
    saved = {"monitor": {"levels_checked": (datetime.now() - timedelta(days=2)).isoformat()}}
    df = pd.DataFrame({"date": pd.to_datetime(["2026-12-01"]), "sensor": ["S2"], "level_m": [1.0], "area_km2": [1.0]})
    monkeypatch.setattr(store, "read_json", lambda rid, n: saved.get(n))
    monkeypatch.setattr(store, "write_json", lambda rid, n, d: saved.__setitem__(n, dict(d)))
    monkeypatch.setattr(store, "read_df", lambda *a, **k: df)
    monkeypatch.setattr(gee, "init", lambda: None)
    monkeypatch.setattr(water, "image_dates", lambda *a, **k: [("2026-12-01", "S2")])
    ran = []
    monkeypatch.setattr(pipeline, "run", lambda res, steps: ran.append(steps) or {"steps": {"levels": {"status": "ok"}}})
    monkeypatch.setattr(scene, "model", lambda res, refresh: ran.append("silt") or {"loss_now_mcm": 1})
    s = monitor.check(SimpleNamespace(id="x"))
    assert ran == [["levels", "storage"], "silt"] and s["silt"] == "ok" and s["newest_data"] == "2026-12-01"
    monitor.check(SimpleNamespace(id="x"))
    assert len(ran) == 2                                  # asked again only after a day

    def boom(res, refresh):
        raise ValueError("broken")
    monkeypatch.setattr(scene, "model", boom)
    st = {}
    monitor.refresh_answer(SimpleNamespace(id="x"), st)
    assert "broken" in st["silt"]


def test_mud_follows_our_silt_estimate_not_a_boat_survey(tmp_path, monkeypatch):
    """The yearly mud is tied to our own silt answer (sediment.json), also when it is redone from saved river flow."""
    import pandas as pd
    from ris import inflow, store
    d = pd.DataFrame({"date": pd.date_range("2025-01-01", "2025-12-31"), "rain_mm": 1.0, "flow_m3s": 50.0})
    J = {"inflow": {"cells": [], "rain_points": 1, "updated": "x", "loss_mcm_yr": 9.0, "loss_source": "CWC survey 2015"},
         "sediment": {"rate_mcm_yr": 2.0, "source": "silt model", "kind": "modelled", "original_mcm": 100.0}}
    monkeypatch.setattr(store, "read_json", lambda r, n: J.get(n)); monkeypatch.setattr(store, "read_df", lambda *a: d)
    monkeypatch.setattr(store, "write_json", lambda r, n, v: J.__setitem__(n, v)); monkeypatch.setattr(store, "write_df", lambda *a: None)
    out = inflow.rescale("x")
    assert out["loss_mcm_yr"] == 2.0 and out["loss_source"] == "silt model"
    assert abs(sum(y["space_lost_m3"] for y in out["years"]) / 2e6 - 1) < 1e-6
