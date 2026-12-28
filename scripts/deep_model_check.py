"""Score deep-part (below lowest seen level) models against CWC resurvey gross storage. Run: PYTHONPATH=. python scripts/deep_model_check.py"""
import json,glob,os,warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from ris import catalog, storage, depthmap
rows=[]
for f in sorted(glob.glob("data/results/*/validation_survey.json")):
    v=json.load(open(f)); d=v.get("deep") or {}; g=d.get("gross_comparison")
    if not g: continue
    folder=os.path.dirname(f); rid=os.path.basename(folder); gid=int(rid.split("-")[1])
    res=catalog.get_reservoir(gid); s=v["satellite"]
    mddl,frl,lo=s["level_lo_m"],s["level_hi_m"],s["observed_levels_m"][0]
    pairs=pd.read_csv(folder+"/pairs.csv"); pairs["date"]=pd.to_datetime(pairs.date)
    r=pairs[pairs.date.dt.year>=pairs.date.dt.year.max()-9]
    c=storage.fit_curve(r.level_m.to_numpy(), r.area_km2.to_numpy())
    floor=depthmap._bed_floor(res,frl); a_lo=float(c.area(lo)); slope=float(np.polyval(np.polyder(c.coef),lo))
    zcut=min(mddl,lo); live=s["live_mcm"]; svy=g["survey_gross_now_mcm"]
    def V_profile(zs,fr):
        z=np.linspace(zs.min(),zcut,400); return float(np.trapezoid(a_lo*np.interp(z,zs,fr,left=0,right=1),z)) if zcut>zs.min() else 0.0
    cur=d["dead_mcm"]
    # tangent
    b=lo-a_lo/slope if slope>0 else lo-1
    if floor is not None: b=max(b,min(floor,lo-1))
    zt=np.linspace(b,lo,50); tang=V_profile(zt,(zt-b)/(lo-b))
    out={"rid":rid,"name":res.name[:16],"svy":svy,"cur":100*(live+cur-svy)/svy,"tan":100*(live+tang-svy)/svy}
    if floor is not None and floor<lo-1 and slope>0:
        h=lo-floor
        p1=max(slope*h/a_lo,1.0); zp=np.linspace(floor,lo,400); out["pow_d"]=100*(live+V_profile(zp,((zp-floor)/h)**p1)-svy)/svy; out["p1"]=round(p1,2)
        ok=r.level_m>floor+0.5
        p2,_=np.polyfit(np.log(r.level_m[ok]-floor),np.log(r.area_km2[ok]),1); p2=max(p2,0.3)
        out["pow_fit"]=100*(live+V_profile(zp,((zp-floor)/h)**p2)-svy)/svy; out["p2"]=round(p2,2)
        out["floor"]=round(floor,1); out["lo"]=lo
    rows.append(out)
df=pd.DataFrame(rows); pd.set_option("display.width",200); print(df.round(1).to_string())
for k in ["cur","tan","pow_d","pow_fit"]:
    x=df[k].dropna(); print(k,"n",len(x),"median",round(x.median(),1),"median|e|",round(x.abs().median(),1),"mean|e|",round(x.abs().mean(),1),"max|e|",round(x.abs().max(),1))
