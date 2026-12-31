"""Synthetic check: build a reservoir whose area at every level shrinks by a known amount between
eras and verify the computed storage loss matches the exact answer."""
import numpy as np
import pandas as pd

from ris import storage


def _pairs(years, shrink_km2, rng):
    rows = []
    for y in years:
        for _ in range(12):
            z = rng.uniform(220, 240)
            area = 20 + 4.0 * (z - 220) + 0.05 * (z - 220) ** 2 - shrink_km2
            rows.append({"date": pd.Timestamp(f"{y}-{rng.integers(1, 13):02d}-15"), "level_m": z,
                         "area_km2": area + rng.normal(0, 0.3)})
    return rows


def test_capacity_loss_matches_truth():
    rng = np.random.default_rng(1)
    rows = _pairs(range(2005, 2015), 0.0, rng) + _pairs(range(2015, 2025), 3.0, rng)
    pairs = pd.DataFrame(rows)
    res = storage.bootstrap_change(pairs, n_boot=100)
    assert len(res) == 1
    r = res.iloc[0]
    true_loss = 3.0 * (r.level_hi_m - r.level_lo_m)    # 3 km² less area over the whole range
    assert abs(r.loss_mcm - true_loss) / true_loss < 0.08
    assert r.loss_p05_mcm < r.loss_mcm < r.loss_p95_mcm


def test_curve_volume_units():
    # constant 10 km² over 5 m = 50 MCM
    z = np.linspace(100, 110, 20)
    c = storage.fit_curve(z, np.full_like(z, 10.0))
    assert abs(c.volume(100, 105) - 50) < 1e-6


def test_insufficient_data_returns_none():
    assert storage.fit_curve([1, 2, 3], [1, 2, 3]) is None
    assert storage.bootstrap_change(pd.DataFrame(_pairs([2020], 0, np.random.default_rng(0)))).empty


def test_map_holds_the_capacity_answer():
    """The hidden bed bends to the wanted volume; the measured part and the deepest point stay."""
    import numpy as np
    from ris.depthmap import match_capacity
    t = ((np.arange(2000) + .5) / 2000) ** (1 / 2.0)                       # power-law bed, exponent 2
    depth = np.concatenate([np.linspace(0, 10, 500), 10 + 40 * (1 - t), [np.nan]])
    out, q = match_capacity(depth, 10.0, 2.0, 1.0, 10 * 2000 + 2500 + 40 * 2000 / 5)
    assert abs(q - 4) < .05 and np.isnan(out[-1])
    assert np.array_equal(out[:500], depth[:500]) and abs(np.nanmax(out) - np.nanmax(depth)) < .1
    assert match_capacity(depth, 10.0, 2.0, 1.0, 1.0)[1] > 7.9             # impossible goal: stops at the limit


def test_dry_land_is_not_deep_water(monkeypatch):
    """Ground inside the outline that is almost never wet gets depth 0 (it used to get the depth of the lowest seen level)."""
    import numpy as np, pandas as pd
    from types import SimpleNamespace
    from ris import depthmap
    f = np.full((30, 30), 1000, dtype=np.int16); f[:, :10] = 0; f[:, 10:15] = 500
    z = np.full((30, 30), int(950 - depthmap.Z_OFFSET_DM), dtype=np.int16)
    raw = {"z": z, "f": f, "zone": np.ones((30, 30), np.int16), "bbox": [77.0, 12.0, 77.0 + 30 * .00027, 12.0 + 30 * .00027], "step": .00027}
    monkeypatch.setattr(depthmap.gee, "init", lambda: None)
    monkeypatch.setattr(depthmap, "_cached_grid", lambda *a: raw)
    monkeypatch.setattr(depthmap, "apply_capacity", lambda res, g: g)
    lv = np.linspace(90, 100, 40)
    pairs = pd.DataFrame({"date": pd.date_range("2020-01-01", periods=40, freq="20D"), "level_m": lv, "area_km2": .3 + .04 * (lv - 90)})
    g = depthmap.build(SimpleNamespace(id="test-none", lat=12.0, lon=77.0, attrs={"dam_hgt_m": 30.0}), pairs, 100.0, measured_only=False)
    assert np.allclose(g["depth"][:, :10], 0) and np.allclose(g["depth"][5:25, 11:14], 5, atol=.2) and (g["depth"][:, 16:] > 9).all()


def test_bad_level_readings():
    import numpy as np, pandas as pd
    from ris.cwcweekly import undo_feet
    from ris.levels import drop_jumps
    t = pd.date_range("2026-01-01", periods=30, freq="7D"); lv = np.linspace(196, 191, 30)
    bad = lv.copy(); bad[20:25] = np.round(lv[20:25] * .3048, 3)
    d = undo_feet(pd.DataFrame({"date": t, "level_m": bad, "frl_m": 196.6}))
    assert np.allclose(d.level_m, lv, atol=.01)
    deep = pd.DataFrame({"date": t, "level_m": np.linspace(46, 12, 30), "frl_m": 46.3})          # a real deep draw-down stays
    assert undo_feet(deep).equals(deep)
    one = lv.copy(); one[10] = 150; fill = np.r_[np.full(15, 180.), np.full(15, 192.)]            # one slip goes, a real rise stays
    assert len(drop_jumps(pd.DataFrame({"date": t, "level_m": one}))) == 29 and len(drop_jumps(pd.DataFrame({"date": t, "level_m": fill}))) == 30
