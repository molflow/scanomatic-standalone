import hashlib
from configparser import ConfigParser
from pathlib import Path

import numpy as np
import pytest
from pydantic import TypeAdapter

from scanomatic.image_analysis import grayscale
from scanomatic.image_analysis.exceptions import GrayscaleError
from scanomatic.image_analysis.grayscale_detection import detect_grayscale, is_valid_grayscale
from scanomatic.image_analysis.image_basics import load_image_to_numpy


IMAGES = Path(__file__).parent / "fixtures" / "samsung" / "images"


@pytest.fixture
def silverfast(pytestconfig: pytest.Config, monkeypatch: pytest.MonkeyPatch) -> grayscale.Grayscale:
    config = ConfigParser()
    config.read(pytestconfig.rootpath / "data" / "config" / "grayscales.cfg")
    monkeypatch.setattr(grayscale, "_GRAYSCALE_CONFIGS", config)
    return grayscale.get_grayscale("SilverFast")


def test_archived_grayscale_matches_all_recorded_sections(silverfast: grayscale.Grayscale) -> None:
    strip = load_image_to_numpy(str(IMAGES / "silverfast-2017.tiff"), dtype=np.uint8)
    assert strip.shape == (690, 110)
    assert hashlib.sha256(strip.tobytes()).hexdigest() == (
        "771992bd1952b73bca927ba90dfbf63793de913b385aafee8cc79c5ec1312ac8"
    )

    measured = detect_grayscale(strip, silverfast)
    expected = TypeAdapter(list[float]).validate_json((IMAGES / "silverfast-2017-values.json").read_bytes())
    assert len(measured) == len(expected) == silverfast.sections
    np.testing.assert_allclose(measured, expected, rtol=0, atol=0.02)
    assert is_valid_grayscale(silverfast.targets, measured)


def test_archived_strip_with_no_recorded_signal_is_rejected(silverfast: grayscale.Grayscale) -> None:
    strip = load_image_to_numpy(str(IMAGES / "silverfast-2016-no-signal.tiff"), dtype=np.uint8)
    assert strip.shape == (760, 120)
    assert hashlib.sha256(strip.tobytes()).hexdigest() == (
        "9787723974f8636d476088a423ba6bae8974cf7111ddb30b4e455ad7159ca984"
    )
    with pytest.raises(GrayscaleError):
        detect_grayscale(strip, silverfast)
