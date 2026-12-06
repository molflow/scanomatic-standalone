from typing import Sequence

import pytest

from scanomatic.models.factories.fixture_factories import (
    FixtureFactory,
    GrayScaleAreaModelFactory,
)
from scanomatic.ui_server.general import usable_plates


@pytest.mark.parametrize("settings,values", (
    ({'values': [1, 2, 3]}, [1, 2, 3]),
    ({'section_values': [1, 2, 3]}, [1, 2, 3]),
))
def test_create_grayscale_area_model_handles_values_field_change(
    settings: dict[str, Sequence[float]],
    values: Sequence[float],
) -> None:
    assert GrayScaleAreaModelFactory.create(
        **settings,
    ).section_values == values


def test_legacy_named_plate_area_uses_the_embedded_plate_number() -> None:
    model = FixtureFactory.create(plate_1_area=((1, 2), (3, 4)))
    plate, = model.plates
    assert (plate.index, plate.x1, plate.y1, plate.x2, plate.y2) == (1, 1, 2, 3, 4)
    assert usable_plates(model.plates)
