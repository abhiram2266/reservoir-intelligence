"""EXPLORE lakes only. Which model family predicts silt share best? Same lake-grouped CV 5x5 as total_target_test."""
import sys; sys.path.insert(0,".")  # run from the project folder
import numpy as np,pandas as pd,warnings; warnings.filterwarnings("ignore")
from joblib import Parallel,delayed
from sklearn.ensemble import *
from sklearn.gaussian_process import GaussianProcessRegressor as GP
from sklearn.gaussian_process.kernels import *
from sklearn.pipeline import make_pipeline as mp
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR
from sklearn.linear_model import QuantileRegressor,HuberRegressor
from sklearn.model_selection import KFold
from scipy.stats import wilcoxon
from ris.siltmodel import total_X
t=pd.read_csv("data/benchmark/gap1_truth.csv");t["lake"]=(t.state.fillna("").str.lower()+"|"+t.name_river.fillna("").str.lower()).str.strip()
H=t[(t.method=="hydrographic")&t.gross0.gt(0)&t.gross_loss.gt(0)&t.year_survey.gt(t.year_built)&t.catchment_km2.gt(0)].copy()
part=pd.read_csv("data/benchmark/gap1_total_split.csv").drop_duplicates("lake").set_index("lake").part
H=H[H.lake.map(part)=="EXPLORE"].drop_duplicates("lake").reset_index(drop=True); H["f"]=(H.gross_loss/H.gross0).clip(1e-4,.95)
X=total_X(H.year_survey-H.year_built,H.gross0,H.catchment_km2,H.year_built); Z=X.drop(columns="c_over_catch"); y=np.log(H.f.values)
st=pd.get_dummies(H.state).astype(float); Xs=pd.concat([Z,st*.7],axis=1)
hg=lambda s=0:HistGradientBoostingRegressor(loss="absolute_error",max_depth=3,learning_rate=.04,max_iter=300,min_samples_leaf=15,random_state=s)
gp=lambda:mp(StandardScaler(),GP(ConstantKernel(1)*RBF([1.]*Z.shape[1],(.2,50))+WhiteKernel(.5),normalize_y=True,random_state=0))
gpm=lambda:mp(StandardScaler(),GP(ConstantKernel(1)*Matern([2.]*Z.shape[1],(.2,50),nu=1.5)+WhiteKernel(.5),normalize_y=True,random_state=0))
M={"HGB now":(hg,X),
"HGB bagged":(lambda:BaggingRegressor(hg(),30,max_samples=.8,bootstrap=False,random_state=0),X),
"HGB slow, shallow":(lambda:HistGradientBoostingRegressor(loss="absolute_error",max_depth=2,learning_rate=.03,max_iter=250,min_samples_leaf=20),X),
"ExtraTrees":(lambda:ExtraTreesRegressor(400,min_samples_leaf=5,random_state=0),X),
"RandomForest":(lambda:RandomForestRegressor(400,min_samples_leaf=6,max_features=.5,random_state=0),X),
"GP RBF":(gp,Z),"GP Matern":(gpm,Z),
"SVR":(lambda:mp(StandardScaler(),SVR(C=1,epsilon=.2,gamma=.1)),Z),
"SVR+state":(lambda:mp(StandardScaler(with_std=False),SVR(C=1,epsilon=.2,gamma=.1)),Xs),
"Median regression":(lambda:mp(StandardScaler(),QuantileRegressor(quantile=.5,alpha=0)),Z)}
F=[(r,tr,te) for r in range(5) for tr,te in KFold(5,shuffle=True,random_state=r).split(X)]
def one(n,k): mk,XX=M[n]; r,tr,te=F[k]; return n,r,te,mk().fit(XX.iloc[tr],y[tr]).predict(XX.iloc[te])
P={n:np.zeros((5,len(H))) for n in M}
for n,r,te,p in Parallel(12)(delayed(one)(n,k) for n in M for k in range(25)): P[n][r,te]=p
P={n:p.mean(0) for n,p in P.items()}
P["mean HGB+ET+GP+SVR"]=np.mean([P["HGB bagged"],P["ExtraTrees"],P["GP Matern"],P["SVR"]],0)
f=H.f.values; e0=None
print(len(H),"lakes")
for n,p in P.items():
    q=np.clip(np.exp(p),0,.95); s=abs(q/f-1)*100; c=abs((1-q)/(1-f)-1)*100; l=abs(p-y); pp=abs(q-f)*100
    if e0 is None:e0=l,c
    print(f"{n:22s} silt med {np.median(s):5.1f}% factor x{np.exp(np.median(l)):.2f} within25% {np.mean(s<25):.0%} | capacity med {np.median(c):4.1f}% within10 {np.mean(c<10):.0%} p90 {np.quantile(c,.9):4.1f}% | p(log) {wilcoxon(l,e0[0]).pvalue if n!='HGB now' else 1:.3f}")
