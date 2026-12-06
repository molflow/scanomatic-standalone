import math
import os
from collections.abc import Iterable, Sized
from enum import Enum
from numbers import Real
from typing import Literal, Optional, Protocol, Type, TypeGuard, TypeVar

from scanomatic.generics.abstract_model_factory import AbstractModelFactory
from scanomatic.generics.model import Model


def is_file(path: Optional[str]) -> bool:
    return isinstance(path, str) and os.path.isfile(path)


def is_pinning_format(pinning_format: object) -> bool:
    if not isinstance(pinning_format, Iterable) or not isinstance(pinning_format, Sized):
        return False
    try:
        return all(
            isinstance(val, int)
            and val > 0
            for val in pinning_format
        ) and len(pinning_format) == 2
    except Exception:
        pass

    return False


def is_pinning_formats(pinning_formats: object) -> bool:
    if not isinstance(pinning_formats, Iterable):
        return False
    try:
        return all(
            pinning_format is None
            or pinning_format is False
            or is_pinning_format(pinning_format)
            for pinning_format in pinning_formats
        )
    except Exception:
        pass
    return False


def is_safe_path(path: object) -> bool:
    return (
        path is None
        or isinstance(path, str) and os.sep not in path
    )


def is_tuple_or_list(obj: object) -> TypeGuard[tuple[object, ...] | list[object]]:
    return isinstance(obj, tuple) or isinstance(obj, list)


def is_coordinates(obj: object) -> bool:
    return (
        is_tuple_or_list(obj)
        and all(isinstance(value, int) for value in obj)
        and len(obj) == 3
    )


def is_real_number(obj: object) -> bool:
    return isinstance(obj, Real) and math.isfinite(obj)


def is_numeric_positive_or_neg_one(obj: object) -> bool:
    if isinstance(obj, int) or isinstance(obj, float):
        return obj == -1 or obj > 0
    return False


def is_int_positive_or_neg_one(obj: object, allow_zero: bool = False) -> bool:
    if isinstance(obj, int):
        return obj == -1 or obj > 0 or obj == 0 and allow_zero
    return False


def in_bounds(model: Model, lower_bounds: Model, upper_bounds: Model, attr: str) -> bool:
    val = getattr(model, attr)
    min_val = getattr(lower_bounds, attr)
    max_val = getattr(upper_bounds, attr)

    if min_val is not None and val < min_val:
        return False
    elif max_val is not None and val > max_val:
        return False
    else:
        return True


Field = TypeVar("Field", bound=Enum)


class BoundModelGetter(Protocol):
    def __call__(self, model: Model, /, *, factory: type[AbstractModelFactory]) -> Model: ...


def correct_type_and_in_bounds(
    model: Model,
    attr: Field,
    dtype: type,
    min_model_caller: BoundModelGetter,
    max_model_caller: BoundModelGetter,
    factory: Type[AbstractModelFactory],
) -> Literal[True] | Field:
    if not isinstance(getattr(model, attr.name), dtype):
        return attr
    elif not in_bounds(
        model,
        min_model_caller(model, factory=factory),
        max_model_caller(model, factory=factory),
        attr.name,
    ):
        return attr
    else:
        return True
