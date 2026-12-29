"""Deep learning variants: plain, US-pretrained (transfer), multi-task, physics-shaped, all together. 6 networks averaged each."""
from big_common import *
import torch, torch.nn.functional as Fn
from joblib import Parallel, delayed
E_ = 6
C = ["log_age", "log_gross", "log_catch", "year_built"]; mu, sd = X[C].mean(), X[C].std()
T = lambda h: torch.tensor(((base(h)[C] - mu) / sd).values, dtype=torch.float32)
us = pd.read_csv(B / "ressed_surveys.csv"); us = us[us.gross0.gt(.1) & us.gross_loss.gt(0) & us.catchment_km2.gt(0) & us.year_survey.gt(us.year_built)].copy(); us["f"] = (us.gross_loss / us.gross0).clip(1e-4, .95)
us = us.sort_values("year_survey").drop_duplicates("lake", keep="last").reset_index(drop=True)
tr0 = pd.read_csv(B / "gap1_truth.csv"); tr0["lake"] = (tr0.state.fillna("").str.lower() + "|" + tr0.name_river.fillna("").str.lower()).str.strip()
lv = tr0[(tr0.method == "SRS") & ~tr0.lake.isin(LOCKED | set(H.lake)) & tr0.live0.gt(0) & tr0.live_loss.gt(0) & tr0.gross0.fillna(tr0.live0).gt(0) & tr0.catchment_km2.gt(0) & tr0.year_survey.gt(tr0.year_built)].copy(); lv["gross0"] = lv.gross0.fillna(lv.live0 / .85)
states = {s: i + 1 for i, s in enumerate(sorted(H.st.unique()))}
def targets(h):
    a = np.full((len(h), 3), np.nan)
    if "f" in h: a[:, 0] = np.log(h.f)
    if "live0" in h: a[:, 1] = np.log((h.live_loss / h.live0).where(h.live_loss > 0).clip(1e-3, .95)); 
    if "dead0" in h: a[:, 2] = np.log((h.dead_loss / h.dead0).where(h.dead_loss > 0).clip(5e-3, 1))
    return torch.tensor(a, dtype=torch.float32)
class Net(torch.nn.Module):                       # E_ networks trained side by side
    def __init__(s, w=48, st=False):
        super().__init__(); s.st = st; d = 4 + (4 if st else 0); s.em = torch.nn.Parameter(torch.zeros(E_, len(states) + 1, 4))
        s.W = torch.nn.ParameterList([torch.randn(E_, a, b) * (2 / a) ** .5 * g for a, b, g in ((d, w, .7), (w, w, .7), (w, 3, .1))]); s.b = torch.nn.ParameterList([torch.zeros(E_, 1, k) for k in (w, w, 3)])
    def forward(s, x, si, drop=0.):
        h = x.expand(E_, *x.shape)
        if s.st: h = torch.cat([h, s.em[:, si]], -1)
        for i in range(3):
            h = torch.baddbmm(s.b[i], h, s.W[i])
            if i < 2: h = Fn.dropout(Fn.silu(h), drop, s.training)
        return h
raw = lambda x: x * torch.tensor(sd.values, dtype=torch.float32) + torch.tensor(mu.values, dtype=torch.float32)
def out(net, x, si, phys, drop=0.):
    o = net(x, si, drop)
    if not phys: return o - torch.tensor([2., 2.5, .8])
    r = raw(x); k = o[..., 0] - 7.3 + r[:, 0] + r[:, 2] - r[:, 1]       # log(yearly silt per km2 x years x catchment / capacity)
    f = torch.log(-torch.expm1(-torch.exp(k.clamp(-9, 3)))).unsqueeze(-1); return torch.cat([f, o[..., 1:] - torch.tensor([2.5, .8])], -1)
def fit(net, x, si, t, steps, lr, phys, multi, wd=2e-2):
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=wd); sch = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps); net.train(); ok = ~t.isnan(); w = torch.tensor([1., .3, .3]) if multi else torch.tensor([1., 0, 0])
    n = len(x)
    for _ in range(steps):
        ix = torch.randint(n, (min(n, 128),)); e = torch.where(ok[ix], out(net, x[ix], si[ix], phys, .1) - t[ix].nan_to_num(), torch.zeros(())); l = (Fn.smooth_l1_loss(e, torch.zeros_like(e), reduction="none", beta=.2) * w).sum(-1).mean(-1).sum()
        opt.zero_grad(); l.backward(); opt.step(); sch.step()
    return net
V = {"deep network": {}, "deep + US pretraining": dict(pre=1), "deep multi-task": dict(multi=1), "deep multi-task + states": dict(multi=1, st=1), "physics network": dict(phys=1), "physics + US pretraining": dict(phys=1, pre=1), "physics + US + multi-task + states": dict(phys=1, pre=1, multi=1, st=1)}
XT, TT, SI = T(H), targets(H), torch.tensor(H.st.map(states).values); XL, TL, SL = T(lv), targets(lv.drop(columns=[c for c in ("f",) if c in lv])), torch.tensor(lv.state.str.strip().str.lower().map(states).fillna(0).astype(int).values)
def job(n, k):
    torch.set_num_threads(1); torch.manual_seed(k); o = V[n]; phys, multi = bool(o.get("phys")), bool(o.get("multi")); r, tr, te = F[k]; net = Net(st=bool(o.get("st")))
    if o.get("pre"): fit(net, T(us), torch.zeros(len(us), dtype=torch.long), targets(us[["f"]]), 700, 4e-3, phys, False)
    x, t, s = XT[tr], TT[tr], SI[tr]
    if multi: x, t, s = torch.cat([x, XL]), torch.cat([t, TL]), torch.cat([s, SL])
    fit(net, x, s, t, 400 if o.get("pre") else 700, 1e-3 if o.get("pre") else 4e-3, phys, multi); net.eval()
    with torch.no_grad(): return n, k, out(net, XT[te], SI[te], phys)[..., 0].mean(0).numpy()
if __name__ == "__main__":
    import sys; V = {n: v for i, (n, v) in enumerate(V.items()) if len(sys.argv) < 2 or i % 2 == int(sys.argv[1])}
    print(len(H), "Indian lakes,", len(us), "US lakes for pretraining,", len(lv), "extra usable-part-only surveys"); P = {n: np.zeros((REPS, len(H))) for n in V}
    for n, k, p in Parallel(10)(delayed(job)(n, k) for n in V for k in range(25)): P[n][F[k][0], F[k][2]] = p
    Q = {n: p.mean(0) for n, p in P.items()}; pd.DataFrame(Q).to_csv(B / f"big_deep_oof{sys.argv[1] if len(sys.argv) > 1 else str()}.csv", index=False)
    from sklearn.ensemble import HistGradientBoostingRegressor as HG
    R = np.zeros((REPS, len(H)))
    for r, tr, te in F: R[r, te] = HG(loss="absolute_error", max_depth=3, learning_rate=.04, max_iter=300, min_samples_leaf=15, random_state=0).fit(X.iloc[tr], y[tr]).predict(X.iloc[te])
    print(score({"our model now": R.mean(0), **Q}, "our model now"))
