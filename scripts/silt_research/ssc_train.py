"""Retrain the open global Landsat SSC model (Prum 2025, Zenodo 18011590, CC-BY-4.0) from its CSV data, with the
published hyper-parameters, on CPU; report accuracy on its held-out test set by SSC level and region."""
import sys
import colorsys

import numpy as np
import pandas as pd
from xgboost import XGBRegressor

D = r"C:\Users\abhik\Desktop\ASCII\reservoir-intelligence\data\raw\ssc_model"
FEATS = ['blue', 'green', 'red', 'nir', 'swir1', 'swir2', 'NR', 'BR', 'GR', 'SR', 'BG', 'RG', 'NG', 'SG', 'BN', 'GN', 'RN',
         'SN', 'BS', 'GS', 'RS', 'NS', 'R.GN', 'R.GB', 'R.GS', 'R.BN', 'R.BS', 'R.NS', 'G.BR', 'G.BN', 'G.BS', 'G.RN', 'G.RB',
         'G.NS', 'B.RG', 'B.RN', 'B.RS', 'B.GN', 'B.GS', 'B.NS', 'N.RG', 'N.RB', 'N.RS', 'N.GB', 'N.GS', 'N.BS', 'GR2', 'GN2',
         'BR_G', 'NS_NR', 'fai', 'N_S', 'N_R', 'ndvi', 'ndwi', 'ndssi', 'gn.gn', 'hue', 'saturation', 'bright', 'bright_tot']


def features(df: pd.DataFrame) -> pd.DataFrame:
    """The 61 band combinations of the published metadata, from the six bands (reflectance x 10000)."""
    b, g, r, n, s1 = (df[k].astype(float) for k in ("blue", "green", "red", "nir", "swir1"))
    f = df[["blue", "green", "red", "nir", "swir1", "swir2"]].astype(float).copy()
    two = {"N": n, "B": b, "G": g, "R": r, "S": s1}
    for a, c in ["NR", "BR", "GR", "SR", "BG", "RG", "NG", "SG", "BN", "GN", "RN", "SN", "BS", "GS", "RS", "NS"]:
        f[a + c] = two[a] / two[c]
    for k in ['R.GN', 'R.GB', 'R.GS', 'R.BN', 'R.BS', 'R.NS', 'G.BR', 'G.BN', 'G.BS', 'G.RN', 'G.RB', 'G.NS', 'B.RG', 'B.RN',
              'B.RS', 'B.GN', 'B.GS', 'B.NS', 'N.RG', 'N.RB', 'N.RS', 'N.GB', 'N.GS', 'N.BS']:
        x, (y, z) = k[0], k[2:]
        f[k] = two[x] / (two[y] + two[z])
    f["GR2"] = (g + r) / 2
    f["GN2"] = (g + n) / 2
    f["BR_G"] = (b - r) / g
    f["NS_NR"] = (n - s1) / (r - s1)
    f["fai"] = n - (r + (s1 - r) * ((830 - 660) / (1650 - 660)))
    f["N_S"] = n - s1
    f["N_R"] = n - r
    f["ndvi"] = (n - r) / (n + r)
    f["ndwi"] = (g - s1) / (g + s1)
    f["ndssi"] = (b - n) / (b + n)
    f["gn.gn"] = (g - n) / (g + n)
    hsv = np.array([colorsys.rgb_to_hsv(*(np.clip([rr, gg, bb], 0, None) / 10000)) for rr, gg, bb in zip(r, g, b)])
    f["hue"], f["saturation"], f["bright"] = hsv[:, 0], hsv[:, 1], hsv[:, 2]
    f["bright_tot"] = r + g + b + n
    return f[FEATS].replace([np.inf, -np.inf], np.nan)


def harmonize(df: pd.DataFrame) -> pd.DataFrame:
    """Published per-sensor adjustment to the common reference: SR' = a + b*SR + c*SR^2."""
    c = pd.read_csv(fr"{D}\ls_correction_coef.csv")
    out = df.copy()
    sat = out["sat"].replace({"landsat-5": "LT05", "landsat-7": "LE07", "landsat-8": "LC08", "landsat-9": "LC08"})
    for _, k in c.iterrows():
        m = sat == k.sat
        if m.any():
            v = out.loc[m, k.band].astype(float)
            out.loc[m, k.band] = k.intercept + k.coef1 * v + k.coef2 * v ** 2
    return out


def train():
    tr = pd.read_csv(fr"{D}\train_v2.csv", low_memory=False)
    te = pd.read_csv(fr"{D}\test_v2.csv", low_memory=False)
    X, y = tr[FEATS], np.log10(tr.Value)
    m = XGBRegressor(objective="reg:squarederror", tree_method="hist", random_state=42, reg_lambda=15, reg_alpha=0.8,
                     n_estimators=400, learning_rate=0.05)
    m.fit(X, y)
    te["pred"] = m.predict(te[FEATS])
    te["obs"] = np.log10(te.Value)
    # check our own feature code reproduces theirs (so it is safe to use on new pixels)
    mine = features(te[["blue", "green", "red", "nir", "swir1", "swir2"]])
    diff = (mine - te[FEATS]).abs().max()
    print("feature code mismatch (max abs, should be ~0):", diff[diff > 1e-3].round(4).to_dict())
    for name, q in [("all", te), ("SSC>100", te[te.Value > 100]), ("SSC>300", te[te.Value > 300]),
                    ("SSC>1000", te[te.Value > 1000]), ("non-US", te[te.database != "wqp"]),
                    ("tropics non-US", te[(te.Lat.abs() < 30) & (te.database != "wqp")])]:
        e = q.pred - q.obs
        print(f"{name:16s} n={len(q):6d} typical factor off {10 ** np.median(abs(e)):.2f}  bias x{10 ** np.median(e):.2f}  "
              f"within 2x {np.mean(abs(e) < 0.301) * 100:.0f}%")
    m.save_model(fr"{D}\ssc_xgb_retrained.json")
    return m


if __name__ == "__main__":
    train()
