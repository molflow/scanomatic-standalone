import math
from collections.abc import Iterator, Mapping, Sequence
from enum import Enum

from flask.json import JSONEncoder


def sanitize_json_numbers(value: object) -> object:
    if value is None:
        return None

    item = getattr(value, "item", None)
    if callable(item):
        # Unwrap numpy scalar types to native Python values.
        try:
            return sanitize_json_numbers(item())
        except Exception:
            pass

    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) else None

    if isinstance(value, Enum):
        return value.name

    to_list = getattr(value, "tolist", None)
    if callable(to_list):
        return sanitize_json_numbers(to_list())

    if isinstance(value, Mapping):
        return {
            sanitize_json_numbers(k): sanitize_json_numbers(v)
            for k, v in value.items()
        }

    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [sanitize_json_numbers(v) for v in value]

    return value


class SafeJSONEncoder(JSONEncoder):
    def encode(self, o: object) -> str:
        return super().encode(sanitize_json_numbers(o))

    def iterencode(self, o: object, _one_shot: bool = False) -> Iterator[str]:
        return super().iterencode(sanitize_json_numbers(o), _one_shot)
