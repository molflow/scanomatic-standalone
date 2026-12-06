from collections.abc import Callable, Iterable
from enum import Enum
from itertools import repeat
from operator import eq, or_
from typing import TypeVar, overload

import numpy as np
import numpy.typing as npt
from pydantic import JsonValue

T = TypeVar("T")


def fold(f: Callable[[T, T], T], iterable: Iterable[T]) -> T | None:
    it = iter(iterable)
    try:
        out = next(it)
    except StopIteration:
        return None
    for val in it:
        out = f(out, val)
    return out


class Filter(Enum):
    """Marks for data positions.

    Attributes:
        Filter.OK: Data is good.
        Filter.NoGrowth: Something was here but didn't grow
        Filter.BadData: Somethingnt was here, grew but technical problems
            caused bad data.
        Filter.Empty: Nothing was ever placed here
        Filter.UndecidedProblem: Data is not good, but reason unknown,
            typically set when phenotype algorithms generate non-finite
            values.
    """
    OK = 0
    NoGrowth = 1
    BadData = 2
    Empty = 3
    UndecidedProblem = 4


class FilterArray:
    def __init__(self, data: np.ndarray, filter: np.ndarray) -> None:
        self.__dict__["__numpy_data"] = data
        self.__dict__["__numpy_filter"] = filter

    @property
    def filter(self) -> np.ndarray:
        return self.__dict__["__numpy_filter"]

    @property
    def mask(self) -> npt.NDArray[np.bool_]:
        return self.__dict__["__numpy_filter"] > 0

    def filter_to_mask(self, *filters: Filter | int) -> npt.NDArray[np.bool_] | None:

        return fold(
            or_,
            map(
                eq,
                repeat(self.__dict__["__numpy_filter"], len(filters)),
                (f.value if hasattr(f, "value") else f for f in filters),
            )
        )

    def masked(self, *filters: Filter | int) -> np.ma.MaskedArray:
        if not filters:
            filters = (
                Filter.NoGrowth,
                Filter.BadData,
                Filter.UndecidedProblem,
                Filter.Empty,
            )
        mask = self.filter_to_mask(*filters)
        assert mask is not None
        return np.ma.MaskedArray(self.__dict__["__numpy_data"], mask=mask)

    def where_mask_layer(self, filter: Filter) -> tuple[npt.NDArray[np.intp], ...]:
        return np.where(self.__dict__["__numpy_filter"] == filter.value)

    def filled(self, fill_value: float = np.nan) -> np.ndarray:
        return np.ma.MaskedArray(
            self.__dict__["__numpy_data"],
            mask=self.mask
        ).filled(fill_value=fill_value)

    def tojson(self, use_filled: bool = False) -> JsonValue:
        if use_filled:
            val = self.filled()
        else:
            val = self.data

        # JSON has no representation for +/-Infinity or NaN.
        # Convert any non-finite float to null before list conversion.
        filt = ~np.isfinite(val)
        val = val.astype(object)
        val[filt] = None
        return val.tolist()

    @property
    def data(self) -> np.ndarray:
        return np.ma.MaskedArray(self.__dict__["__numpy_data"], mask=self.mask).data

    def __getattr__(self, item: str) -> object:
        return getattr(
            np.ma.MaskedArray(self.__dict__["__numpy_data"], mask=self.mask),
            item,
        )

    @overload
    def __getitem__(self, item: tuple[tuple[int, ...], tuple[int, ...]]) -> np.ma.MaskedArray: ...

    @overload
    def __getitem__(
        self, item: int | slice | np.ndarray | tuple[int | slice, ...] | None
    ) -> np.ma.MaskedArray | np.generic: ...

    def __getitem__(
        self,
        item: int
        | slice
        | np.ndarray
        | tuple[int | slice, ...]
        | tuple[tuple[int, ...], tuple[int, ...]]
        | None,
    ) -> np.ma.MaskedArray | np.generic:
        return np.ma.MaskedArray(
            self.__dict__["__numpy_data"],
            mask=self.mask,
        )[item]

    def __str__(self) -> str:
        data = self.__dict__['__numpy_data']
        filter = self.__dict__['__numpy_filter']
        return f"<FilterArray data={data} ({data.dtype}) filter={filter} ({data.dtype})>"  # noqa: E501

    def equals(self, o: object) -> bool:
        if isinstance(o, FilterArray):
            return (
                (
                    self.__dict__['__numpy_data']
                    == o.__dict__['__numpy_data']
                ).all()
                and (
                    self.__dict__['__numpy_filter']
                    == o.__dict__['__numpy_filter']
                ).all()
            )
        return (
            np.ma.MaskedArray(self.__dict__["__numpy_data"], mask=self.mask)
            == o
        ).all()
