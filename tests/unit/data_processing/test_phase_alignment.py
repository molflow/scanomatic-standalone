import numpy as np

from scanomatic.data_processing.phases.analysis import CurvePhasePhenotypes as Measure
from scanomatic.data_processing.phases.features import (
    VectorPhenotypes,
    _py_get_major_impulse_for_plate,
    get_phase_assignment_frequencies,
    get_phase_phenotypes_aligned,
)
from scanomatic.data_processing.phases.segmentation import CurvePhases
from scanomatic.data_processing.phenotyper import Phenotyper


def test_major_impulse_uses_the_yield_at_each_original_phase_index() -> None:
    assert _py_get_major_impulse_for_plate([
        (CurvePhases.Impulse, {Measure.PopulationDoublings: 5.0}),
    ]) == 0
    assert _py_get_major_impulse_for_plate([
        (CurvePhases.Impulse, {Measure.PopulationDoublings: 1.0}),
        (CurvePhases.Flat, {Measure.PopulationDoublings: 0.0}),
        (CurvePhases.Impulse, {Measure.PopulationDoublings: 4.0}),
        (CurvePhases.Impulse, {Measure.PopulationDoublings: 2.0}),
    ]) == 2


def test_alignment_preserves_coordinates_and_matches_each_measure_to_its_label() -> None:
    phenotyper = Phenotyper(np.ones((1, 1, 3, 10)), np.arange(10))
    plate = np.empty((1, 3), dtype=object)
    plate[0, 0] = [
        (CurvePhases.Flat, {Measure.Start: 0., Measure.Duration: 2.}),
        (CurvePhases.Impulse, {Measure.Start: 2., Measure.Duration: 4., Measure.PopulationDoublings: 3.}),
    ]
    plate[0, 1] = None
    plate[0, 2] = [
        (CurvePhases.Impulse, {Measure.Start: 3., Measure.Duration: 4., Measure.PopulationDoublings: 2.}),
        (CurvePhases.Flat, {Measure.Start: 7., Measure.Duration: 2.}),
    ]
    phenotyper.state.vector_phenotypes = np.array([{VectorPhenotypes.PhasesPhenotypes: plate}])

    aligned, labels = get_phase_phenotypes_aligned(phenotyper, 0)
    assert [kind for kind, _ in labels] == [CurvePhases.Flat, CurvePhases.Impulse, CurvePhases.Flat]
    assert aligned.shape == (1, 3, sum(len(keys) for _, keys in labels))
    assert np.isnan(aligned[0, 1]).all()
    impulse_yield = len(labels[0][1]) + labels[1][1].index(Measure.PopulationDoublings)
    np.testing.assert_array_equal(aligned[0, [0, 2], impulse_yield], [3., 2.])
    assert np.isnan(aligned[0, 0, -len(labels[-1][1]):]).all()
    assert np.isnan(aligned[0, 2, :len(labels[0][1])]).all()

    plate.fill(None)
    aligned, labels = get_phase_phenotypes_aligned(phenotyper, 0)
    assert aligned.shape == (1, 3, 0)
    assert labels == ()


def test_phase_frequencies_exclude_masked_observations() -> None:
    project = Phenotyper(np.ones((1, 1, 2, 3)), np.arange(3))
    plate = np.empty((1, 2), dtype=object)
    plate[0, 0] = np.ma.array([1, 4, 1], mask=[False, True, False])
    plate[0, 1] = np.ma.array([4, 1, 4])
    project.state.vector_phenotypes = np.array([{VectorPhenotypes.PhasesClassifications: plate}])

    counts = get_phase_assignment_frequencies(project, 0)
    np.testing.assert_array_equal(counts[:, CurvePhases.Flat.value], [1, 1, 1])
    np.testing.assert_array_equal(counts[:, CurvePhases.Impulse.value], [1, 0, 1])
