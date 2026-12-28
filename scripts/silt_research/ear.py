"""Survey-free total silt from the satellite-measured band loss, by inverting the Empirical Area-Reduction method
(Borland & Miller 1958; Strand & Pemberton 1982 coefficients).

The method distributes a reservoir's sediment over relative depth p = (z - riverbed) / (full level - riverbed) with
a type curve a(p) = C p^m1 (1-p)^m2 chosen by the reservoir's shape. Inverted: the share of all silt that lies in
the band [z0, z1] is  F = int_{p0}^{p1} a dp / int_0^1 a dp, so  total = band loss / F.

Reservoir type from the shape exponent M (capacity ~ depth^M): M >= 3.5 lake (I), 2.5-3.5 flood plain-foothill (II),
1.5-2.5 hill (III), < 1.5 gorge (IV). M is fitted from the satellite's own (level, area) pairs: area ~ depth^(M-1).
Simplification: no iteration on the new zero-elevation (fine while the bottom is not filled to the outlet).
"""
import numpy as np

TYPES = {"I": (5.074, 1.85, 0.35), "II": (2.487, 0.57, 0.41), "III": (16.967, 1.15, 2.32), "IV": (1.486, -0.25, 1.34)}


def type_of(M: float) -> str:
    return "I" if M >= 3.5 else "II" if M >= 2.5 else "III" if M >= 1.5 else "IV"


def shape_exponent(z, area, floor):
    """M from log(area) = (M-1) log(z - floor) + c, on scenes above the riverbed."""
    z, area = np.asarray(z, float), np.asarray(area, float)
    ok = (z - floor > 1) & (area > 0)
    if ok.sum() < 10:
        return None
    s = np.polyfit(np.log(z[ok] - floor), np.log(area[ok]), 1)[0]
    return float(s + 1)


def shape_from_design(area_full_km2, depth_m, capacity_mcm):
    """M = A_full * H / V for V ~ depth^M (dA/dh form): uses the lake's full area (satellite), dam height and design
    capacity (dam register): steadier than a fit over the narrow level range the satellite sees."""
    if not (area_full_km2 and depth_m and capacity_mcm):
        return None
    return float(area_full_km2 * depth_m / capacity_mcm)


def band_share(t: str, p0: float, p1: float, n: int = 4000) -> float:
    C, m1, m2 = TYPES[t]
    p = np.linspace(1e-4, 1 - 1e-4, n)
    a = C * p ** m1 * (1 - p) ** m2
    inb = (p >= p0) & (p <= p1)
    return float(np.trapezoid(a * inb, p) / np.trapezoid(a, p))


def total_from_band(lost_band, z0, z1, floor, full, M):
    H = full - floor
    if H <= 0 or M is None:
        return None
    t = type_of(M)
    p0, p1 = max((z0 - floor) / H, 0.0), min((z1 - floor) / H, 1.0)
    F = band_share(t, p0, p1)
    return {"type": t, "M": round(M, 2), "p_band": [round(p0, 3), round(p1, 3)], "band_share": round(F, 4),
            "total": round(lost_band / F, 1) if F > 1e-4 else None}
