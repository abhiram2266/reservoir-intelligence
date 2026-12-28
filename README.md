# Reservoir Intelligence System (RIS)

Search any reservoir in the world. Using only free satellite data, RIS shows:

- how its water area has changed since 1985
- how much storage it has lost to sediment
- where the reservoir bed has risen (sediment hotspots)
- which parts of the catchment the sediment comes from
- what could happen by 2035

Every number carries a label: **Observed**, **Satellite**, **Modelled** or **Projected**.

---

## Setup (one time, about 20 minutes)

### 1. Python packages
```
cd reservoir-intelligence
python -m venv .venv
.venv\Scripts\activate          (Windows)   |   source .venv/bin/activate   (Mac/Linux)
pip install -r requirements.txt
```

### 2. Google Earth Engine (required, free)
1. Go to https://code.earthengine.google.com/register and sign in with a Google account.
2. Choose **"Use with a Cloud project" → "Unpaid usage" → "Academia & Research"** (or another
   noncommercial type), then **create a new Cloud project**. Note its **project ID** (for example
   `ris-reservoirs`).
3. In the terminal (with the virtual environment active):
   ```
   earthengine authenticate
   ```
   A browser window opens; allow access.
4. Copy `.env.example` to `.env` and set `GEE_PROJECT=<your project ID>`.

Free quota: 150 compute-hours a month on the Community tier. That is enough for dozens of new
reservoirs a month; weekly updates cost much less than a first analysis.

### 3. Water levels (optional, free, strongly recommended)
Storage loss and bed maps need water levels. Add either or both of these to `.env`:
- **NASA Earthdata login**: register at https://urs.earthdata.nasa.gov, then set
  `EARTHDATA_USERNAME` and `EARTHDATA_PASSWORD`. Used once per reservoir to find its SWOT lake.
  SWOT levels (2023 onward) are then downloaded without a login.
- **DAHITI API key**: register at https://dahiti.dgfi.tum.de/en/register/ and set `DAHITI_API_KEY`.
  This gives older satellite water levels (often 2000s onward), which you need to compare eras.

You can also upload gauge data as a CSV on the dashboard's **Data & methods** page
(columns `date,level_m`).

### 4. Reservoir list (already built)
`data/catalog.parquet` and `data/reservoir_polygons.parquet` come from Global Dam Watch v1.0
(41,145 dams, CC BY 4.0). To rebuild them, download `GDW_v1_0_shp.zip` (70 MB) from
https://figshare.com/articles/dataset/25988293, unzip it into `data/raw/gdw/`, and run
`python scripts/build_catalog.py`.

---

## Use

**Web app** (own back end and front end, dark theme, no Streamlit):
```
python -m server            # then open http://127.0.0.1:8600
python -m server 9000       # another port
```
Search a reservoir, then press **Analyse**. The first run takes a few minutes; after that it opens
instantly.

**Command line:**
```
python scripts/run_reservoir.py --query "Mettur"
python scripts/run_reservoir.py --gdw-id 367 --steps levels storage bedmap forecast
python scripts/precompute.py --india-top 100      # analyse the 100 largest Indian reservoirs
python scripts/precompute.py --update             # weekly refresh of everything analysed
```

**Tests:**
```
pytest -q
```

---

## Free hosting

1. Push this folder to a **public GitHub repository**. Do not commit `.env`; it is in `.gitignore`.
2. Create an Earth Engine **service account**: in Google Cloud Console → IAM → Service accounts →
   create one → Keys → add a JSON key. Then register the service account email for Earth Engine at
   https://signup.earthengine.google.com/#!/service_accounts.
3. Any free Python host that runs a web process (for example Render or Fly.io free tiers): start
   command `HOST=0.0.0.0 python -m server $PORT` behind the host's proxy. Set `GEE_PROJECT`,
   `GEE_SERVICE_ACCOUNT_JSON` (the JSON key's contents) and any optional keys as environment variables.
4. **Weekly auto-update**: add the same values as GitHub repository *Secrets*. The workflow in
   `.github/workflows/weekly-update.yml` runs every Monday and commits fresh results.

---

## How it works (short version)

| Step | Method | Data |
|---|---|---|
| Water area | MNDWI > 0 on cloud-free pixels; cloud gaps filled from 37-year water history | Landsat 5/7/8/9, Sentinel-2, JRC GSW |
| Water level | SWOT + altimetry + uploads; height references aligned on common days | SWOT (Hydrocron), DAHITI |
| Storage loss | Area-vs-level curve per era; volume between curves; bootstrap 5–95 % range | Above |
| Bed change | Under water in f % of images → bed at the level exceeded f % of the time; compare eras | Above |
| Potential zones | Index of water-frequency loss, inlet closeness, shallowness (not a measurement) | JRC GSW, MERIT Hydro |
| Catchment | HydroBASINS level 12 upstream search; inlets from MERIT flow accumulation | HydroSHEDS, MERIT |
| Erosion | RUSLE (rain × soil × slope × cover); delivery ratio; Brune trap efficiency | CHIRPS, OpenLandMap, MERIT DEM, ESA WorldCover |
| Muddy water | NDTI over water at inlets; paired with heavy-rain events | Landsat 8/9, Sentinel-2, CHIRPS |
| Forecast | Straight-line extension of measured rates; wet-year scenario via rainfall erosivity | Above |

**Limits:**
- Deposition in deep water is not measured.
- Satellite storage loss covers only the levels seen in both eras, so it is a lower bound.
- Erosion figures are order-of-magnitude.
- The muddy-water indicator is not calibrated.
- Do not use this dashboard alone to decide on desilting.

## Project layout
```
server/api.py          web back end (Starlette): JSON API + serves web/
web/                   front end: plain JS modules, MapLibre maps, ECharts charts, no build step
ris/viewer3d.py        3D block-model bed viewer and as-built/today/future timeline (three.js)
ris/map3d.py           3D terrain maps (MapLibre)
ris/scene.py           dam wall, water today, sediment model (amount, where, when)
ris/validate.py        trust grades: ICESat-2 dry-bed check, model vs measured bed change
ris/catalog.py         reservoir search (Global Dam Watch + OpenStreetMap fallback)
ris/water.py           water area from satellites
ris/levels.py          water levels (SWOT, DAHITI, uploads) + pairing with images
ris/storage.py         area-level curves and storage loss
ris/bedmap.py          exposed-bed change + potential deposition zones
ris/catchment.py       catchment, sub-basins, inlets, upstream dams
ris/erosion.py         RUSLE soil loss, delivery ratio, trap efficiency
ris/rainfall.py        catchment rainfall and heavy-rain events
ris/turbidity.py       muddy-water indicator and rain-event pairing
ris/forecast.py        projections and threshold year
ris/assess.py          data availability, analysis level, suggestions
ris/pipeline.py        runs all steps, saves results to data/results/<id>/
scripts/               catalog build, single run, batch/weekly update
```
