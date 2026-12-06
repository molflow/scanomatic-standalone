import itertools
from pathlib import Path

import numpy as np
import pytest

from scanomatic.data_processing import phenotyper
from scanomatic.data_processing.growth_phenotypes import Phenotypes
from scanomatic.data_processing.phases.features import CurvePhaseMetaPhenotypes
from scanomatic.data_processing.phenotyper import Phenotyper


@pytest.fixture(scope='function')
def empty_phenotyper() -> Phenotyper:
    return phenotyper.Phenotyper(np.array(
        [[[
            [100, 2000, 3000], [50, 70, 80]], [
            [1000, 2000, 3000], [80, 2000, 4000]]]]),
        np.array([0, 20, 40]))


class TestSettingData:

    def test_set_unknown_data(self, empty_phenotyper: Phenotyper) -> None:

        assert not empty_phenotyper.set('unknown', np.array([1]))

    @pytest.mark.parametrize("key,data", itertools.product((
        'phenotypes', 'normalized_phenotypes', 'vector_phenotypes',
        'vector_meta_phenotypes', 'smooth_growth_data'
    ), (
        None,
        np.array(None),
        np.array([]),
        np.array([None, None]),
        np.array([None, np.array([None])], dtype=object),
        np.array([[None, None], [None, None]]),
        np.array([{0: np.array([[None]])}]),
        np.zeros((10, 10), dtype=int),
    )))
    def test_rejects_empty_data(
        self, empty_phenotyper: Phenotyper, key: str, data: None | np.ndarray
    ) -> None:
        assert not empty_phenotyper.set(key, data)

    def test_rejects_invalid_meta_data(self, empty_phenotyper: Phenotyper) -> None:
        my_meta = "I'm so meta"
        assert not empty_phenotyper.set('meta_data', my_meta)
        assert empty_phenotyper.meta_data != my_meta

    @pytest.mark.parametrize('data', (
        np.array([]),
    ))
    def test_rejects_invalid_phenotype_filter(
        self, empty_phenotyper: Phenotyper, data: np.ndarray
    ) -> None:
        assert not empty_phenotyper.set('phenotype_filter', data)

    @pytest.mark.parametrize('data', (
        None,
        [],
        (None, 5),
    ))
    def test_rejects_invalid_phenotype_filter_undo(
        self, empty_phenotyper: Phenotyper, data: None | list[object] | tuple[None | int, ...]
    ) -> None:
        assert not empty_phenotyper.set('pheontype_filter_undo', data)

    def test_accepts_any_reference_offset(self, empty_phenotyper: Phenotyper) -> None:
        assert empty_phenotyper.set('reference_offsets', 42)

    @pytest.mark.parametrize('phenotype,data_name', (
        (phenotyper.Phenotypes.GenerationTime, 'phenotypes'),
        (
            phenotyper.CurvePhaseMetaPhenotypes.Modalities,
            'vector_meta_phenotypes',
        ),
    ))
    def test_accepts_phenotypes(
        self,
        empty_phenotyper: Phenotyper,
        phenotype: Phenotypes | CurvePhaseMetaPhenotypes,
        data_name: str,
    ) -> None:
        values = np.array([[1, 1], [2, 1]])
        data = np.array([{phenotype: values}])
        assert empty_phenotyper.set(data_name, data)
        assert phenotype in empty_phenotyper
        plate, = empty_phenotyper.get_phenotype(phenotype, False)
        assert isinstance(plate, np.ndarray)
        np.testing.assert_array_equal(plate, values)

    def test_accepts_vector_phenotypes(self, empty_phenotyper: Phenotyper) -> None:
        phenotype = phenotyper.VectorPhenotypes.PhasesPhenotypes
        values = np.array([[1, 1], [2, 1]])
        data = np.array([{phenotype: values}])
        assert empty_phenotyper.set('vector_phenotypes', data)
        assert empty_phenotyper.get_curve_phase_data(0, 1, 0) == 2


class TestMarkingCurve:

    @pytest.fixture(scope='function')
    def phenotyper_with_phenotype(self, empty_phenotyper: Phenotyper) -> Phenotyper:
        values = np.array([[1, 3], [2, 4]])
        phenotype = phenotyper.Phenotypes.GenerationTime
        data = np.array([{phenotype: values}])
        assert empty_phenotyper.set('phenotypes', data)
        return empty_phenotyper

    def test_add_position_mark_default(self, phenotyper_with_phenotype: Phenotyper) -> None:
        phenotyper_with_phenotype.add_position_mark(0, (1, 1))
        phenotype = phenotyper.Phenotypes.GenerationTime
        assert phenotype in phenotyper_with_phenotype
        data = phenotyper_with_phenotype.get_phenotype(phenotype)[0]
        assert isinstance(data, phenotyper.FilterArray)
        assert data[0, 0] == 1
        assert data.filter[0, 0] == 0
        assert data[0, 1] == 3
        assert data.filter[0, 1] == 0
        assert data[1, 0] == 2
        assert data.filter[1, 0] == 0
        assert np.ma.is_masked(data[1, 1])
        assert data.filter[1, 1] == phenotyper.Filter.BadData.value


def test_saved_state_roundtrip_with_optional_phenotypes(
    empty_phenotyper: Phenotyper, tmp_path: Path
) -> None:
    phenotype = phenotyper.Phenotypes.GenerationTime
    values = np.array([[1., 3.], [2., 4.]])
    assert empty_phenotyper.set('phenotypes', np.array([{phenotype: values}]))
    assert empty_phenotyper.add_position_mark(0, (1, 0), phenotype)
    empty_phenotyper.save_state(str(tmp_path), ask_if_overwrite=False)

    restored = phenotyper.Phenotyper.LoadFromState(str(tmp_path))
    result = restored.get_phenotype(phenotype)[0]
    assert isinstance(result, phenotyper.FilterArray)
    np.testing.assert_array_equal(result.data, values)
    assert result.filter[1, 0] == phenotyper.Filter.BadData.value
    assert restored.state.vector_meta_phenotypes is None
    assert restored.state.normalized_phenotypes is None


def test_strain_selection_in_place_addition_retains_selected_coordinates() -> None:
    state = phenotyper.PhenotyperState(None, np.arange(12).reshape(1, 2, 2, 3))
    settings = phenotyper.PhenotyperSettings(1, 2, 3)
    selected = phenotyper.StrainSelector(state, settings, (((0,), (1,)),))
    other = phenotyper.StrainSelector(state, settings, (((1,), (0,)),))
    original = selected
    selected += other
    assert selected is original
    np.testing.assert_array_equal(selected.raw_growth_data[0], [[3, 4, 5], [6, 7, 8]])


def test_find_in_metadata_keeps_empty_plate_selections_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = np.arange(36).reshape(3, 2, 2, 3)
    project = phenotyper.Phenotyper(raw, [0, 1, 2])
    metadata = phenotyper.MetaData2(((2, 2),) * 3)
    monkeypatch.setattr(
        type(metadata), '__call__',
        lambda self, plate, row, col: ('match',) if plate != 1 and (row, col) == (1, 0) else ('other',),
    )
    project.set('meta_data', metadata)

    # Plate 1 has no match. Plate 2 has a match but is excluded by the query.
    selection = project.find_in_meta_data('match', plates=[0, 1])
    first, unmatched, excluded = selection.raw_growth_data
    np.testing.assert_array_equal(first, raw[0, [1], [0]])
    assert unmatched is not None and excluded is not None
    assert unmatched.shape == excluded.shape == (0, 3)
    assert selection.meta_data == [(('match',),), (), ()]


def test_polynomial_fit_windows_include_empty_and_exact_fits(empty_phenotyper: Phenotyper) -> None:
    times = np.arange(4, dtype=float)
    values = np.array([0., 1., 3., np.nan])
    windows = np.array([
        [False, False, False, True],
        [True, True, False, False],
        [True, True, True, False],
    ])
    missing, exact, fitted = empty_phenotyper._poly_estimate_raw_growth_curve(
        times, values, 1, windows,
    )
    assert missing == (None, None, None)
    curve, residual, variance = exact
    assert curve is not None
    np.testing.assert_allclose(curve([0, 1]), [0, 1], atol=1e-12)
    assert (residual, variance) == (0, 1)
    assert fitted[1] == pytest.approx(1 / 18)
    assert fitted[2] == pytest.approx(np.var(values[:3]))


def test_legacy_reference_offset_is_validated_when_used(empty_phenotyper: Phenotyper) -> None:
    assert empty_phenotyper.set('reference_offsets', 42)
    assert empty_phenotyper.state.reference_surface_positions == 42
    with pytest.raises(ValueError, match="one control mask per plate"):
        empty_phenotyper.get_control_surface_offset(0)


def test_smoothing_windows_exclude_missing_polynomial_fits(empty_phenotyper: Phenotyper) -> None:
    result = tuple(empty_phenotyper._multi_poly_smooth(
        np.array([0., 1.]), (None, np.poly1d([1.])),
        np.array([np.nan, 0.]), np.array([np.nan, 1.]),
        np.array([[True, False], [True, True]]), gauss_sigma=1.,
    ))
    np.testing.assert_allclose(result, [np.nan, 2.])


def test_legacy_phenotype_conversion_preserves_missing_and_current_plates(
    empty_phenotyper: Phenotyper,
) -> None:
    mapped = {Phenotypes.GrowthLag: np.array([[2., 1.]])}
    old = np.array([[[1.], [3.]]])
    saved = np.empty(3, dtype=object)
    saved[:] = [None, mapped, old]
    converted = empty_phenotyper._convert_phenotype_to_current(saved)
    assert converted is not None
    assert converted[0] is None
    assert converted[1] is mapped
    np.testing.assert_array_equal(converted[2][Phenotypes.GenerationTime], old[:, :, 0])


def test_curve_qc_filter_combines_per_phenotype_marks(empty_phenotyper: Phenotyper) -> None:
    filters = {
        Phenotypes.GenerationTime: np.array([[0, 0], [1, 0]]),
        Phenotypes.GrowthLag: np.array([[0, 2], [0, 0]]),
    }
    empty_phenotyper.state.phenotype_filter = np.array([filters], dtype=object)
    np.testing.assert_array_equal(empty_phenotyper.get_curve_qc_filter(0), [[False, True], [True, False]])
    filters.clear()
    assert empty_phenotyper.get_curve_qc_filter(0) is None


def test_undo_history_preserves_per_position_marks(empty_phenotyper: Phenotyper) -> None:
    from collections import deque

    values = np.ones((2, 2))
    empty_phenotyper.set("phenotypes", np.array([{Phenotypes.GenerationTime: values}]))
    positions = ((np.int64(0), np.int64(1)), (1, 0))
    previous_marks = np.array([phenotyper.Filter.BadData.value, phenotyper.Filter.Empty.value])
    history = (deque([(positions, Phenotypes.GenerationTime, previous_marks)]),)
    assert empty_phenotyper.set("phenotype_filter_undo", history)
    assert empty_phenotyper.undo(0)
    mask = empty_phenotyper.state.require_plate_filter(0)[Phenotypes.GenerationTime]
    np.testing.assert_array_equal(mask[positions], previous_marks)
