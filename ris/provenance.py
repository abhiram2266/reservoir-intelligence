"""Every number shown to users carries a label saying what kind of number it is.

OBSERVED   - measured by an instrument (gauge, SWOT, altimeter, rain satellite product)
SATELLITE  - derived from satellite imagery by our processing (e.g. water area from NDWI)
MODELLED   - calculated by a model from other data (e.g. RUSLE erosion, storage curves)
PROJECTED  - a forecast of the future
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from .config import METHOD_VERSION


class Kind(str, Enum):
    OBSERVED = "Observed"
    SATELLITE = "Satellite"
    MODELLED = "Modelled"
    PROJECTED = "Projected"


BADGE_COLOURS = {
    Kind.OBSERVED: "#53c556",
    Kind.SATELLITE: "#5aa7f2",
    Kind.MODELLED: "#f0a04b",
    Kind.PROJECTED: "#b99cf2",
}


@dataclass
class Provenance:
    kind: Kind
    source: str
    method: str
    date: str | None = None          # observation date or date range the value refers to
    method_version: str = METHOD_VERSION
    computed_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["kind"] = self.kind.value
        return d


def labelled(value: Any, prov: Provenance, unit: str = "", uncertainty: Any = None) -> dict[str, Any]:
    """Wrap a value with its unit, uncertainty and provenance for storage/display."""
    return {"value": value, "unit": unit, "uncertainty": uncertainty, "provenance": prov.to_dict()}
