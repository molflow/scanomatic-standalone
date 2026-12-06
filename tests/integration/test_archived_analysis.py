from pathlib import Path

import numpy as np

from scanomatic.data_processing.growth_phenotypes import Phenotypes
from scanomatic.data_processing.phases.segmentation import CurvePhases
from scanomatic.data_processing.phenotyper import Phenotyper
from scanomatic.io.image_data import ImageData
from tests.integration.archived_growth import load_growth_series


def test_sparse_archive_frames_match_the_saved_growth_curves() -> None:
    directory = Path(__file__).parent / "fixtures/samsung/analysis-2016"
    times, plates = ImageData.read_image_data_and_time(str(directory))

    assert times is not None and plates is not None
    np.testing.assert_array_equal(times, [1.0095928611111111, 71.4507603888889])
    assert plates.shape == (4, 32, 48, 2)
    # First and last points from four colonies in the independently saved curves_raw.npy.
    np.testing.assert_array_equal(
        plates[[0, 1, 2, 3], [0, 5, 31, 12], [0, 12, 47, 23], :],
        [
            [31632.002162958863, 9344134.60133138],
            [14193.82759771269, 1000178.174557218],
            [34265.64635347307, 6739667.138952666],
            [11596.560072915221, 12518.905117319959],
        ],
    )


def test_five_archived_scans_produce_growth_yields_and_aligned_phases() -> None:
    series = load_growth_series()
    hours = np.array([frame.seconds for frame in series.frames[:5]]) / 3600
    curves = np.array([well.archived_raw[:5] for well in series.wells])
    phenotyper = Phenotyper(curves[None, None, :, :], hours)

    list(phenotyper.iterate_extraction())

    smooth = phenotyper.smooth_growth_data
    assert smooth is not None
    yield_plate = phenotyper.get_phenotype(Phenotypes.ExperimentGrowthYield, filtered=False)[0]
    assert yield_plate is not None
    yields = np.asarray(yield_plate, dtype=float)
    assert (yields > 0).all()
    expected_yields = smooth[0, ..., -3:].mean(axis=-1) - smooth[0, ..., :3].mean(axis=-1)
    np.testing.assert_allclose(yields, expected_yields)

    for column in range(len(curves)):
        phases = phenotyper.get_curve_phases(0, 0, column)
        assert phases is not None
        assert phases.shape == hours.shape == (5,)
        assert phases.count() == 5
        # These rising curves have only one fitted slope and no identifiable phase.
        assert (phases == CurvePhases.Undetermined.value).all()
