from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Optional

import numpy as np

from scanomatic.data_processing import growth_phenotypes
from scanomatic.data_processing.phases.analysis import (
    CurvePhasePhenotypes,
    get_phenotypes_tuple,
)
from scanomatic.data_processing.phases.segmentation import (
    CurvePhases,
    is_detected_non_linear,
)
from scanomatic.io.logger import get_logger

if TYPE_CHECKING:
    from scanomatic.data_processing.phenotyper import Phenotyper


PhaseMeasures = dict[CurvePhasePhenotypes, float]
PhaseVector = Sequence[tuple[CurvePhases, PhaseMeasures | None]]
PhaseLabels = tuple[tuple[CurvePhases, list[CurvePhasePhenotypes]], ...]


_logger = get_logger("Curve Phase Meta Phenotyping")


class CurvePhaseMetaPhenotypes(Enum):
    """Phenotypes of an entire growth-log2_curve based on the phase
    segmentation.

    Attributes:
        CurvePhaseMetaPhenotypes.MajorImpulseYieldContribution:
            The fraction of the total yield (in population doublings) that the
            `CurvePhases.Impulse` that contribute most to the total yield is
            responsible for (`CurvePhasePhenotypes.PopulationDoublings`).

        CurvePhaseMetaPhenotypes.FirstMinorImpulseYieldContribution:
            As with `CurvePhaseMetaPhenotypes.MajorImpulseYieldContribution`
            but for the second most important `CurvePhases.Impulse`

        CurvePhaseMetaPhenotypes.MajorImpulseAveragePopulationDoublingTime:
            The `CurvePhases.Impulse` that contribute most to the
            total yield, its average population doubling time
            (`CurvePhasePhenotypes.PopulationDoublingTime`).

        CurvePhaseMetaPhenotypes.FirstMinorImpulseAveragePopulationDoublingTime:
            The average population doubling time of
            the second most contributing `CurvePhases.Impulse`

        CurvePhaseMetaPhenotypes.MajorImpulseFlankAsymmetry:
            The `CurvePhasePhenotypes.AsymptoteAngle` ratio of the right
            to left flanking non-linear phase.

        CurvePhaseMetaPhenotypes.InitialAccelerationAsymptoteAngle:
            The `CurvePhasePhenotypes.AsymptoteAngle` of the first
            `CurvePhases.Acceleration`
        CurvePhaseMetaPhenotypes.FinalRetardationAsymptoteAngle:
            The `CurvePhasePhenotypes.AsymptoteAngle` of the last
            `CurvePhases.Retardation`
        CurvePhaseMetaPhenotypes.InitialAccelerationAsymptoteIntersect:
            The `CurvePhasePhenotypes.AsymptoteIntersection` of the first
            `CurvePhases.Acceleration`
        CurvePhaseMetaPhenotypes.FinalRetardationAsymptoteIntersect:
            The `CurvePhasePhenotypes.AsymptoteIntersection` of the last
            `CurvePhases.Retardation`

        CurvePhaseMetaPhenotypes.InitialLag:
            The intercept time of the linear model of the first
            `CurvePhases.Flat` and the first `CurvePhases.Impulse`. Note that
            this does not have to be the major impulse in the above
            measurements.
        CurvePhaseMetaPhenotypes.Modalities:
            The number of `CurvePhases.Impulse`
        CurvePhaseMetaPhenotypes.Collapses:
            The number of `CurvePhases.Collapse`

    See Also:
        filter_plate: Get one of these out of a plate of phase segmentation
        information
    """
    MajorImpulseYieldContribution = 0
    FirstMinorImpulseYieldContribution = 1
    MajorImpulseAveragePopulationDoublingTime = 5
    FirstMinorImpulseAveragePopulationDoublingTime = 6
    MajorImpulseFlankAsymmetry = 8

    InitialAccelerationAsymptoteAngle = 10
    FinalRetardationAsymptoteAngle = 11
    InitialAccelerationAsymptoteIntersect = 15
    FinalRetardationAsymptoteIntersect = 16

    InitialLag = 20
    InitialLagAlternativeModel = 22
    TimeBeforeMajorGrowth = 23

    Modalities = 25
    ModalitiesAlternativeModel = 27

    Collapses = 26


class VectorPhenotypes(Enum):
    """The vector type phenotypes used to store phase segmentation

    Attributes:
        VectorPhenotypes.PhasesClassifications:
            1D vector the same length as growth data with the `CurvePhases`
            values for classification of which phase each population size
            measurement in the growth data is classified as.
        VectorPhenotypes.PhasesPhenotypes:
            1D vector of `CurvePhasePhenotypes` keyed dicts for each segment
            in the log2_curve.
    """
    PhasesClassifications = 0
    PhasesPhenotypes = 1


def filter_plate_custom_filter(
    plate: np.ndarray,
    phase: CurvePhases = CurvePhases.GrowthAcceleration,
    measure: CurvePhasePhenotypes = (CurvePhasePhenotypes.AsymptoteIntersection),
    phases_requirement: Callable[[tuple[PhaseMeasures, ...]], bool] = lambda phases: (
        len(phases) == 1
    ),
    phase_selector: Callable[[tuple[PhaseMeasures, ...]], PhaseMeasures] = lambda phases: phases[0],
) -> np.ndarray:
    def f(phenotype_vector: PhaseVector | None) -> float:
        if phenotype_vector is None:
            return np.nan
        try:
            phases = tuple(d for t, d in phenotype_vector if t == phase and d is not None)
            if phases_requirement(phases):
                return phase_selector(phases)[measure]
        except TypeError:
            pass
        return np.nan

    return np.asanyarray(np.frompyfunc(f, 1, 1)(plate), dtype=float)


def filter_plate_on_phase_id(
    plate: np.ndarray, phases_id: np.ndarray, measure: CurvePhasePhenotypes
) -> np.ndarray:
    def f(phenotype_vector: PhaseVector | None, phase_id: int | float) -> float:
        if (not isinstance(phenotype_vector, (Sequence, np.ndarray))
                or not np.isfinite(phase_id) or not 0 <= phase_id < len(phenotype_vector)):
            return np.nan
        measures = phenotype_vector[int(phase_id)][1]
        return measures.get(measure, np.nan) if measures is not None else np.nan

    return np.asanyarray(np.frompyfunc(f, 2, 1)(plate, phases_id), dtype=float)


def _get_phase_id(plate: np.ndarray, *phases: CurvePhases) -> np.ndarray:
    def f(vector: PhaseVector | None) -> int:
        if not phases or not isinstance(vector, Iterable):
            return -1
        i = 0
        for index, (phase, _) in enumerate(vector):
            if phase is phases[i]:
                i += 1
                if i == len(phases):
                    return index
        return -1

    return np.asanyarray(np.frompyfunc(f, 1, 1)(plate), dtype=int)


def _phase_finder(phase_vector: PhaseVector, phase: CurvePhases) -> tuple[int, ...]:
    return tuple(i for i, (kind, _) in enumerate(phase_vector) if kind is phase)


def _py_impulse_counter(phase_vector: PhaseVector | None) -> int:
    if not isinstance(phase_vector, Iterable):
        return -1
    return sum(1 for phase, _ in phase_vector if phase is CurvePhases.Impulse)


_np_impulse_counter = np.frompyfunc(_py_impulse_counter, 1, 1)


def _np_ma_impulse_counter(phases: np.ndarray) -> np.ndarray:
    data = np.asanyarray(_np_impulse_counter(phases))
    data[data < 0] = np.nan
    return data


def _py_inner_impulse_counter(phase_vector: PhaseVector | None) -> int:
    if not isinstance(phase_vector, Iterable):
        return -1
    try:
        acc = _phase_finder(phase_vector, CurvePhases.GrowthAcceleration)
        if not acc:
            return -1
        ret = _phase_finder(phase_vector, CurvePhases.GrowthRetardation)
        if not ret:
            return -1
        return _py_impulse_counter(phase_vector[acc[0]: ret[-1]])
    except TypeError:
        return -1


_np_inner_impulse_counter = np.frompyfunc(_py_inner_impulse_counter, 1, 1)


def _np_ma_inner_impulse_counter(phases: np.ndarray) -> np.ndarray:
    data = np.asanyarray(_np_inner_impulse_counter(phases), dtype=float)
    data[data < 0] = np.nan
    return data


def _py_collapse_counter(phase_vector: PhaseVector | None) -> int:
    if not isinstance(phase_vector, Iterable):
        return -1
    try:
        return sum(
            1 for phase in phase_vector if phase[0] == CurvePhases.Collapse
        )
    except TypeError:
        return -1


_np_collapse_counter = np.frompyfunc(_py_collapse_counter, 1, 1)


def _np_ma_collapse_counter(phases: np.ndarray) -> np.ndarray:
    data = np.asanyarray(_np_collapse_counter(phases))
    data[data < 0] = np.nan
    return data


def _py_get_major_impulse_for_plate(phases: PhaseVector | None) -> int:
    """Find the impulse with the greatest measured population doubling."""
    if not isinstance(phases, Iterable):
        return -1
    best_index, best_yield = -1, -np.inf
    for index, (kind, measures) in enumerate(phases):
        if kind is CurvePhases.Impulse and measures is not None:
            yield_value = measures.get(CurvePhasePhenotypes.PopulationDoublings, np.nan)
            if yield_value > best_yield:
                best_index, best_yield = index, yield_value
    return best_index


_np_get_major_impulse_for_plate = np.frompyfunc(
    _py_get_major_impulse_for_plate,
    1,
    1,
)


def _np_ma_get_major_impulse_indices(phases: np.ndarray) -> np.ndarray:
    data = np.asanyarray(_np_get_major_impulse_for_plate(phases))
    data[data < 0] = np.nan
    return data


def _py_get_flanking_angle_relation(
    phases: PhaseVector | None, major_impulse_index: int | float
) -> float:
    if phases is None or not np.isfinite(major_impulse_index):
        return np.inf
    index = int(major_impulse_index)
    kind, measures = phases[index]
    if measures is None or kind is not CurvePhases.Impulse:
        return np.inf

    def flank_angle(flank_index: int) -> float:
        if not 0 <= flank_index < len(phases):
            return np.arctan2(1, measures[CurvePhasePhenotypes.LinearModelSlope])
        flank, values = phases[flank_index]
        if values is None:
            return np.inf
        if flank is CurvePhases.Flat:
            return np.pi - np.abs(
                np.arctan2(1, measures[CurvePhasePhenotypes.LinearModelSlope])
                - np.arctan2(1, values[CurvePhasePhenotypes.LinearModelSlope])
            )
        if is_detected_non_linear(flank):
            return values[CurvePhasePhenotypes.AsymptoteAngle]
        return np.inf

    return flank_angle(index + 1) / flank_angle(index - 1)


_np_get_flanking_angle_relation = np.frompyfunc(
    _py_get_flanking_angle_relation,
    2,
    1,
)


def extract_phenotypes(
    plate: np.ndarray,
    meta_phenotype: CurvePhaseMetaPhenotypes,
    phenotypes: Mapping[growth_phenotypes.Phenotypes, np.ndarray],
) -> np.ndarray:
    if (
        meta_phenotype
        == CurvePhaseMetaPhenotypes.MajorImpulseYieldContribution
        or meta_phenotype
        == CurvePhaseMetaPhenotypes.FirstMinorImpulseYieldContribution
    ):

        index = (
            -1 if meta_phenotype
            == CurvePhaseMetaPhenotypes.MajorImpulseYieldContribution
            else -2
        )
        phase_need = (
            1 if meta_phenotype
            == CurvePhaseMetaPhenotypes.MajorImpulseYieldContribution
            else 2
        )

        return filter_plate_custom_filter(
            plate,
            phase=CurvePhases.Impulse,
            measure=CurvePhasePhenotypes.PopulationDoublings,
            phases_requirement=lambda phases: len(phases) >= phase_need,
            phase_selector=lambda phases:
            phases[np.argsort(tuple(
                phase[CurvePhasePhenotypes.PopulationDoublings]
                if phase[CurvePhasePhenotypes.PopulationDoublings]
                else -np.inf for phase in phases
            ))[index]]
        )

    elif (
        meta_phenotype
        == CurvePhaseMetaPhenotypes.MajorImpulseAveragePopulationDoublingTime
        or meta_phenotype
        == CurvePhaseMetaPhenotypes.FirstMinorImpulseAveragePopulationDoublingTime  # noqa: E501
    ):
        index = (
            -1 if meta_phenotype
            == CurvePhaseMetaPhenotypes.MajorImpulseAveragePopulationDoublingTime  # noqa: E501
            else -2
        )
        phase_need = (
            1 if meta_phenotype
            == CurvePhaseMetaPhenotypes.MajorImpulseAveragePopulationDoublingTime  # noqa: E501
            else 2
        )

        return filter_plate_custom_filter(
            plate,
            phase=CurvePhases.Impulse,
            measure=CurvePhasePhenotypes.PopulationDoublingTime,
            phases_requirement=lambda phases: len(phases) >= phase_need,
            phase_selector=lambda phases:
            phases[np.argsort(tuple(
                phase[CurvePhasePhenotypes.PopulationDoublings]
                if phase[CurvePhasePhenotypes.PopulationDoublings]
                else -np.inf for phase in phases
            ))[index]],
        )

    elif meta_phenotype == CurvePhaseMetaPhenotypes.InitialLag:

        flat_slope = filter_plate_custom_filter(
            plate,
            phase=CurvePhases.Flat,
            measure=CurvePhasePhenotypes.LinearModelSlope,
            phases_requirement=lambda phases: len(phases) > 0,
            phase_selector=lambda phases: phases[0],
        )

        flat_intercept = filter_plate_custom_filter(
            plate,
            phase=CurvePhases.Flat,
            measure=CurvePhasePhenotypes.LinearModelIntercept,
            phases_requirement=lambda phases: len(phases) > 0,
            phase_selector=lambda phases: phases[0],
        )

        impulses_phase = _get_phase_id(
            plate,
            CurvePhases.Flat,
            CurvePhases.Impulse,
        )

        impulse_slope = filter_plate_on_phase_id(
            plate,
            impulses_phase,
            measure=CurvePhasePhenotypes.LinearModelSlope,
        )

        impulse_intercept = filter_plate_on_phase_id(
            plate,
            impulses_phase,
            measure=CurvePhasePhenotypes.LinearModelIntercept,
        )

        lag = (
            impulse_intercept - flat_intercept
        ) / (flat_slope - impulse_slope)
        lag[lag < 0] = np.nan
        return lag

    elif meta_phenotype == CurvePhaseMetaPhenotypes.TimeBeforeMajorGrowth:

        flat_slope = filter_plate_custom_filter(
            plate,
            phase=CurvePhases.Flat,
            measure=CurvePhasePhenotypes.LinearModelSlope,
            phases_requirement=lambda phases: len(phases) > 0,
            phase_selector=lambda phases: phases[0],
        )

        flat_intercept = filter_plate_custom_filter(
            plate,
            phase=CurvePhases.Flat,
            measure=CurvePhasePhenotypes.LinearModelIntercept,
            phases_requirement=lambda phases: len(phases) > 0,
            phase_selector=lambda phases: phases[0],
        )

        impulses_phase = _np_ma_get_major_impulse_indices(plate)

        impulse_slope = filter_plate_on_phase_id(
            plate,
            impulses_phase,
            measure=CurvePhasePhenotypes.LinearModelSlope,
        )

        impulse_intercept = filter_plate_on_phase_id(
            plate,
            impulses_phase,
            measure=CurvePhasePhenotypes.LinearModelIntercept,
        )

        lag = (
            impulse_intercept - flat_intercept
        ) / (flat_slope - impulse_slope)
        lag[lag < 0] = np.nan
        return lag

    elif meta_phenotype == CurvePhaseMetaPhenotypes.InitialLagAlternativeModel:

        impulse_slope = filter_plate_custom_filter(
            plate,
            phase=CurvePhases.Impulse,
            measure=CurvePhasePhenotypes.LinearModelSlope,
            phases_requirement=lambda phases: len(phases) > 0,
            phase_selector=lambda phases:
            phases[np.argsort(tuple(
                phase[CurvePhasePhenotypes.PopulationDoublings] if
                phase[CurvePhasePhenotypes.PopulationDoublings]
                else -np.inf for phase in phases
            ))[-1]])

        impulse_intercept = filter_plate_custom_filter(
            plate,
            phase=CurvePhases.Impulse,
            measure=CurvePhasePhenotypes.LinearModelIntercept,
            phases_requirement=lambda phases: len(phases) > 0,
            phase_selector=lambda phases:
            phases[np.argsort(tuple(
                phase[CurvePhasePhenotypes.PopulationDoublings] if
                phase[CurvePhasePhenotypes.PopulationDoublings]
                else -np.inf for phase in phases
            ))[-1]])

        impulse_start = filter_plate_custom_filter(
            plate,
            phase=CurvePhases.Impulse,
            measure=CurvePhasePhenotypes.Start,
            phases_requirement=lambda phases: len(phases) > 0,
            phase_selector=lambda phases:
            phases[np.argsort(tuple(
                phase[CurvePhasePhenotypes.PopulationDoublings] if
                phase[CurvePhasePhenotypes.PopulationDoublings]
                else -np.inf for phase in phases
            ))[-1]])

        flat_slope = 0
        flat_intercept = phenotypes[
            growth_phenotypes.Phenotypes.ExperimentLowPoint
        ]
        low_point_time = phenotypes[
            growth_phenotypes.Phenotypes.ExperimentLowPointWhen
        ]

        lag = (
            impulse_intercept - np.log2(flat_intercept)
        ) / (flat_slope - impulse_slope)

        lag[
            (lag < 0)
            | (impulse_start < low_point_time)
            | (~np.isfinite(low_point_time))
        ] = np.nan
        return lag

    elif (
        meta_phenotype
        == CurvePhaseMetaPhenotypes.InitialAccelerationAsymptoteAngle
    ):
        return filter_plate_custom_filter(
            plate,
            phase=CurvePhases.GrowthAcceleration,
            measure=CurvePhasePhenotypes.AsymptoteAngle,
            phases_requirement=lambda phases: len(phases) > 0,
            phase_selector=lambda phases: phases[0]
        )

    elif (
        meta_phenotype
        == CurvePhaseMetaPhenotypes.FinalRetardationAsymptoteAngle
    ):

        return filter_plate_custom_filter(
            plate,
            phase=CurvePhases.GrowthRetardation,
            measure=CurvePhasePhenotypes.AsymptoteAngle,
            phases_requirement=lambda phases: len(phases) > 0,
            phase_selector=lambda phases: phases[-1]
        )

    elif (
        meta_phenotype
        == CurvePhaseMetaPhenotypes.InitialAccelerationAsymptoteIntersect
    ):
        return filter_plate_custom_filter(
            plate,
            phase=CurvePhases.GrowthAcceleration,
            measure=CurvePhasePhenotypes.AsymptoteIntersection,
            phases_requirement=lambda phases: len(phases) > 0,
            phase_selector=lambda phases: phases[0]
        )

    elif (
        meta_phenotype
        == CurvePhaseMetaPhenotypes.FinalRetardationAsymptoteIntersect
    ):

        return filter_plate_custom_filter(
            plate,
            phase=CurvePhases.GrowthRetardation,
            measure=CurvePhasePhenotypes.AsymptoteIntersection,
            phases_requirement=lambda phases: len(phases) > 0,
            phase_selector=lambda phases: phases[-1]
        )

    elif meta_phenotype == CurvePhaseMetaPhenotypes.Modalities:
        return _np_ma_impulse_counter(plate)

    elif meta_phenotype == CurvePhaseMetaPhenotypes.ModalitiesAlternativeModel:
        return _np_ma_inner_impulse_counter(plate)

    elif meta_phenotype == CurvePhaseMetaPhenotypes.Collapses:
        return _np_ma_collapse_counter(plate)

    elif meta_phenotype == CurvePhaseMetaPhenotypes.MajorImpulseFlankAsymmetry:
        indices = _np_ma_get_major_impulse_indices(plate)
        return np.asanyarray(_np_get_flanking_angle_relation(plate, indices), dtype=float)

    else:
        _logger.error(f"Not implemented phenotype extraction: {meta_phenotype}")
        return np.ones_like(plate) * np.nan


def get_phase_assignment_data(phenotypes: Phenotyper, plate: int) -> np.ma.MaskedArray:
    data = []
    vshape = None
    for x, y in phenotypes.enumerate_plate_positions(plate):
        v = phenotypes.get_curve_phases(plate, x, y)
        if (
            v is not None
            and v.ndim == 1
            and v.shape[0]
            and (vshape is None or v.shape == vshape)
        ):
            if vshape is None:
                vshape = v.shape
            data.append(v)
    return np.ma.array(data)


def get_phase_assignment_frequencies(phenotypes: Phenotyper, plate: int) -> np.ndarray:

    data = np.ma.masked_less(get_phase_assignment_data(phenotypes, plate), 0)
    if not data.count():
        raise ValueError(f"No classified phases on plate {plate}")
    min_length = int(data.max()) + 1
    return np.array([
        np.bincount(frame.compressed(), minlength=min_length)
        for frame in data.T
    ])


def get_variance_decomposition_by_phase(
    plate_phenotype: np.ndarray,
    phenotypes: Phenotyper,
    id_plate: int,
    id_time: int,
    min_members: int = 0,
) -> dict[CurvePhases | None, float]:
    filt = phenotypes.get_curve_qc_filter(id_plate)
    plate = np.ma.asarray(plate_phenotype) if filt is None else np.ma.masked_array(plate_phenotype, filt)
    ret: dict[Optional[CurvePhases], float] = {None: plate.ravel().var()}
    phases = phenotypes.get_curve_phases_at_time(id_plate, id_time)
    if phases is None:
        return ret
    ret.update({
        phase: plate[phases == phase.value].ravel().var()
        for phase in CurvePhases
        if (phases == phase.value).sum() > min_members
    })
    return ret


class PhaseData(Enum):
    Type = 0
    Members = 1
    Anchor = 2


class PhaseSide(Enum):
    Both = 0
    Left = 1
    Right = 2


@dataclass(eq=False)
class _AlignedPhase:
    kind: CurvePhases
    anchor: float
    members: set[tuple[int, int]] = field(default_factory=set)


def _relative_phase_bounds(
    measures: PhaseMeasures, major_time: float, end_time: float
) -> tuple[float, float]:
    start = measures[CurvePhasePhenotypes.Start]
    duration = measures[CurvePhasePhenotypes.Duration]
    scale = major_time if start < major_time else end_time - major_time
    if scale == 0:
        return 0., 0.
    return (start - major_time) / scale, (start + duration - major_time) / scale


def _phase_distance(cluster: _AlignedPhase, kind: CurvePhases, start: float, end: float) -> float:
    if cluster.kind is not kind:
        return np.inf
    if start <= cluster.anchor <= end:
        return 0.
    if end == start:
        return np.inf
    return min(abs(cluster.anchor - start), abs(cluster.anchor - end)) / (end - start)


def get_phase_phenotypes_aligned(
    phenotypes: Phenotyper, plate: int
) -> tuple[np.ndarray, PhaseLabels]:
    """Align the phases of each included curve around its largest growth impulse."""
    shape = phenotypes.state.get_plate_shape(plate)
    if shape is None:
        raise ValueError(f"No growth data on plate {plate}")
    excluded = phenotypes.get_curve_qc_filter(plate)
    vectors: list[PhaseVector] = []
    coordinates: list[tuple[int, int]] = []
    major_indices: list[int] = []
    major_times: list[float] = []
    for row, col in np.ndindex(shape):
        if excluded is not None and excluded[row, col]:
            continue
        vector = phenotypes.get_curve_phase_data(plate, row, col)
        if vector is None or isinstance(vector, np.generic):
            continue
        major = _py_get_major_impulse_for_plate(vector)
        if major < 0:
            continue
        measures = vector[major][1]
        if measures is None:
            continue
        coordinates.append((row, col))
        vectors.append(vector)
        major_indices.append(major)
        major_times.append(measures[CurvePhasePhenotypes.Start] + 0.5 * measures[CurvePhasePhenotypes.Duration])

    clusters: list[_AlignedPhase] = []
    if not vectors:
        return _ravel_phase_phenotypes(clusters, vectors, coordinates, shape)
    end_time = float(phenotypes.times.max())

    def seed(curve_id: int, start_index: int, stop_index: int) -> None:
        for index in range(start_index, stop_index):
            kind, measures = vectors[curve_id][index]
            if measures is None or kind is CurvePhases.Undetermined:
                continue
            start, end = _relative_phase_bounds(measures, major_times[curve_id], end_time)
            clusters.append(_AlignedPhase(kind, (start + end) / 2, {(curve_id, index)}))

    left_curve = max(range(len(vectors)), key=lambda index: major_indices[index])
    right_curve = max(range(len(vectors)), key=lambda i: len(vectors[i]) - major_indices[i])
    seed(left_curve, 0, major_indices[left_curve])
    seed(left_curve, major_indices[left_curve], major_indices[left_curve] + 1)
    major_cluster = clusters[-1]
    seed(right_curve, major_indices[right_curve] + 1, len(vectors[right_curve]))

    for iteration in range(10):
        for curve_id, vector in enumerate(vectors):
            previous: _AlignedPhase | None = None
            for index, (kind, measures) in enumerate(vector):
                if measures is None or kind is CurvePhases.Undetermined:
                    continue
                member = curve_id, index
                start, end = _relative_phase_bounds(measures, major_times[curve_id], end_time)
                anchor = (start + end) / 2
                if index == major_indices[curve_id]:
                    if member not in major_cluster.members:
                        major_cluster.anchor = 0.9 * major_cluster.anchor + 0.1 * anchor
                        major_cluster.members.add(member)
                    previous = major_cluster
                    continue

                first = 0 if previous is None else clusters.index(previous) + 1
                last = len(clusters)
                if index < major_indices[curve_id]:
                    last = clusters.index(major_cluster)
                else:
                    first = max(first, clusters.index(major_cluster) + 1)
                candidates = clusters[first:last]

                current = next((cluster for cluster in clusters if member in cluster.members), None)
                if current is not None:
                    if current in candidates and _phase_distance(current, kind, start, end) == 0:
                        previous = current
                        continue
                    current.members.remove(member)

                best = min(candidates, key=lambda cluster: _phase_distance(cluster, kind, start, end), default=None)
                if best is None or _phase_distance(best, kind, start, end) >= 1:
                    pos = next((i for i in range(first, last) if clusters[i].anchor > anchor), last)
                    best = _AlignedPhase(kind, anchor)
                    clusters.insert(pos, best)
                else:
                    best.anchor = 0.9 * best.anchor + 0.1 * anchor
                best.members.add(member)
                previous = best

        min_members = 0 if iteration == 9 else int(0.05 * len(vectors))
        clusters = sorted(
            (cluster for cluster in clusters if len(cluster.members) > min_members),
            key=lambda cluster: cluster.anchor,
        )

    return _ravel_phase_phenotypes(clusters, vectors, coordinates, shape)


def _ravel_phase_phenotypes(
    phases: Sequence[_AlignedPhase],
    vectors: Sequence[PhaseVector],
    coordinates: Sequence[tuple[int, int]],
    shape: tuple[int, int],
) -> tuple[np.ndarray, PhaseLabels]:
    labels = tuple((phase.kind, get_phenotypes_tuple(phase.kind)) for phase in phases)
    data = np.full((*shape, sum(len(keys) for _, keys in labels)), np.nan)
    offset = 0
    for phase, (_, keys) in zip(phases, labels):
        for curve_index, phase_index in phase.members:
            _, measures = vectors[curve_index][phase_index]
            if measures is not None:
                row, col = coordinates[curve_index]
                data[row, col, offset:offset + len(keys)] = [measures.get(key, np.nan) for key in keys]
        offset += len(keys)
    return data, labels
