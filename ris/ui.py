"""Shared colours, chart styling and small HTML helpers for the Streamlit dashboard."""
from __future__ import annotations

import plotly.graph_objects as go

from .provenance import Kind

# Dark theme. Categorical order = dataviz reference palette, dark steps (validated on the #111418 surface:
# lightness band, chroma, CVD and normal-vision separation, 3:1 contrast all pass)
SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
TEXT, TEXT2, GRID, AXIS = "#e8ecef", "#9aa4ad", "#2a3038", "#47505a"
SURFACE, SURFACE2 = "#111418", "#1a1f26"

SENSOR_GROUP = {"L5": "Landsat 5/7", "L7": "Landsat 5/7", "L8": "Landsat 8/9", "L9": "Landsat 8/9", "S2": "Sentinel-2"}
SENSOR_COLOUR = {"Landsat 5/7": SERIES[0], "Landsat 8/9": SERIES[1], "Sentinel-2": SERIES[2]}

# Diverging blue <-> red with grey midpoint, for bed change classes
CLASS_COLOUR = {
    "Possible erosion": "#2370cd",
    "Stable": "#5d6670",
    "Low deposition": "#f4a582",
    "Moderate deposition": "#e0533f",
    "High deposition": "#a50f15",
    "No data": "#2a3038",
}
POTENTIAL_COLOUR = {"Low potential": "#fde3cf", "Medium potential": "#f59a5b", "High potential": "#b5440b"}

KIND_COLOUR = {Kind.OBSERVED.value: "#53c556", Kind.SATELLITE.value: "#5aa7f2",
               Kind.MODELLED.value: "#f0a04b", Kind.PROJECTED.value: "#b99cf2"}


def badge(kind: str, source: str = "") -> str:
    c = KIND_COLOUR.get(kind, "#666666")
    src = f'<span style="color:{TEXT2};font-size:0.8em"> &middot; {source}</span>' if source else ""
    return (f'<span style="border:1px solid {c};color:{c};border-radius:10px;padding:0 7px;'
            f'font-size:0.75em;font-weight:600">{kind}</span>{src}')


def style(fig: go.Figure, title: str = "", height: int = 380, y_title: str = "", x_title: str = "") -> go.Figure:
    fig.update_layout(
        title={"text": title, "font": {"size": 15, "color": TEXT}, "x": 0},
        height=height, margin={"l": 10, "r": 10, "t": 40 if title else 10, "b": 40},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font={"family": 'system-ui, -apple-system, "Segoe UI", sans-serif', "color": TEXT2, "size": 12},
        legend={"orientation": "h", "yanchor": "top", "y": -0.12, "xanchor": "left", "x": 0},
        hovermode="x unified" if fig.data and fig.data[0].type == "scatter" and fig.data[0].mode == "lines" else "closest",
        hoverlabel={"bgcolor": SURFACE2, "font_color": TEXT, "bordercolor": AXIS},
    )
    fig.update_xaxes(title=x_title, showgrid=False, linecolor=AXIS, ticks="outside", tickcolor=AXIS)
    fig.update_yaxes(title=y_title, gridcolor=GRID, zeroline=False, linecolor=AXIS)
    return fig


def fmt(v, digits: int = 1, unit: str = "") -> str:
    if v is None:
        return "-"
    try:
        s = f"{v:,.{digits}f}"
    except (TypeError, ValueError):
        return str(v)
    return f"{s} {unit}".strip()


def _hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def depth_rgba(depth, measured, vmax: float, step: float, palette: list[str]):
    """RGBA picture of a depth grid: sequential blues (pale = shallow), the modelled part lightly veiled,
    thin white contour lines every `step` m. Transparent outside the reservoir."""
    import numpy as np
    ok = ~np.isnan(depth)
    cols = np.array([_hex_rgb(p) for p in palette], float)
    t = np.clip(np.nan_to_num(depth) / max(vmax, 1e-6), 0, 1) * (len(cols) - 1)
    i0 = np.floor(t).astype(int).clip(0, len(cols) - 2)
    w = (t - i0)[..., None]
    rgb = cols[i0] * (1 - w) + cols[i0 + 1] * w
    veil = ok & (measured == 0)
    rgb[veil] = rgb[veil] * 0.72 + 255 * 0.28
    band = np.where(ok, np.floor(np.nan_to_num(depth) / step), -1)
    edge = np.zeros_like(ok)
    edge[:-1, :] |= band[:-1, :] != band[1:, :]
    edge[:, :-1] |= band[:, :-1] != band[:, 1:]
    edge &= ok
    rgb[edge] = rgb[edge] * 0.35 + 255 * 0.65
    alpha = np.where(ok, 235, 0)
    return np.dstack([rgb, alpha]).astype(np.uint8)
