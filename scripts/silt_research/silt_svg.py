import json, sys
pts = json.load(open(sys.argv[1]))
names = {"gdw-1666":"Bhakra","gdw-336":"Hirakud","gdw-325":"Gandhi Sagar","gdw-334":"Sardar Sarovar"}
W,H = 960,540; L,R,T,B = 96,24,16,76
X0,X1,Y0,Y1 = 0,70,-10,70
sx = lambda v: L+(v-X0)/(X1-X0)*(W-L-R)
sy = lambda v: H-B-(v-Y0)/(Y1-Y0)*(H-T-B)
o = [f'<svg viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="IBM Plex Sans, Arial, sans-serif" role="img" aria-label="Laser whole-lake silt estimate versus CWC survey for 31 lakes">']
# 2x band
band = f'{sx(0)},{sy(0)} {sx(X1)},{sy(X1/2)} {sx(35)},{sy(70)}'
o.append(f'<polygon points="{band}" fill="#E6ECEA"/>')
for v in range(0,71,10):
    o.append(f'<line x1="{sx(v)}" x2="{sx(v)}" y1="{sy(Y0)}" y2="{sy(Y1)}" stroke="#DCE3E1" stroke-width="1"/>')
    o.append(f'<text x="{sx(v)}" y="{H-B+34}" text-anchor="middle" font-size="22" fill="#3E4C57">{v}</text>')
for v in range(-10,71,10):
    o.append(f'<line x1="{sx(X0)}" x2="{sx(X1)}" y1="{sy(v)}" y2="{sy(v)}" stroke="{"#10283A" if v==0 else "#DCE3E1"}" stroke-width="1"/>')
    o.append(f'<text x="{L-14}" y="{sy(v)+7}" text-anchor="end" font-size="22" fill="#3E4C57">{v}</text>')
o.append(f'<line x1="{sx(0)}" y1="{sy(0)}" x2="{sx(70)}" y2="{sy(70)}" stroke="#B7791F" stroke-width="2"/>')
o.append(f'<text x="{sx(58)}" y="{sy(66)}" font-size="22" fill="#8A5A12" text-anchor="end">same as survey</text>')
o.append(f'<text x="{sx(69)}" y="{sy(37)}" font-size="22" fill="#3E4C57" text-anchor="end">shaded: within 2×</text>')
o.append(f'<text x="{(L+W-R)/2}" y="{H-12}" text-anchor="middle" font-size="22" fill="#3E4C57">CWC survey, million m³ of silt a year</text>')
o.append(f'<text transform="translate(22,{(T+H-B)/2}) rotate(-90)" text-anchor="middle" font-size="22" fill="#3E4C57">Laser estimate, million m³ a year</text>')
for p in sorted(pts, key=lambda p: p["detected"]):
    x,y = sx(p["survey"]), sy(max(p["laser"],Y0))
    nm = names.get(p["rid"], p["rid"])
    tip = f'{nm}: laser {p["laser"]} (90% range {p["lo"]} to {p["hi"]}), survey {p["survey"]}'
    if p["detected"]:
        m = f'<circle cx="{x:.1f}" cy="{y:.1f}" r="8" fill="#10283A" stroke="#F4F6F5" stroke-width="2"/>'
    else:
        m = f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="#F4F6F5" stroke="#10283A" stroke-width="2"/>'
    o.append(f'<g><title>{tip}</title><circle cx="{x:.1f}" cy="{y:.1f}" r="16" fill="transparent"/>{m}</g>')
lab = {"gdw-1666":(14,-12,"start"),"gdw-336":(-14,-12,"end"),"gdw-325":(14,6,"start"),"gdw-334":(0,-18,"middle")}
for p in pts:
    if p["rid"] in lab:
        dx,dy,a = lab[p["rid"]]
        o.append(f'<text x="{sx(p["survey"])+dx:.1f}" y="{sy(p["laser"])+dy:.1f}" font-size="22" font-weight="600" fill="#10283A" text-anchor="{a}">{names[p["rid"]]}</text>')
o.append('</svg>')
print("\n".join(o))
