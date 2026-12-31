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
