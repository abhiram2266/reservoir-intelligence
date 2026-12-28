"""Which water test outlines lakes best? Score candidate tests against the dam gauges.

    python scripts/water_benchmark.py [--per 30] [--since 2019-01-01] [gdw ids ...]

The truth we have everywhere is the gauge: on a given lake the water area can only grow with the water
level. So for each reservoir with a daily gauge (CEA bulletin) we take clear images that have a gauge
reading the same day, measure the area with every candidate test, and score each test by how far each
image's area falls from a rising curve (isotonic fit) through all the *other* images (leave-one-out).
Detection error is the only thing that scatters points off that curve, apart from the hour between
gauge reading and overpass. Also reported: Sentinel-2 vs Landsat bias at the same level.

Writes data/benchmark/water_benchmark.csv (one row per image x test) and prints a summary."""
import argparse
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
warnings.filterwarnings("ignore")
import ee  # noqa: E402
from ris import catalog, gee, store  # noqa: E402
from ris.water import collection, daily_mosaics, geo_for  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "benchmark" / "water_benchmark.csv"
DW = "GOOGLE/DYNAMICWORLD/V1"


def otsu(hist: ee.Dictionary) -> ee.Number:
    counts = ee.Array(ee.Dictionary(hist).get("histogram"))
    means = ee.Array(ee.Dictionary(hist).get("bucketMeans"))
    size = means.length().get([0])
    total = counts.reduce(ee.Reducer.sum(), [0]).get([0])
    mean = counts.multiply(means).reduce(ee.Reducer.sum(), [0]).get([0]).divide(total)
    idx = ee.List.sequence(1, size)

    def bss(i):
        a = counts.slice(0, 0, i)
        ac = a.reduce(ee.Reducer.count(), [0]).get([0])
        an = a.reduce(ee.Reducer.sum(), [0]).get([0])
        am = a.multiply(means.slice(0, 0, i)).reduce(ee.Reducer.sum(), [0]).get([0]).divide(an)
        bn = total.subtract(an)
        bm = total.multiply(mean).subtract(an.multiply(am)).divide(bn)
        return ee.Algorithms.If(ac.gt(0).And(bn.gt(0)), an.multiply(am.subtract(mean).pow(2))
                                .add(bn.multiply(bm.subtract(mean).pow(2))), 0)
    v = idx.map(bss)
    return means.toList().get(ee.List(v).indexOf(ee.List(v).reduce(ee.Reducer.max())))


def tests(img: ee.Image, geo, day: str, sensor: str) -> ee.Feature:
    z = geo.zone.unmask(0)
    valid = img.select("clear").unmask(0).eq(1).And(z)
    mndwi = img.normalizedDifference(["green", "swir1"]).rename("m")
    ndwi = img.normalizedDifference(["green", "nir"]).rename("n")
    dark = ndwi.gt(0.2).And(img.select("nir").lt(0.03)).unmask(0)
    # Otsu thresholds from the image itself, over the possible-water zone plus a 1 km ring of land
    ring = geo.zone.unmask(0).focal_max(1000, "circle", "meters")
    hh = mndwi.addBands(ndwi).updateMask(ring).reduceRegion(ee.Reducer.histogram(255, 0.01), geo.region,
                                                            geo.scale * 2, maxPixels=1e10, tileScale=4)
    hm, hn = hh.get("m"), hh.get("n")
    tm = ee.Number(ee.Algorithms.If(hm, otsu(hm), 0)).max(-0.3).min(0.3)
    tn = ee.Number(ee.Algorithms.If(hn, otsu(hn), 0)).max(-0.3).min(0.3)
    m0 = mndwi.gt(0).unmask(0)
    cand = {
        "mndwi0": m0,                                   # the original test
        "current": m0.Or(dark),                         # in use since 2026-12-12
        "ndwi0": ndwi.gt(0).unmask(0),
        "either0": m0.Or(ndwi.gt(0).unmask(0)),
        "otsu_m": mndwi.gt(tm).unmask(0),
        "otsu_m_dark": mndwi.gt(tm).unmask(0).Or(dark),
        "otsu_mn": mndwi.gt(tm).unmask(0).Or(ndwi.gt(tn).unmask(0)),
    }
    dwc = None
    if sensor == "S2":
        d0 = ee.Date(day)
        dwc = ee.ImageCollection(DW).filterBounds(geo.region).filterDate(d0, d0.advance(1, "day"))
        has = dwc.size().gt(0)       # Dynamic World skips some Sentinel-2 scenes
        dw = ee.Image(ee.Algorithms.If(has, dwc.select("label").mosaic(), ee.Image.constant(99).rename("label"))).eq(0).unmask(0)
        dwp = ee.Image(ee.Algorithms.If(has, dwc.select("water").mosaic(), ee.Image.constant(0).rename("water"))).unmask(0)
        cand["dw_label"] = dw
        cand["dw_p40"] = dwp.gt(0.4)
        cand["dw_or_current"] = dw.Or(m0.Or(dark))
    bands = ee.Image.cat([v.And(valid).rename(k) for k, v in cand.items()] + [valid.rename("valid"),
                                                                               z.rename("zone")])
    s = bands.multiply(ee.Image.pixelArea().divide(1e6)).reduceRegion(
        ee.Reducer.sum(), geo.region, geo.scale, maxPixels=1e10, tileScale=4)
    return ee.Feature(None, s).set({"date": day, "sensor": sensor, "thr_m": tm, "thr_n": tn,
                                    "dw_images": dwc.size() if sensor == "S2" else -1})


def loo_isotonic(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Leave-one-out prediction of y at x from a non-decreasing fit through the other points."""
    def pav(xs, ys):
        o = np.argsort(xs)
        v, w = list(ys[o].astype(float)), [1.0] * len(ys)
        i = 0
        while i < len(v) - 1:
            if v[i] > v[i + 1]:
                nv = (v[i] * w[i] + v[i + 1] * w[i + 1]) / (w[i] + w[i + 1])
                v[i:i + 2], w[i:i + 2] = [nv], [w[i] + w[i + 1]]
                i = max(i - 1, 0)
            else:
                i += 1
        xs_s, out, k = xs[o], [], 0
        for val, ww in zip(v, w):
            out += [val] * int(ww)
        return xs_s, np.array(out)
    pred = np.full(len(x), np.nan)
    for i in range(len(x)):
        m = np.arange(len(x)) != i
        xs, ys = pav(x[m], y[m])
        pred[i] = np.interp(x[i], xs, ys)
    return pred


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--per", type=int, default=30)
    ap.add_argument("--since", default="2019-01-01")
    a = ap.parse_args()
    gee.init()
    ids = [f"gdw-{i}" for i in a.ids] or sorted(p.parent.name for p in store.RESULTS_DIR.glob("gdw-*/official_daily.csv"))
    done = pd.read_csv(OUT) if OUT.exists() else pd.DataFrame(columns=["rid"])
    rows = [done]
    for rid in ids:
        if rid in set(done.rid):
            continue
        try:
            res = catalog.get_reservoir(int(rid[4:]))
            w = store.read_df(rid, "water", ["date"])
            g = store.read_df(rid, "official_daily", ["date"])
            if w is None or g is None:
                continue
            w = w[(w.date >= a.since) & (w.clear_frac >= 0.97) & w.usable.astype(bool)]
            lv = g.dropna(subset=["level_m"]).drop_duplicates("date").set_index("date").level_m
            w = w[w.date.isin(lv.index)].assign(level_m=lambda d: d.date.map(lv))
            if len(w) < 12:
                print(f"{rid}: only {len(w)} matched images, skipped", flush=True)
                continue
            # spread the sample over the level range and both satellite families
            w = w.sort_values("level_m")
            w = w.iloc[np.unique(np.linspace(0, len(w) - 1, min(a.per, len(w))).round().astype(int))]
            geo = geo_for(res)
            feats = [tests(daily_mosaics(collection(r.sensor, geo, r.date.strftime("%Y-%m-%d"),
                                                    (r.date + pd.Timedelta(days=1)).strftime("%Y-%m-%d"))).first(),
                           geo, r.date.strftime("%Y-%m-%d"), r.sensor) for r in w.itertuples()]
            out = []
            for f in feats:          # one image at a time: restricted Earth Engine allows few parallel jobs
                for t in range(4):
                    try:
                        out.append(f.getInfo()["properties"])
                        break
                    except ee.EEException as e:
                        if "concurrent" not in str(e) or t == 3:
                            raise
                        time.sleep(30)
            d = pd.DataFrame(out)
            d["date"] = pd.to_datetime(d.date)
            d = d.merge(w[["date", "sensor", "level_m"]], on=["date", "sensor"])
            d.insert(0, "rid", rid)
            rows.append(d)
            pd.concat(rows).to_csv(OUT, index=False)
            print(f"{rid} {res.name}: {len(d)} images", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"{rid} failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
    summarize(pd.concat(rows))


def summarize(d: pd.DataFrame):
    if "valid" not in d or not len(d):
        print("nothing measured yet")
        return
    d = d[d.rid.notna() & (d.valid >= 0.97 * d.zone)].copy()
    if "thr_m" in d:
        d.loc[d.thr_m.isna(), "otsu_m"] = np.nan     # before 2026-12-12 21:00 this column held the threshold
    else:
        d["otsu_m"] = np.nan
    if "dw_images" in d:
        for c in ("dw_label", "dw_p40", "dw_or_current"):
            if c in d:
                d.loc[d.dw_images == 0, c] = np.nan
    meths = [c for c in ["mndwi0", "current", "ndwi0", "either0", "otsu_m", "otsu_m_dark", "otsu_mn",
                         "dw_label", "dw_p40", "dw_or_current"] if c in d]
    rep = []
    for rid, g in d.groupby("rid"):
        for m in meths:
            gg = g.dropna(subset=[m])
            gg = gg[gg[m] > 0]
            if len(gg) < 10:
                continue
            p = loo_isotonic(gg.level_m.values, gg[m].values)
            err = 100 * np.abs(gg[m].values - p) / p
            s2 = gg.sensor == "S2"
            bias = np.nan
            if s2.sum() >= 4 and (~s2).sum() >= 4:
                r = 100 * (gg[m].values - p) / p
                bias = np.median(r[s2.values]) - np.median(r[~s2.values])
            rep.append({"rid": rid, "test": m, "n": len(gg), "median_err_pct": np.median(err),
                        "p90_err_pct": np.percentile(err, 90), "s2_minus_landsat_pct": bias})
    r = pd.DataFrame(rep)
    r.to_csv(OUT.with_name("water_benchmark_summary.csv"), index=False)
    # same reservoirs for every test, so the comparison is fair
    full = r.groupby("rid").test.nunique()
    s2only = {"dw_label", "dw_p40", "dw_or_current"}
    base = r[~r.test.isin(s2only)]
    keep = base.groupby("rid").test.nunique()
    base = base[base.rid.isin(keep[keep == keep.max()].index)]
    print(f"\nAll images ({base.rid.nunique()} reservoirs) - error vs the gauge, % of area:")
    print(base.groupby("test")[["median_err_pct", "p90_err_pct", "s2_minus_landsat_pct"]].median()
          .sort_values("median_err_pct").round(2).to_string())
    s2 = d[d.sensor == "S2"]
    print(f"\nSentinel-2 images only ({s2.rid.nunique()} reservoirs):")
    rep2 = []
    for rid, g in s2.groupby("rid"):
        for m in meths:
            gg = g[g[m] > 0] if m in g else g.iloc[:0]
            if len(gg) < 8:
                continue
            p = loo_isotonic(gg.level_m.values, gg[m].values)
            rep2.append({"rid": rid, "test": m, "median_err_pct": np.median(100 * np.abs(gg[m].values - p) / p)})
    r2 = pd.DataFrame(rep2)
    if len(r2):
        k2 = r2.groupby("rid").test.nunique()
        r2 = r2[r2.rid.isin(k2[k2 == k2.max()].index)]
        print(r2.groupby("test").median_err_pct.agg(["median", "mean"]).sort_values("median").round(2).to_string())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--summary"]:
        summarize(pd.read_csv(OUT))
    else:
        main()
