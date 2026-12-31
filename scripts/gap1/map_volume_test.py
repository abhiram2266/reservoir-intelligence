"""Map volume: exponent from the curve's slope (now) against exponent from our own capacity answer (rule). Surveys only score."""
import re, sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ris import catalog, store  # noqa: E402
S = pd.read_csv(sys.argv[1]).set_index("rid"); F = catalog.dam_facts(); R = []
for rid in S.index:
    d = store.read_json(rid, "depth_info"); f = store.folder(rid) / "depth.npz"
    if not d or not f.exists() or not d.get("volume_mcm") or d.get("measured_only") or "power-law" not in d["deep_source"]: continue
    a = np.load(f); D = a["depth"].astype(float); D = D / 10 if np.nanmax(D) > 5 * d["max_depth_m"] else D; D[D < 0] = np.nan
    if not np.isfinite(D).any(): continue
    H = d["full_level_m"] - d["lowest_seen_m"]; px = d["volume_mcm"] / np.nansum(D); above = np.nansum(np.minimum(D, H)) * px; deep = np.nansum(D > H + .05) * px
    h = d["max_depth_m"] - H; s = S.loc[rid]
    if deep <= 0 or h <= 1 or (F.get(int(rid[4:])) or {}).get("cap_reason") == "too large": continue
    goal = s.cap - s.est; p = float(np.clip(deep * h / max(goal - above, 1e-6) - 1, 1, 8)); old = float(re.search(r"exponent ([\d.]+)", d["deep_source"])[1])
    R.append(dict(rid=rid, name=s["name"][:20], surveyed=s.surveyed, truth=s.start - s.truth, goal=goal, cap=s.cap, above=above, old=d["volume_mcm"], new=above + deep * h / (p + 1), p_old=old, p_new=p))
d = pd.DataFrame(R); d.to_csv("D:/ris-tools/map_volume.csv", index=False); x = d[d.surveyed]
for k in ("old", "new"):
    e = (x[k] / x.truth - 1) * 100; print(k, len(x), "dams: median miss", round(e.abs().median(), 1), "%, mean log", round(np.log(x[k] / x.truth).abs().mean(), 3), ", bias", round(e.median(), 1), ", over 25 % off", (e.abs() > 25).sum(), ", within 10 %", (e.abs() <= 10).sum(), "| all maps over 1.15 x design", (d[k] > 1.15 * d.cap).sum(), "of", len(d))
print(x.assign(eo=(x.old / x.truth - 1) * 100, en=(x.new / x.truth - 1) * 100).sort_values("en")[["name", "truth", "goal", "above", "old", "new", "p_old", "p_new", "eo", "en"]].round(1).iloc[list(range(8)) + list(range(-10, 0))].to_string(index=False)); print(d[d.rid == "gdw-334"].round(1).to_string(index=False))
