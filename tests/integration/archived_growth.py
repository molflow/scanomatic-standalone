from pathlib import Path

from pydantic import BaseModel, FiniteFloat

GROWTH_SERIES = Path(__file__).parent / "fixtures/samsung/growth-series"


class ArchivedFrame(BaseModel):
    index: int
    seconds: int
    file: str


class ArchivedWell(BaseModel):
    row: int
    column: int
    raw: list[FiniteFloat]
    archived_raw: list[FiniteFloat]
    growth_yield: FiniteFloat


class GrowthSeries(BaseModel):
    frames: list[ArchivedFrame]
    wells: list[ArchivedWell]
    relative_tolerance: float


def load_growth_series() -> GrowthSeries:
    return GrowthSeries.model_validate_json((GROWTH_SERIES / "reference.json").read_bytes())
