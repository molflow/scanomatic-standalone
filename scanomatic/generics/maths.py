from typing import Optional, Union

import numpy as np
from numpy.typing import DTypeLike
from scipy.stats.mstats import mquantiles


def iqr_mean(
    data: np.ndarray,
    axis: int | tuple[int, ...] | None = None,
    dtype: DTypeLike | None = None,
    out: np.ndarray | None = None,
    keepdims: bool = False,
) -> Optional[np.ndarray]:
    quantiles = mquantiles(data, prob=(0.25, 0.75))
    if quantiles.any():
        val = np.ma.masked_outside(data, *quantiles).mean(axis, dtype, out, keepdims)
        if isinstance(val, np.ma.MaskedArray):
            return np.ma.filled(val, np.nan)
        return val
    return None


def mid50_mean(data: np.ndarray) -> float:
    data = get_finite_data(data)
    center_points = int(np.floor(data.size * 0.5))
    flank = int(np.floor((data.size - center_points) / 2))
    data.sort()
    return data[flank:-flank].mean()


def quantiles_stable(data: np.ndarray) -> tuple[float, float]:
    data = get_finite_data(data)
    threshold = int(np.floor(data.size * 0.25))
    data.sort()
    return data[threshold], data[-threshold]


def get_finite_data(
    data: Union[np.ndarray, np.ma.MaskedArray]
) -> np.ndarray:
    masked_data = (
        np.ma.masked_invalid(data) if not isinstance(data, np.ma.MaskedArray)
        else data
    )
    return masked_data[~masked_data.mask]
