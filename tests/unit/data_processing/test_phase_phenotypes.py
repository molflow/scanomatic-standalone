import numpy as np
import pytest

from scanomatic.data_processing.phases.analysis import (
    DEFAULT_THRESHOLDS,
    CurvePhasePhenotypes,
    _locate_segment,
    _phenotype_phases,
    assign_common_phase_phenotypes,
    assign_linear_phase_phenotypes,
    assign_non_linear_phase_phenotypes,
    get_data_needed_for_segmentation,
    segment,
)
from scanomatic.data_processing.phenotyper import Phenotyper
from scanomatic.models.phases_models import SegmentationModel


def build_test_phenotyper() -> Phenotyper:

    np.random.seed(42)
    x_data = np.arange(100) * 1/3.
    y_data = np.array([[[
        # 0: No data
        np.ones(100) * np.nan,
        # 1: Flat data
        np.ones(100) * 2 ** 17,
        # 2: Linear sloped data
        np.power(2, 17 + np.arange(100) * 0.02),
        # 3: Flat to Sloped with kink
        np.hstack((
            np.ones(50) * 2 ** 17,
            np.power(2, np.arange(50) * 0.1 + 17)
        )),
        # 4: Flat noise data
        np.power(2, np.random.normal(17, size=(100,))),
        # 5: Flat to Neg Sloped with kink
        np.hstack((
            np.ones(50) * 2 ** 17,
            np.power(2, 17 - np.arange(50) * 0.1)
        )),
    ]]], ndmin=4)

    phenotyper_object = Phenotyper(y_data, x_data)
    phenotyper_object.state.smooth_growth_data = y_data

    return phenotyper_object


def locate_segment_bounds(filt: np.ndarray) -> tuple[int, int]:
    left, right = _locate_segment(filt)
    assert left is not None
    assert right is not None
    return int(left), int(right)


def build_model(phenotyper_object: Phenotyper, test_curve: int) -> SegmentationModel:

    assert phenotyper_object.smooth_growth_data is not None
    assert phenotyper_object.smooth_growth_data[0][0, 0].size \
        == phenotyper_object.times.size
    assert phenotyper_object.raw_growth_data[0].shape \
        == phenotyper_object.smooth_growth_data[0].shape
    return get_data_needed_for_segmentation(
        phenotyper_object, 0, (0, test_curve), DEFAULT_THRESHOLDS)


@pytest.mark.parametrize(("regression_size", "expected_slopes"), [
    (5, [1., 1., 1., 1., 1.]),
    (3, [0.5, 0.5, 1., 1.]),
])
def test_short_series_preserves_fitted_slopes_and_masks_curvature(
    regression_size: int, expected_slopes: list[float],
) -> None:
    times = np.arange(len(expected_slopes), dtype=float)
    growth = np.exp2(10 + times ** 2 / 4).reshape(1, 1, 1, -1)
    phenotyper = Phenotyper(growth, times, linear_regression_size=regression_size)
    phenotyper.state.smooth_growth_data = growth

    model = build_model(phenotyper, 0)

    assert model.dydt is not None and not np.ma.getmaskarray(model.dydt).any()
    np.testing.assert_allclose(model.dydt, expected_slopes)
    assert model.d2yd2t is not None and model.d2yd2t.shape == times.shape
    assert np.ma.getmaskarray(model.d2yd2t).all()


# @pytest.mark.skip(
#     reason='Fails randomly for the intercept though it should not')
def test_no_growth_only_noise() -> None:

    phenotyper_object = build_test_phenotyper()
    model = build_model(phenotyper_object, 4)

    data = {}
    filt = np.ones_like(model.times, dtype=bool)
    assign_linear_phase_phenotypes(data, model, filt)

    assert np.isfinite(
        data[CurvePhasePhenotypes.LinearModelSlope]), "Invalid slope"
    assert np.isfinite(
        data[CurvePhasePhenotypes.LinearModelIntercept]), "Invalid intercept"
    assert np.allclose(
        data[CurvePhasePhenotypes.LinearModelIntercept], 17, atol=0.5
    ), "Unexpected intercept"
    assert np.allclose(
        data[CurvePhasePhenotypes.LinearModelSlope], 0, atol=0.05
    ), "Unexpected intercept"


def test_no_data() -> None:

    phenotyper_object = build_test_phenotyper()

    model = build_model(phenotyper_object, 0)
    assert model.times is not None
    data = {}
    filt = np.ones_like(model.times, dtype=bool)
    left, right = locate_segment_bounds(filt)
    left_time = model.times[left]
    right_time = model.times[right - 1]

    assign_common_phase_phenotypes(data, model, left, right)
    assign_linear_phase_phenotypes(data, model, filt)
    assign_non_linear_phase_phenotypes(
        data, model, left, right, left_time, right_time)

    for phenotype in CurvePhasePhenotypes:
        assert (
            np.isnan(data[phenotype]) or data[phenotype] is None
        ), "Got phenotype " + phenotype.name + " without data"


def test_locate_segment() -> None:

    filt = np.ones((20,), dtype=bool)
    left, right = locate_segment_bounds(filt)

    assert right - left == filt.sum()

    filt[:4] = False
    filt[-3:] = False

    left, right = locate_segment_bounds(filt)

    assert left == 4
    assert right == 20 - 3
    assert right - left == filt.sum()


def test_assign_common_phase_phenotypes() -> None:

    phenotyper_object = build_test_phenotyper()

    model = build_model(phenotyper_object, 1)
    assert model.times is not None
    data = {}
    filt = np.ones_like(model.times, dtype=bool)
    left, right = locate_segment_bounds(filt)

    assign_common_phase_phenotypes(data, model, left, right)

    assert np.isfinite(data[CurvePhasePhenotypes.Start]), "Invalid start"
    assert np.isfinite(data[CurvePhasePhenotypes.Duration]), "Invalid duration"
    assert np.isfinite(data[CurvePhasePhenotypes.Yield]), "Invalid yield"
    assert np.isfinite(
        data[CurvePhasePhenotypes.PopulationDoublings]
    ), "Invalid population doubling"
    assert data[CurvePhasePhenotypes.Start] == 0
    assert data[CurvePhasePhenotypes.Duration] == model.times[-1]
    assert data[CurvePhasePhenotypes.Yield] == 0
    assert data[CurvePhasePhenotypes.PopulationDoublings] == 0

    model = build_model(phenotyper_object, 2)
    assert model.times is not None
    data = {}
    assign_common_phase_phenotypes(data, model, left, right)

    assert np.isfinite(
        data[CurvePhasePhenotypes.Start]), "Invalid start"
    assert np.isfinite(data[CurvePhasePhenotypes.Duration]), "Invalid duration"
    assert np.isfinite(data[CurvePhasePhenotypes.Yield]), "Invalid yield"
    assert np.isfinite(
        data[CurvePhasePhenotypes.PopulationDoublings]
    ), "Invalid population doubling"
    assert data[CurvePhasePhenotypes.Start] == 0
    assert data[CurvePhasePhenotypes.Duration] == model.times[-1]
    assert data[CurvePhasePhenotypes.Yield] > 0
    assert data[CurvePhasePhenotypes.PopulationDoublings] > 0


def test_assign_linear_phase_phenotypes() -> None:

    phenotyper_object = build_test_phenotyper()

    model = build_model(phenotyper_object, 1)
    data = {}
    filt = np.ones_like(model.times, dtype=bool)
    assign_linear_phase_phenotypes(data, model, filt)

    assert np.isfinite(
        data[CurvePhasePhenotypes.LinearModelSlope]), "Invalid slope"
    assert np.isfinite(
        data[CurvePhasePhenotypes.LinearModelIntercept]), "Invalid intercept"
    assert data[CurvePhasePhenotypes.LinearModelIntercept] != 0
    assert data[CurvePhasePhenotypes.LinearModelSlope] == 0

    model = build_model(phenotyper_object, 2)
    data = {}
    filt = np.ones_like(model.times, dtype=bool)
    assign_linear_phase_phenotypes(data, model, filt)

    assert np.isfinite(
        data[CurvePhasePhenotypes.LinearModelSlope]), "Invalid slope"
    assert np.isfinite(
        data[CurvePhasePhenotypes.LinearModelIntercept]), "Invalid intercept"
    np.testing.assert_allclose(
        data[CurvePhasePhenotypes.LinearModelIntercept], 17)
    assert data[CurvePhasePhenotypes.LinearModelSlope] > 0

    model = build_model(phenotyper_object, 3)
    data = {}
    filt = np.ones_like(model.times, dtype=bool)
    assign_linear_phase_phenotypes(data, model, filt)

    assert np.isfinite(
        data[CurvePhasePhenotypes.LinearModelSlope]), "Invalid slope"
    assert np.isfinite(
        data[CurvePhasePhenotypes.LinearModelIntercept]), "Invalid intercept"
    assert data[CurvePhasePhenotypes.LinearModelIntercept] != 0
    assert data[CurvePhasePhenotypes.LinearModelSlope] > 0


def test_assign_non_linear_phase_phenotypes() -> None:

    phenotyper_object = build_test_phenotyper()

    model = build_model(phenotyper_object, 3)
    assert model.times is not None
    data = {}
    filt = np.ones_like(model.times, dtype=bool)
    left, right = locate_segment_bounds(filt)
    left_time = model.times[left]
    right_time = model.times[right - 1]

    assign_non_linear_phase_phenotypes(
        data, model, left, right, left_time, right_time)

    assert np.isfinite(
        data[CurvePhasePhenotypes.AsymptoteIntersection]
    ), "Invalid intersection phenotype"
    assert np.isfinite(
        data[CurvePhasePhenotypes.AsymptoteAngle]
    ), "Invalid angle"
    np.testing.assert_allclose(
        data[CurvePhasePhenotypes.AsymptoteIntersection], 0.5, atol=0.01)
    assert data[CurvePhasePhenotypes.AsymptoteAngle] > 0

    model = build_model(phenotyper_object, 5)
    assert model.times is not None
    data = {}
    filt = np.ones_like(model.times, dtype=bool)
    left, right = locate_segment_bounds(filt)
    left_time = model.times[left]
    right_time = model.times[right - 1]

    assign_non_linear_phase_phenotypes(
        data, model, left, right, left_time, right_time)

    assert np.isfinite(
        data[CurvePhasePhenotypes.AsymptoteIntersection]
    ), "Invalid intersection phenotype"
    assert np.isfinite(
        data[CurvePhasePhenotypes.AsymptoteAngle]
    ), "Invalid angle"
    np.testing.assert_allclose(
        data[CurvePhasePhenotypes.AsymptoteIntersection], 0.5, atol=0.01)
    assert data[CurvePhasePhenotypes.AsymptoteAngle] < 0


def test_using_filter_for_phase_phenotypes_correctly() -> None:

    phenotyper_object = build_test_phenotyper()

    model = build_model(phenotyper_object, 1)
    assert model.times is not None
    data = {}
    filt = np.ones_like(model.times, dtype=bool)
    left, right = locate_segment_bounds(filt)

    assert right - left == filt.sum(), "Error in segment location"

    assign_common_phase_phenotypes(data, model, left, right)

    assert (
        data[CurvePhasePhenotypes.Start] == model.times[left]
    ), "Error in initial time"
    assert (
        data[CurvePhasePhenotypes.Duration]
        == model.times[right - 1] - model.times[left]
    ), "Error in duration"

    filt[:20] = False

    data = {}
    left, right = locate_segment_bounds(filt)

    assert right - left == filt.sum(), "Error in segment location"

    assign_common_phase_phenotypes(data, model, left, right)

    assert (
        data[CurvePhasePhenotypes.Start]
        == (model.times[left] + model.times[left - 1]) / 2
    ), "Error in initial time"
    assert (
        data[CurvePhasePhenotypes.Duration]
        == model.times[right - 1] - data[CurvePhasePhenotypes.Start]
    ), "Error in duration"

    filt[-10:] = False

    data = {}
    left, right = locate_segment_bounds(filt)

    assert left == 20, "Bad filt start"
    assert right == filt.size - 10, "Bad filt end"
    assert right - left == filt.sum(), "Error in segment location"

    assign_common_phase_phenotypes(data, model, left, right)

    assert (
        data[CurvePhasePhenotypes.Start]
        == (model.times[left] + model.times[left - 1]) / 2
    ), "Error in initial time"
    assert (
        data[CurvePhasePhenotypes.Duration]
        == (model.times[right - 1] + model.times[right]) / 2
        - data[CurvePhasePhenotypes.Start]
    ), "Error in duration"


def test_phases_are_chronological_and_not_overlapping() -> None:

    phenotyper_object = build_test_phenotyper()

    for i in range(phenotyper_object.number_of_curves):

        model = build_model(phenotyper_object, i)
        assert model.times is not None

        for _ in segment(model, DEFAULT_THRESHOLDS):

            pass

        phenotypes = _phenotype_phases(model, 5)

        assert model.phases is not None
        assert (
            len(model.times) == len(model.phases)
        ), f"Inconsistency in number of phase positions for curve {i}"

        starts = np.array([
            phase[CurvePhasePhenotypes.Start]
            for _, phase in phenotypes if phase is not None
        ])

        assert all(
            np.diff(starts) > 0), f"Non chronological phases for curve {i}"

        ends = np.array([
            phase[CurvePhasePhenotypes.Start]
            + phase[CurvePhasePhenotypes.Duration]
            for _, phase in phenotypes if phase is not None
        ])

        assert not any(
            ends[:-1] - starts[1:] > 0), f"Overlapping phases for curve {i}"


def test_segments() -> None:

    phenotyper_object = build_test_phenotyper()

    for i in range(phenotyper_object.number_of_curves):

        model = build_model(phenotyper_object, i)

        for _ in segment(model, DEFAULT_THRESHOLDS):

            pass

        assert model.phases is not None, f"Failed phases on curve {i}"
        assert len(model.phases) > 0, f"Zero length phases on curve {i}"
