"""Locked test of the satellite correction. Settings fixed in gap1_results.md before this was run. Run once."""
import pandas as pd
from sat_bayes_tune import d, run, score
x = d[(d.part == "CONFIRM") & d.A.notna() & (d.src != "too large")]
p = run(x, .07, 2, .95)
print("CONFIRM", score(x, p))
print(x.assign(new=p)[["name", "cap", "truth", "model", "A", "new"]].round(1).to_string())
c = lambda s: (abs((x.cap - s) / (x.start - x.truth) - 1) * 100)
print("capacity today: median", round(c(x.model).median(), 1), "->", round(c(p).median(), 1), " mean", round(c(x.model).mean(), 1), "->", round(c(p).mean(), 1))
