"""Realistic 3D map of a reservoir in the browser with MapLibre GL JS (open source, no key or account).

Layers, bottom to top:
  * Esri World Imagery (satellite / aerial photos; sharp enough for roads and buildings up close);
  * hillshade from the terrain, so valleys read as valleys (without shading, bright dry riverbeds look like
    ridges - a well-known relief illusion);
  * optional: our depth map draped over the reservoir (pale = shallow, dark = deep, modelled part veiled);
  * OpenStreetMap roads, buildings, rivers and place names (OpenFreeMap vector tiles);
  * 3D terrain from Mapterhorn open terrain tiles (Copernicus DEM; Terrarium encoding), sky and haze.

Only the page is built here (an HTML string); tiles stream from the open servers straight to the browser.
"""
from __future__ import annotations

import base64
import io
import json

import numpy as np

MAPLIBRE = "https://unpkg.com/maplibre-gl@5/dist/maplibre-gl"
IMAGERY = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
TERRAIN = "https://tiles.mapterhorn.com/{z}/{x}/{y}.webp"   # Mapterhorn: open terrain, Copernicus GLO-30 based
VECTOR = "https://tiles.openfreemap.org/planet"
GLYPHS = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf"
ATTRIBUTION = ("Imagery © Esri, Maxar, Earthstar Geographics · Terrain © Mapterhorn (Copernicus DEM) · "
               "Map data © OpenStreetMap contributors, OpenMapTiles, OpenFreeMap")


SMOOTH_FACTOR = 4      # overlay drawn 4x finer than the 30 m grid, so it reads as a surface, not as squares
DEM_MAXZOOM = 12       # 512 px tiles at z12 are ~20 m: as fine as the 30 m source, no wasted downloads


def _smooth_upsample(depth: np.ndarray, measured: np.ndarray, f: int) -> tuple[np.ndarray, np.ndarray]:
    """Upsample the depth grid f times with smooth (bilinear) values and a smooth shoreline.

    Depth: NaN-aware - values are spread with weights so the lake edge does not pull depths toward zero.
    Shoreline: the wet mask is upsampled the same way and cut at one half. The measured/modelled split is
    lightly blurred first, so the veil follows regions instead of single 30 m cells."""
    from scipy import ndimage
    if f <= 1:
        return depth, measured
    ok = ~np.isnan(depth)
    w = ok.astype(float)
    num = ndimage.zoom(np.where(ok, depth, 0.0), f, order=1)
    den = ndimage.zoom(w, f, order=1)
    d = np.where(den >= 0.5, num / np.maximum(den, 1e-6), np.nan)
    m = ndimage.gaussian_filter((measured > 0).astype(float), 1.5)
    m = ndimage.zoom(m, f, order=1) >= 0.5
    return d, m.astype(np.uint8)


def depth_overlay(rid: str, max_px: int = 2400) -> dict | None:
    """Depth map as a transparent PNG (data URI) with its four corner coordinates, or None."""
    from PIL import Image
    from . import depthmap
    from .ui import depth_rgba
    g = depthmap.load(rid)
    if g is None:
        return None
    d = g["depth"]
    ok = ~np.isnan(d)
    rows, cols = np.where(ok.any(1))[0], np.where(ok.any(0))[0]
    d, meas = d[rows.min():rows.max() + 1, cols.min():cols.max() + 1], \
        g["measured"][rows.min():rows.max() + 1, cols.min():cols.max() + 1]
    minx, _, _, maxy = g["bbox"]
    s = g["step"]
    x0, x1 = minx + cols.min() * s, minx + (cols.max() + 1) * s
    y1, y0 = maxy - rows.min() * s, maxy - (rows.max() + 1) * s
    vmax = float(np.nanpercentile(d, 99.5))
    d, meas = _smooth_upsample(d, meas, max(1, min(SMOOTH_FACTOR, max_px // max(d.shape))))
    rgba = depth_rgba(d, meas, vmax, 2 * depthmap.nice_step(vmax), depthmap.DEPTH_PALETTE)  # fewer lines over photo
    im = Image.fromarray(rgba)
    if max(im.size) > max_px:
        im.thumbnail((max_px, max_px), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return {"url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
            "coordinates": [[x0, y1], [x1, y1], [x1, y0], [x0, y0]], "max_depth_m": vmax}


def _style(overlay: dict | None, depth_opacity: float, extra_sources: dict | None = None,
           extra_layers: list | None = None) -> dict:
    sources = {
        "imagery": {"type": "raster", "tiles": [IMAGERY], "tileSize": 256, "maxzoom": 19},
        "dem": {"type": "raster-dem", "tiles": [TERRAIN], "encoding": "terrarium", "tileSize": 512,
                "maxzoom": DEM_MAXZOOM},
        "dem-shade": {"type": "raster-dem", "tiles": [TERRAIN], "encoding": "terrarium", "tileSize": 512,
                      "maxzoom": DEM_MAXZOOM},     # separate source for shading (MapLibre's advice for terrain + hillshade)
        "osm": {"type": "vector", "url": VECTOR},
    }
    layers = [
        {"id": "imagery", "type": "raster", "source": "imagery",
         "paint": {"raster-saturation": -0.1, "raster-contrast": 0.08, "raster-brightness-max": 0.95}},
        {"id": "hillshade", "type": "hillshade", "source": "dem-shade",
         "paint": {"hillshade-exaggeration": 0.35, "hillshade-shadow-color": "#2b2b2b",
                   "hillshade-highlight-color": "#ffffff", "hillshade-illumination-anchor": "map"}},
    ]
    if overlay:
        sources["depth"] = {"type": "image", "url": overlay["url"], "coordinates": overlay["coordinates"]}
        layers.append({"id": "depth", "type": "raster", "source": "depth",
                       "paint": {"raster-opacity": depth_opacity, "raster-resampling": "linear"}})
    road = ["match", ["get", "class"], ["motorway", "trunk"], "#ffd27a", ["primary", "secondary"], "#ffe9b0",
            "#f4f4f4"]
    layers += [
        {"id": "waterway", "type": "line", "source": "osm", "source-layer": "waterway", "minzoom": 9,
         "paint": {"line-color": "#7ec3ef", "line-opacity": 0.55,
                   "line-width": ["interpolate", ["linear"], ["zoom"], 9, 0.4, 14, 2]}},
        {"id": "roads", "type": "line", "source": "osm", "source-layer": "transportation", "minzoom": 9,
         "filter": ["in", ["get", "class"], ["literal", ["motorway", "trunk", "primary", "secondary",
                                                         "tertiary", "minor", "service", "track"]]],
         "paint": {"line-color": road, "line-opacity": 0.75,
                   "line-width": ["interpolate", ["linear"], ["zoom"], 9, 0.5, 13, 1.4, 16, 4]}},
        {"id": "buildings", "type": "fill", "source": "osm", "source-layer": "building", "minzoom": 13,
         "paint": {"fill-color": "#f2e6d0", "fill-opacity": 0.55}},
    ]
    sources.update(extra_sources or {})
    layers += list(extra_layers or [])          # our layers sit above the base map, below the labels
    layers += [
        {"id": "places", "type": "symbol", "source": "osm", "source-layer": "place",
         "filter": ["in", ["get", "class"], ["literal", ["city", "town", "village"]]],
         "layout": {"text-field": ["coalesce", ["get", "name:en"], ["get", "name"]],
                    "text-font": ["Noto Sans Regular"], "text-size": 12},
         "paint": {"text-color": "#ffffff", "text-halo-color": "#000000", "text-halo-width": 1.2}},
        {"id": "water-names", "type": "symbol", "source": "osm", "source-layer": "water_name",
         "layout": {"text-field": ["coalesce", ["get", "name:en"], ["get", "name"]],
                    "text-font": ["Noto Sans Italic"], "text-size": 13},
         "paint": {"text-color": "#d6f0ff", "text-halo-color": "#06324d", "text-halo-width": 1.2}},
    ]
    return {"version": 8, "glyphs": GLYPHS, "sources": sources, "layers": layers,
            "sky": {"sky-color": "#9cc7ec", "horizon-color": "#e8eef2", "fog-color": "#e8eef2",
                    "sky-horizon-blend": 0.6, "horizon-fog-blend": 0.6, "fog-ground-blend": 0.35}}


def html(center: tuple[float, float], zoom: float, exaggeration: float, overlay: dict | None = None,
         depth_opacity: float = 0.85, dam: tuple[float, float] | None = None, height: int = 620,
         bearing: float = -20, pitch: float = 62, extra_sources: dict | None = None,
         extra_layers: list | None = None, fits: list[tuple[str, list[float]]] | None = None,
         popup_layers: list[str] | None = None) -> str:
    """A self-contained page with the 3D map (for streamlit.components.v1.html).
    extra_sources / extra_layers: more MapLibre sources and layers (above the base map, below labels);
    fits: buttons that fly to a box, e.g. [("Reservoir", bbox), ("Whole catchment", bbox)];
    popup_layers: layers whose features show their "popup" property when clicked."""
    style = json.dumps(_style(overlay, depth_opacity, extra_sources, extra_layers))
    dam_js = (f"new maplibregl.Marker({{color:'#e5484d', scale:0.8}}).setLngLat([{dam[0]},{dam[1]}])"
              f".setPopup(new maplibregl.Popup().setText('Dam')).addTo(map);") if dam else ""
    btns = "".join(f'<button onclick="fit({i})">{label}</button>' for i, (label, _) in enumerate(fits or []))
    boxes = json.dumps([b for _, b in (fits or [])])
    pop_js = "".join(
        f"map.on('click','{lid}',e=>{{const p=e.features[0].properties.popup; if(p) new maplibregl.Popup()"
        f".setLngLat(e.lngLat).setHTML(p).addTo(map);}});"
        f"map.on('mouseenter','{lid}',()=>map.getCanvas().style.cursor='pointer');"
        f"map.on('mouseleave','{lid}',()=>map.getCanvas().style.cursor='');" for lid in (popup_layers or []))
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="{MAPLIBRE}.css"><script src="{MAPLIBRE}.js"></script>
<style>html,body,#map{{margin:0;height:{height}px;width:100%;border-radius:8px;font-family:sans-serif}}
.maplibregl-ctrl-attrib{{font-size:10px}}
#fits{{position:absolute;top:10px;left:10px;z-index:2;display:flex;gap:6px}}
#fits button{{font:12px sans-serif;padding:5px 10px;border:0;border-radius:6px;background:rgba(255,255,255,.92);
  box-shadow:0 1px 4px rgba(0,0,0,.3);cursor:pointer}}
#fits button:hover{{background:#fff}}
.maplibregl-popup-content{{font:12px/1.45 sans-serif}}</style></head><body>
<div id="fits">{btns}</div><div id="map"></div><script>
const map = new maplibregl.Map({{container:'map', style:{style}, center:[{center[0]},{center[1]}],
  zoom:{zoom}, pitch:{pitch}, bearing:{bearing}, maxPitch:80, attributionControl:false}});
map.addControl(new maplibregl.AttributionControl({{compact:true, customAttribution:{json.dumps(ATTRIBUTION)}}}));
map.addControl(new maplibregl.NavigationControl({{visualizePitch:true}}));
map.on('load', () => {{ map.setTerrain({{source:'dem', exaggeration:{exaggeration}}}); }});
const BOXES = {boxes};
function fit(i) {{ const b = BOXES[i]; map.fitBounds([[b[0],b[1]],[b[2],b[3]]], {{padding:40, pitch:{pitch},
  bearing:{bearing}, duration:2500}}); }}
{pop_js}
{dam_js}
</script></body></html>"""
