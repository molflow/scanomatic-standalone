import os
import configparser
from ast import literal_eval
from dataclasses import dataclass

from pydantic import ConfigDict, TypeAdapter

import scanomatic
import scanomatic.io.paths as paths
from scanomatic.io.logger import get_logger

_GRAYSCALE_PATH = paths.Paths().analysis_grayscales
_GRAYSCALE_FALLBACK_PATH = os.path.join(
    os.path.dirname(scanomatic.get_location()),
    "data",
    "config",
    "grayscales.cfg",
)
_GRAYSCALE_CONFIGS = configparser.ConfigParser()
_logger = get_logger("Grayscale settings")


@dataclass
class Grayscale:
    __pydantic_config__ = ConfigDict(extra="forbid")

    default: bool
    width: float
    length: float
    lower_than_half_width: float
    higher_than_half_width: float
    min_width: float
    sections: int
    targets: list[float]


_GRAYSCALE_ADAPTER = TypeAdapter(Grayscale)


def get_grayscale_names() -> list[str]:
    if _GRAYSCALE_CONFIGS.sections() == []:
        loaded = False
        for candidate in (_GRAYSCALE_PATH, _GRAYSCALE_FALLBACK_PATH):
            if not os.path.isfile(candidate):
                continue
            loaded = bool(_GRAYSCALE_CONFIGS.read(candidate))
            if loaded:
                if candidate != _GRAYSCALE_PATH:
                    _logger.warning(
                        "Using bundled grayscale settings fallback at: "
                        + candidate,
                    )
                break

        if not loaded:
            _logger.critical(
                "Settings for grayscales not found at: "
                + _GRAYSCALE_PATH
                + " or "
                + _GRAYSCALE_FALLBACK_PATH,
            )
    return _GRAYSCALE_CONFIGS.sections()


def get_grayscale(grayscale_name: str) -> Grayscale:
    if grayscale_name in get_grayscale_names():
        values = dict(_GRAYSCALE_CONFIGS.items(grayscale_name))
        return _GRAYSCALE_ADAPTER.validate_python({
            **values, "targets": literal_eval(values["targets"]),
        })
    else:
        raise Exception("{0} not among known grayscales {1}".format(
            grayscale_name,
            get_grayscale_names(),
        ))
