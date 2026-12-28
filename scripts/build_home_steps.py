"""Export one reservoir's saved grids for the home page's 'how it works' section.

The page draws the section live in WebGL from two images, so the scroll can step through the data itself:
  web/img/home/how/photo.jpg  Sentinel-2 true colour (basin3d_photo.jpg), cut to the depth grid's extent
  web/img/home/how/data.png   R = share of clear images with water at each spot (depth_raw.npz 'f')
                              G = measured bed depth, 1..255 scaled to the deepest point; 0 = not bed
                              B = where the silt sits (sediment.npz), square-root scaled
  web/img/home/how/meta.json  name, place, depth range, contour step and the silt source
Nothing new is computed beyond scaling. Run from the repo root:
  .venv/Scripts/python scripts/build_home_steps.py [rid]
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
RID = sys.argv[1] if len(sys.argv) > 1 else "gdw-1873"     # Majalgaon: wide, fully measured, CWC-surveyed
SRC = ROOT / "data" / "results" / RID
OUT = ROOT / "web" / "img" / "home" / "how"
PHOTO_W = 2400
UPSCALE = 2


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    raw = np.load(SRC / "depth_raw.npz")
    dep = np.load(SRC / "depth.npz")
    sed = np.load(SRC / "sediment.npz")["shape"].astype(float)
    bbox = [float(v) for v in dep["bbox"]]                     # lon0, lat0, lon1, lat1
    depth = np.nan_to_num(dep["depth"].astype(float))
    top = float(depth.max())

    # the photo, cut to the same extent as the grids
    b = json.loads((SRC / "basin3d.json").read_text())["bounds"]
    im = Image.open(SRC / "basin3d_photo.jpg").convert("RGB")
    W, H = im.size
    box = (round((bbox[0] - b[0]) / (b[2] - b[0]) * W), round((b[3] - bbox[3]) / (b[3] - b[1]) * H),
           round((bbox[2] - b[0]) / (b[2] - b[0]) * W), round((b[3] - bbox[1]) / (b[3] - b[1]) * H))
    im = im.crop(box)
    if im.width > PHOTO_W:
        im = im.resize((PHOTO_W, round(im.height * PHOTO_W / im.width)), Image.LANCZOS)
    im.save(OUT / "photo.jpg", quality=84, optimize=True, progressive=True)

    f = np.clip(raw["f"] / 1000.0 * (raw["zone"] == 1), 0, 1)
    g = np.where(depth > 0, 1 + np.round(depth / top * 254), 0)
    s = np.sqrt(np.clip(sed / max(sed.max(), 1e-12), 0, 1))
    # twice the grid's resolution, smoothly resampled, so edges are not blocky when stretched full screen
    size = (f.shape[1] * UPSCALE, f.shape[0] * UPSCALE)
    up = lambda a: np.asarray(Image.fromarray(a.astype(np.float32), "F").resize(size, Image.BICUBIC))
    gu = up(g)
    gu = np.where(up((g > 0).astype(float)) > 0.5, np.clip(gu, 1, 255), 0)        # keep 0 = not bed
    rgba = np.dstack([np.clip(np.round(up(f * 255)), 0, 255), np.round(gu),
                      np.clip(np.round(up(s * 255)), 0, 255), np.full(gu.shape, 255)]).astype(np.uint8)
    Image.fromarray(rgba, "RGBA").save(OUT / "data.png", optimize=True)

    res = json.loads((SRC / "reservoir.json").read_text(encoding="utf-8"))
    sj = json.loads((SRC / "sediment.json").read_text())
    step = next(v for v in (0.5, 1, 2, 5, 10, 20) if top / v <= 14)
    meta = {"rid": RID, "name": res["name"].split(" (")[0], "lat": round(res["lat"], 3), "lon": round(res["lon"], 3),
            "aspect": round(im.width / im.height, 4), "max_depth_m": round(top, 1), "contour_m": step,
            "silt_kind": sj.get("kind"), "silt_source": sj.get("source"), "loss_now_mcm": sj.get("loss_now_mcm"),
            "original_mcm": sj.get("original_mcm"), "year_built": sj.get("year_built")}
    (OUT / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(meta, im.size, rgba.shape)


if __name__ == "__main__":
    main()
