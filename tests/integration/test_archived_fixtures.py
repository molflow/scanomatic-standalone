import ast
import csv
from configparser import ConfigParser
from pathlib import Path

from scanomatic.io.fixtures import FixtureSettings
from scanomatic.models.factories.fixture_factories import FixtureFactory
from scanomatic.models.fixture_models import FixtureModel

FIXTURES = Path(__file__).parent / "fixtures" / "samsung" / "fixtures"


def _plate_bounds(model: FixtureModel) -> list[tuple[int, int, int, int, int]]:
    return [
        (plate.index, plate.x1, plate.y1, plate.x2, plate.y2)
        for plate in model.plates
    ]


def test_v0998_plate_area_keys_preserve_zero_based_indices() -> None:
    with (FIXTURES / "v0.998-plate-areas.tsv").open(newline="") as stream:
        fields = dict(csv.reader(stream, delimiter="\t"))
    assert fields.pop("version") == "0.998"
    model = FixtureFactory.create(**{
        key: ast.literal_eval(value) for key, value in fields.items()
    })
    assert _plate_bounds(model) == [
        (0, 2813, 3046, 4768, 5963),
        (1, 537, 3066, 2585, 5973),
        (2, 2823, 4, 4799, 2994),
        (3, 547, 25, 2606, 2994),
    ]


def test_ini_plate_sections_preserve_one_based_indices() -> None:
    config = ConfigParser(interpolation=None)
    with (FIXTURES / "four-plate-sections.ini").open() as stream:
        config.read_file(stream)
    model = FixtureFactory.create(plates=[dict(config[section]) for section in config.sections()])
    assert _plate_bounds(model) == [
        (1, 2840, 20, 4750, 2850),
        (2, 560, 0, 2540, 2860),
        (3, 2850, 3090, 4760, 5960),
        (4, 510, 3120, 2540, 5980),
    ]


def test_converted_kodak_fixture_loads_marker_geometry_and_calibration() -> None:
    fixture = FixtureSettings("two-plate-kodak", dir_path=str(FIXTURES))
    assert tuple(fixture.model.shape) == (6000, 4800)
    assert fixture.get_marker_positions() == [
        (222.050421554, 307.46414076),
        (309.958368661, 5530.62417064),
        (2718.0200202, 2999.94792956),
    ]
    assert _plate_bounds(fixture.model) == [
        (1, 2910, 30, 4770, 2820),
        (2, 2890, 3120, 4770, 5980),
    ]
    grayscale = fixture.model.grayscale
    assert grayscale.name == "Kodak"
    assert (grayscale.x1, grayscale.y1, grayscale.x2, grayscale.y2) == (230, 2500, 420, 3330)
    assert len(grayscale.section_values) == 23
    assert grayscale.section_values[0] == 17.0551181102
    assert grayscale.section_values[11] == 80.5724637681
    assert grayscale.section_values[-1] == 226.362204724
