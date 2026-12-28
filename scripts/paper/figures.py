"""Paper figures (static PNG 300 dpi + PDF) -> docs/paper/figures/.

Fig 1  capacity table, locked lakes: median error by method for each row
Fig 2  capacity today at full level, predicted vs sonar survey (standard practice | ours), locked lakes
Fig 3  share of locked lakes within a given error (full level), standard vs ours
Fig 4  survey-style map for one dam (Bhakra): today's bed depth and modelled silt thickness

Colours: validated default categorical slots (dataviz skill palette): ours = slot 1 blue, standard = slot 2 orange;
design (no silt) = neutral grey. Sequential maps: one hue light -> dark.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs/paper/figures"; OUT.mkdir(parents=True, exist_ok=True)
OURS, STD, DES = "#257de0", "#f47230", "#9c9c9c"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.titlesize": 10, "axes.titleweight": "bold", "axes.titlelocation": "left",
                     "legend.frameon": False, "savefig.dpi": 300, "savefig.bbox": "tight"})


def save(fig, name):
    fig.savefig(OUT / f"{name}.png"); fig.savefig(OUT / f"{name}.pdf"); plt.close(fig); print("wrote", name)


d = pd.read_csv(ROOT / "data/benchmark/gap1c_table_locked_wide.csv")
L = d[d.part == "CONFIRM"]


def err(x, m, row):
    y = x.dropna(subset=[f"T_{row}", f"{m}_{row}"]); y = y[y[f"T_{row}"] > 0]
    return np.abs(y[f"{m}_{row}"] / y[f"T_{row}"] - 1) * 100


# ---------- Fig 1: median error by method, per row ----------
rows = [("full", "Full level"), ("live", "Usable part\n(MDDL to FRL)"), ("dead", "Bottom part\n(below MDDL)")]
meths = [("D0", "Design capacity (no silt)", DES), ("D1", "Standard practice", STD), ("D2", "Ours (no survey used)", OURS)]
fig, ax = plt.subplots(figsize=(6.4, 3.4))
bh = 0.24
for i, (row, lab) in enumerate(rows):
    sub = L.dropna(subset=[f"T_{row}", f"D2_{row}", f"D1_{row}"])
    for j, (m, ml, col) in enumerate(meths):
        v = err(sub, m, row).median(); y = i + (1 - j) * (bh + 0.03)
        ax.barh(y, v, height=bh, color=col, edgecolor="white", linewidth=1)
        ax.text(v + 0.8, y, f"{v:.1f}%", va="center", fontsize=8, color=INK)
    ax.text(-1, i - 0.42, f"n = {len(sub)} lakes", fontsize=7.5, color=INK2, ha="right", va="center")
ax.set_yticks(range(3)); ax.set_yticklabels([r[1] for r in rows]); ax.invert_yaxis()
ax.set_xlabel("Median error in capacity today (% of the sonar-survey value)")
ax.xaxis.grid(True, color=GRID, lw=.8); ax.set_axisbelow(True); ax.spines["left"].set_visible(False)
ax.tick_params(axis="y", length=0)
ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c) for _, _, c in meths[::-1]], labels=[m[1] for m in meths[::-1]],
          loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3, fontsize=8, handlelength=1.2, columnspacing=1.2)
ax.set_xlim(0, 55)
ax.set_title("Capacity table on locked lakes (never used to build or tune the method)", pad=24)
save(fig, "fig1_capacity_table_locked")

# ---------- Fig 2: predicted vs survey, full level ----------
x = L.dropna(subset=["T_full", "D1_full", "D2_full"]); x = x[x.T_full > 0]
lo, hi = x[["T_full", "D1_full", "D2_full"]].min().min() * 0.7, x[["T_full", "D1_full", "D2_full"]].max().max() * 1.4
fig, axs = plt.subplots(1, 2, figsize=(6.6, 3.3), sharex=True, sharey=True)
for ax, (m, lab, col) in zip(axs, [("D1", "Standard practice", STD), ("D2", "Ours (no survey used)", OURS)]):
    e = err(x, m, "full")
    ax.plot([lo, hi], [lo, hi], color=INK2, lw=1, ls="--", zorder=1)
    ax.fill_between([lo, hi], [lo * .9, hi * .9], [lo * 1.1, hi * 1.1], color="#efefef", zorder=0)
    ax.scatter(x.T_full, x[f"{m}_full"], s=22, color=col, edgecolor="white", linewidth=1, zorder=2)
    ax.set_xscale("log"); ax.set_yscale("log"); ax.set_xlim(lo, hi); ax.set_ylim(lo, hi)
    ax.set_title(f"{lab}\nmedian error {e.median():.1f}%, within 10%: {np.mean(e <= 10):.0%}", fontsize=9)
    ax.set_xlabel("Capacity today from sonar survey (MCM)")
    ax.grid(True, color=GRID, lw=.6, which="major")
axs[0].set_ylabel("Capacity today, estimated (MCM)")
axs[1].text(hi / 1.6, lo * 1.6, "dashed: perfect match\ngrey band: within ±10%", fontsize=7.5, color=INK2, ha="right")
fig.suptitle(f"Capacity at full level today, {len(x)} locked lakes", x=0.02, y=1.10, ha="left", fontweight="bold", fontsize=10)
save(fig, "fig2_predicted_vs_survey")

# ---------- Fig 3: share within a given error ----------
fig, ax = plt.subplots(figsize=(5.2, 3.2))
grid = np.linspace(0, 40, 401)
for m, lab, col in [("D1", "Standard practice", STD), ("D2", "Ours (no survey used)", OURS)]:
    e = err(x, m, "full").values
    share = [(e <= g).mean() * 100 for g in grid]
    ax.plot(grid, share, color=col, lw=2)
    ax.text(41, share[-1], lab, color=INK, fontsize=8, va="center")
for g in (5, 10):
    ax.axvline(g, color=GRID, lw=1, zorder=0)
ax.set_xlim(0, 40); ax.set_ylim(0, 100)
ax.set_xlabel("Error in capacity today at full level (%)")
ax.set_ylabel("Share of locked lakes within that error (%)")
ax.yaxis.grid(True, color=GRID, lw=.6)
ax.set_title(f"How often each method is close ({len(x)} locked lakes)")
save(fig, "fig3_share_within_error")

# ---------- Fig 4: survey-style map (Bhakra) ----------
from ris import catalog, depthmap, scene  # noqa: E402
rid = "gdw-1666"; res = catalog.get_reservoir(1666)
sed = scene.model(res); g = depthmap.load(rid)
dep = g["depth"]; t = scene.thickness(rid, sed, int(sed["now_year"]))
wet = ~np.isnan(dep); r_, c_ = np.where(wet.any(1))[0], np.where(wet.any(0))[0]
sl = (slice(r_[0], r_[-1] + 1), slice(c_[0], c_[-1] + 1))
dep, t, wet = dep[sl], np.where(wet, t, np.nan)[sl], wet[sl]
b = g["bbox"]; step = g["step"]; lat0 = (b[1] + b[3]) / 2
ext_km = [0, dep.shape[1] * step * 111.32 * np.cos(np.radians(lat0)), 0, dep.shape[0] * step * 110.57]
from scipy import ndimage  # noqa: E402
fill = np.where(wet, dep, np.nan)
idx = ndimage.distance_transform_edt(~wet, return_distances=False, return_indices=True)
smooth = ndimage.gaussian_filter(fill[tuple(idx)], 5)                       # values carried onto land, then smoothed
smooth = np.where(ndimage.binary_dilation(wet, iterations=2), smooth, np.nan)
fig, axs = plt.subplots(1, 2, figsize=(7.2, 3.1), layout="constrained")
for ax, arr, cmap, lab, ttl in ((axs[0], dep, "Blues", "Depth below full level (m)", "Lake bed today (depth)"),
                                (axs[1], t, "Oranges", "Silt thickness (m)", "Silt laid down since 1963")):
    im = ax.imshow(np.where(wet, arr, np.nan), cmap=cmap, extent=ext_km, origin="upper", interpolation="nearest")
    if sed.get("mddl_depth_m"):
        import contourpy  # noqa: E402
        H_, W_ = smooth.shape; cw, ch = ext_km[1] / W_, ext_km[3] / H_
        for ln in contourpy.contour_generator(z=np.nan_to_num(smooth, nan=0.0)).lines(sed["mddl_depth_m"]):
            if len(ln) < 60:                                         # drop short speckle lines
                continue
            ax.plot((ln[:, 0] + .5) * cw, ext_km[3] - (ln[:, 1] + .5) * ch, color=INK, lw=.9, ls="--")
    ax.set_aspect("equal"); ax.set_xlabel("km"); ax.set_title(ttl, fontsize=9)
    cb = fig.colorbar(im, ax=ax, shrink=.7, pad=.02); cb.set_label(lab, fontsize=8); cb.outline.set_visible(False)
axs[0].set_ylabel("km")
fig.suptitle(f"{res.name}: survey-style map from the model, no boat survey used\nDashed line: lowest usable level "
             f"(MDDL, {sed['mddl_depth_m']:.0f} m below full level)", x=0.02, ha="left", fontsize=9, fontweight="bold")
save(fig, "fig4_survey_style_map_bhakra")
