"""Fresh-test failure: is it the starting capacity (register) or the space-measured volume? Survey figures used for diagnosis only."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, sys; sys.path.insert(0, ".")
from ris import satsilt
m = pd.read_csv("data/benchmark/fresh_test_dams.csv"); s = pd.read_csv("data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake")
m["l0s"] = m.key.map(s.live0); m["lls"] = m.key.map(s.live_loss); m["true_now"] = m.l0s - m.lls; k = m.true_now.notna(); x = m[k].copy(); print("dams with a usable / bottom split in the survey:", k.sum())
q = lambda v: f"median {v.median():+.1f}%  |miss| {v.abs().median():.1f}%  10-90 {v.quantile(.1):+.0f}..{v.quantile(.9):+.0f}"
x["cap_start"] = (x.cap / x.start - 1) * 100; x["live_start"] = (x.live0 / x.l0s - 1) * 100; x["space"] = (x.now / x.true_now - 1) * 100
print("register capacity vs survey's starting capacity ", q(x.cap_start)); print("register usable vs survey's starting usable      ", q(x.live_start)); print("space-measured usable today vs sonar             ", q(x.space))
def err(meas, d): n = np.array([satsilt.fuse(a, b, c)[0] for a, b, c in zip(d.model, meas, d.cap)]); return f"silt median {np.median(abs(n / d.truth - 1)) * 100:.1f}% mean log {np.mean(abs(np.log(n / d.truth))):.3f}"
f = (x.model / (x.model)).values; dead = x.meas - (x.live0 - x.now); print("model alone", f"{np.median(abs(x.model / x.truth - 1)) * 100:.1f}% mean log {np.mean(abs(np.log(x.model / x.truth))):.3f}")
print("as tested                 ", err(x.meas, x)); print("+ survey's starting usable ", err(x.l0s - x.now + dead, x)); print("+ sonar's usable today     ", err(x.live0 - x.true_now + dead, x))
print("dead part used vs survey, % of cap:", q((dead - (x.truth - x.lls)) / x.cap * 100))
print(x[["name", "cap", "n", "range", "low", "impl", "cap_start", "live_start", "space"]].round(1).sort_values("space").to_string())
