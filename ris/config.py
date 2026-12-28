"""Central settings: paths, credentials (from .env) and tunable constants."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
RESULTS_DIR = Path(os.getenv("RIS_RESULTS_DIR", DATA_DIR / "results"))  # override for testing
CATALOG_PATH = DATA_DIR / "catalog.parquet"          # dam points + attributes (searchable)
POLYGONS_PATH = DATA_DIR / "reservoir_polygons.parquet"  # simplified reservoir outlines
GDW_DIR = RAW_DIR / "gdw" / "GDW_v1_0_shp"

# --- credentials (all optional; features degrade gracefully when missing) ---
GEE_PROJECT = os.getenv("GEE_PROJECT", "")
GEE_SERVICE_ACCOUNT_JSON = os.getenv("GEE_SERVICE_ACCOUNT_JSON", "")  # path or raw JSON (for hosting)
EARTHDATA_USERNAME = os.getenv("EARTHDATA_USERNAME", "")
EARTHDATA_PASSWORD = os.getenv("EARTHDATA_PASSWORD", "")
DAHITI_API_KEY = os.getenv("DAHITI_API_KEY", "")

# --- method constants (versioned so every result records how it was made) ---
METHOD_VERSION = "0.1.0"
START_YEAR = 1985
MNDWI_THRESHOLD = 0.0          # water if MNDWI > threshold
MIN_CLEAR_FRACTION = 0.75      # skip images where < 75% of the reservoir is visible
CURVE_MIN_CLEAR = 0.85         # stricter: images used for area-level curves
GAPFILL_OCC_PERCENTILE = 20    # JRC occurrence percentile among clear water pixels used to fill gaps
REGION_BUFFER_M = 1000         # analysis region = reservoir outline buffered by this
LEVEL_MATCH_DAYS = 2           # max days between an image and the water level paired with it
ERA_LENGTH_YEARS = 10
GRID_CELL_M = 250
HEAVY_RAIN_PERCENTILE = 95     # 3-day catchment rainfall above this percentile = heavy-rain event
FORECAST_END_YEAR = 2035

USER_AGENT = "reservoir-intelligence-system/0.1 (research prototype)"

for _d in (DATA_DIR, RAW_DIR, RESULTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)
