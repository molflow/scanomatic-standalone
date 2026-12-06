from __future__ import annotations

import operator
from collections.abc import Iterator
from enum import Enum
from typing import TYPE_CHECKING, Optional, Union, cast

import numpy as np
from scipy.ndimage import (
    binary_closing,
    generic_filter,
    label,
)
from scipy.signal import convolve
from scipy.signal.windows import gaussian

from scanomatic.data_processing.convolution import FilterArray
from scanomatic.models.phases_models import SegmentationModel

if TYPE_CHECKING:
    from scanomatic.data_processing.phenotyper import Phenotyper

__EMPTY_FILT = np.array([]).astype(bool)


class CurvePhases(Enum):
    """Phases of curves recognized

    Attributes:
        CurvePhases.Multiple: Several types for same position, to be
            considered as an error.
        CurvePhases.Undetermined: Positions yet to be classified
            or not fulfilling any classification
        CurvePhases.Flat: Positions that exhibit no growth or collapse
        CurvePhases.GrowthAcceleration: Positions that are
            characterized by a positive second derivative
            and positive derivative.
        CurvePhases.GrowthRetardation: Positions that are
            characterized by a negative second derivative
            and positive derivative.
        CurvePhases.Impulse: Close to linear segment with growth.
        CurvePhases.Collapse: Close to linear segment with decreasing
            population size.
        CurvePhases.CollapseAcceleration: Positions that are
            characterized by a positive second derivative
            and negative derivative.
        CurvePhases.CollapseRetardation: Positions that are
            characterized by a negative second derivative
            and negative derivative.
        CurvePhases.UndeterminedNonLinear: Positions of curves that
            have only been determined not to be linear.
        CurvePhases.UndeterminedNonFlat: Positions that are not flat
            but whose properties otherwise has yet to be determined

    """
    Multiple = -1
    Undetermined = 0
    Flat = 1
    GrowthAcceleration = 2
    GrowthRetardation = 3
    Impulse = 4
    Collapse = 5
    CollapseAcceleration = 6
    CollapseRetardation = 7
    UndeterminedNonLinear = 8
    UndeterminedNonFlat = 9


class Thresholds(Enum):
    """Thresholds used by the phase algorithm

    Attributes:
        Thresholds.LinearModelExtension:
            Factor for impulse and collapse slopes to be
            considered equal to max/min point.
        Threshold.PhaseMinimumLength:
            The number of measurements needed for a segment to be
            considered detected.
        Thresholds.FlatlineSlopRequirement:
            Maximum slope for something to be flatline.
        Thresholds.UniformityThreshold:
            The fraction of positions considered that must agree on a
            certain direction of the first or second derivative.
        Thresholds.UniformityTestMinSize:
            The number of measurements included in the
            `UniformityThreshold` test.
        Thresholds.NonFlatLinearMinimumLength:
            Minimum length of collapse or impulse

    """
    LinearModelExtension = 0
    PhaseMinimumLength = 1
    FlatlineSlopRequirement = 2
    UniformityThreshold = 3
    UniformityTestMinSize = 4
    SecondDerivativeSigmaAsNotZero = 5
    NonFlatLinearMinimumLength = 7
    NonFlatLinearMinimumYield = 8
    NonFlatLinearMergeLengthMax = 9
    LinearityPeak = 10


class PhaseEdge(Enum):
    """Segment edges

    Attributes:
        PhaseEdge.Left: Left edge
        PhaseEdge.Right: Right edge
        PhaseEdge.Intelligent: Most interesting edge
    """
    Left = 0
    Right = 1
    Intelligent = 2


ThresholdsDict = dict[Thresholds, Union[int, float]]
DEFAULT_THRESHOLDS: ThresholdsDict = {
    Thresholds.LinearModelExtension: 0.05,
    Thresholds.PhaseMinimumLength: 3,
    Thresholds.NonFlatLinearMinimumLength: 5,
    Thresholds.FlatlineSlopRequirement: 0.02,
    Thresholds.UniformityThreshold: 0.4,
    Thresholds.UniformityTestMinSize: 7,
    Thresholds.SecondDerivativeSigmaAsNotZero: 0.15,
    Thresholds.NonFlatLinearMinimumYield: 0.1,
    Thresholds.NonFlatLinearMergeLengthMax: 0,
    Thresholds.LinearityPeak: 3}


def is_detected_non_linear(phase_type: CurvePhases) -> bool:
    return phase_type in (
        CurvePhases.GrowthAcceleration,
        CurvePhases.GrowthRetardation,
        CurvePhases.CollapseAcceleration,
        CurvePhases.CollapseRetardation,
    )


def is_detected_linear(phase_type: CurvePhases) -> bool:
    return phase_type in (
        CurvePhases.Flat,
        CurvePhases.Collapse,
        CurvePhases.Impulse,
    )


def is_undetermined(phase_type: CurvePhases) -> bool:
    return phase_type in (
        CurvePhases.Undetermined,
        CurvePhases.UndeterminedNonFlat,
        CurvePhases.UndeterminedNonLinear,
        CurvePhases.Multiple,
    )


def segment(
    segmentation_model: SegmentationModel,
    thresholds: Optional[ThresholdsDict] = None,
) -> Iterator[None]:
    """Iteratively segments a log2_curve into its component CurvePhases

    Args:
        segmentation_model:
            A data model with information
        thresholds:
            The thresholds dictionary to be used.
    """

    if thresholds is None:
        thresholds = DEFAULT_THRESHOLDS

    # IMPORTANT, should be before having set flat so that there are no edge
    # conditions.
    extensions, _ = get_linear_non_flat_extension_per_position(
        segmentation_model,
        thresholds,
    )

    # Mark all flats
    _set_flat_segments(segmentation_model, thresholds)

    yield None

    set_nonflat_linearity_segments(segmentation_model, extensions, thresholds)
    segmentation_model.phases = cast(np.ndarray, segmentation_model.phases)
    segmentation_model.phases[
        (segmentation_model.phases == CurvePhases.Undetermined.value) |
        (segmentation_model.phases == CurvePhases.UndeterminedNonFlat.value)
    ] = CurvePhases.UndeterminedNonLinear.value

    # Try to classify remaining positions as non linear phases
    for filt in _get_candidate_segment(
        segmentation_model.phases,
        test_value=CurvePhases.UndeterminedNonLinear.value,
    ):

        phase = _set_nonlinear_phase_type(
            segmentation_model,
            thresholds,
            filt,
            PhaseEdge.Intelligent,
        )

        yield None

        # If currently considered segment had no phase then it is undetermined
        if phase is CurvePhases.Undetermined:
            segmentation_model.phases[filt] = phase.value
            yield None

    # If there's an offset assume phase carries to edge
    if segmentation_model.offset:
        segmentation_model.phases[:segmentation_model.offset] = (
            segmentation_model.phases[segmentation_model.offset]
        )
        segmentation_model.phases[-segmentation_model.offset:] = (
            segmentation_model.phases[-segmentation_model.offset - 1]
        )
        yield None

    # Bridge neighbouring segments of same type if gap is one
    _fill_undefined_gaps(segmentation_model.phases)


def _align_derivative(values: np.ndarray, scan_count: int) -> np.ma.MaskedArray:
    padding = scan_count - values.size
    left = padding // 2
    return np.ma.masked_invalid(np.pad(values, (left, padding - left), mode='edge'))


def get_data_needed_for_segmentation(
    phenotyper_object: Phenotyper,
    plate: int,
    pos: tuple[int, int],
    thresholds: ThresholdsDict,
    model: Optional[SegmentationModel] = None,
) -> SegmentationModel:
    """Builds a segmentation model

    Args:
        phenotyper_object:
            The projects phenotyer
        plate:
            Plate index, zero-based
        pos:
            Row and column of position considered
        thresholds:
            Set of thresholds to be used.
        model:
            If a model should be reused, else it is created.
    Returns:
        Data container with information needed for segmentation
    """

    # TODO: It looks in images as there may be a slight offset between d and d2

    if model is None:
        model = SegmentationModel()

    model.plate = plate
    model.pos = pos
    if phenotyper_object.smooth_growth_data is None:
        raise ValueError("Growth curves must be smoothed before segmentation")
    model.log2_curve = np.ma.masked_invalid(
        np.log2(phenotyper_object.smooth_growth_data[plate][pos]),
    )
    model.times = phenotyper_object.times

    slopes = phenotyper_object.get_derivative(plate, pos)
    scan_count = model.times.size
    if slopes.size == 1:
        # A regression spanning the entire series gives one slope and no curvature.
        dydt = slopes
        d2yd2t = np.array([np.nan])
    else:
        gauss = gaussian(7, 3)
        gauss /= gauss.sum()
        difference = [1., 0., -1.]
        dydt = convolve(slopes, gauss, mode='valid')
        d2yd2t = convolve(dydt, difference, mode='valid')
        d2yd2t = convolve(d2yd2t, gauss, mode='valid')
        if max(dydt.size, d2yd2t.size) > scan_count:
            # A longer kernel can make 'valid' convolution exceed the scan grid.
            # Use the measured slopes and any supported centered differences.
            dydt = slopes
            d2yd2t = (
                convolve(slopes, difference, mode='valid')
                if slopes.size >= 3 else np.array([np.nan])
            )

    model.dydt = _align_derivative(dydt, scan_count)
    model.d2yd2t = _align_derivative(d2yd2t, scan_count)
    model.offset = 0

    model.phases = np.ones_like(
        cast(np.ndarray, model.log2_curve),
    ).astype(int) * CurvePhases.Undetermined.value

    # Determine second derivative signs
    model.d2yd2t_signs = np.sign(model.d2yd2t.filled(0))
    if not model.d2yd2t.mask.all():
        model.d2yd2t_signs[
            np.abs(model.d2yd2t)
            < thresholds[Thresholds.SecondDerivativeSigmaAsNotZero]
            * model.d2yd2t.std()
        ] = 0

    # Determine first derivative signs for flatness questions
    model.dydt_signs = np.sign(model.dydt.filled(0))
    model.dydt_signs[
        np.abs(model.dydt)
        < thresholds[Thresholds.FlatlineSlopRequirement]
    ] = 0

    return model


def get_curve_classification_in_steps(
    phenotyper: Phenotyper,
    plate: int,
    position: tuple[int, int],
    thresholds: Optional[ThresholdsDict] = None,
) -> tuple[list[np.ndarray], SegmentationModel]:
    if thresholds is None:
        thresholds = DEFAULT_THRESHOLDS

    model = get_data_needed_for_segmentation(
        phenotyper,
        plate,
        position,
        thresholds,
    )
    model.phases = cast(np.ndarray, model.phases)
    states = [model.phases.copy()]
    for _ in segment(model, thresholds):
        if not (model.phases == states[-1]).all():
            states.append(model.phases.copy())

    return states, model


def _get_flanks(phases: np.ndarray, filt: FilterArray) -> tuple[int | None, int | None]:

    n = filt.sum()
    if n == 0:
        return None, None,
    elif n == 1:
        left = right = np.where(filt)[0][0]
    else:
        left, right = np.where(filt)[0][0::n - 1]

    if left > 0 and right < phases.size - 2:
        return phases[left - 1], phases[right + 1]
    elif left > 0:
        return phases[left - 1], None
    elif right < phases.size - 2:
        return None, phases[right + 1]
    else:
        return None, None


def _fill_undefined_gaps(phases: np.ndarray) -> None:
    """Fills in undefined gaps if same phase on each side

    Maximum gap size is 1

    :param phases: The phase classification array
    """

    undefined, = np.where(phases == CurvePhases.Undetermined.value)
    last_index = phases.size - 1

    # If the log2_curve is just two measurements this makes little sense
    if last_index < 2:
        return

    for loc in undefined:

        if loc == 0:
            if phases[1] != CurvePhases.Undetermined.value:
                phases[loc] = phases[loc + 1]
        elif loc == last_index:
            if phases[loc - 1] != CurvePhases.Undetermined.value:
                phases[loc] = phases[loc - 1]
        elif (
            phases[loc - 1] == phases[loc + 1]
            and phases[loc + 1] != CurvePhases.Undetermined.value
            and phases[loc + 1] not in (
                CurvePhases.Impulse.value,
                CurvePhases.Collapse.value,
            )
        ):
            phases[loc] = phases[loc + 1]


def _get_candidate_segment(
    complex_segment: np.ndarray,
    test_value: int = True,
) -> Iterator[np.ndarray]:
    """While complex_segment contains any test_value the first
    segment of such will be returned as a boolean array

    :param complex_segment: an array
    :param test_value: the value to look for
    """
    while True:
        labels, n_labels = label(complex_segment == test_value)

        if n_labels:
            yield labels == 1
        else:
            break


def classifier_flat(model: SegmentationModel) -> tuple[CurvePhases, FilterArray]:
    model.dydt_signs = cast(np.ndarray, model.dydt_signs)
    return CurvePhases.Flat, _bridge_candidates(model.dydt_signs == 0)


def _set_flat_segments(model: SegmentationModel, thresholds: ThresholdsDict) -> None:
    model.phases = cast(np.ndarray, model.phases)
    model.phases[...] = CurvePhases.UndeterminedNonFlat.value
    _, flats = classifier_flat(model)
    for length, left, right in zip(*_get_candidate_lengths_and_edges(flats)):
        if length >= thresholds[Thresholds.PhaseMinimumLength]:
            model.phases[left: right] = CurvePhases.Flat.value


def get_tangent_proximity(
    model: SegmentationModel,
    loc: int,
    thresholds: ThresholdsDict,
) -> FilterArray:
    # Getting back the sign and values for linear model
    model.dydt = cast(np.ndarray, model.dydt)
    model.log2_curve = cast(np.ndarray, model.log2_curve)
    model.times = cast(np.ndarray, model.times)
    loc_slope = model.dydt[loc]
    loc_value = model.log2_curve[loc]
    loc_time = model.times[loc]

    if np.ma.is_masked(loc_value) or np.ma.is_masked(loc_slope):
        return np.zeros_like(model.times, dtype=bool)

    # Tangent at max
    tangent = (model.times - loc_time) * loc_slope + loc_value

    # Find all candidates
    return (
        np.abs(model.log2_curve - tangent)
        < np.abs(thresholds[Thresholds.LinearModelExtension] * loc_slope)
    ).filled(False)


def _validate_linear_non_flat_phase(
    model: SegmentationModel,
    elected: FilterArray,
    phase: CurvePhases,
    thresholds: ThresholdsDict,
) -> bool:
    if (
        phase is CurvePhases.Undetermined
        or elected.sum() < thresholds[Thresholds.NonFlatLinearMinimumLength]
    ):
        # if model.pos == (8, 3):
        #     print(
        #         "***Failed phase, too short ({3}, {4}) {0} / {1} < {2}".format(  # noqa: E501
        #             phase,
        #             elected.sum(),
        #             thresholds[Thresholds.NonFlatLinearMinimumLength],
        #             model.plate,
        #             model.pos,
        #     ))
        return False

    # Get first and last index of elected stretch
    left, right = np.where(elected)[0][0::elected.sum() - 1]
    model.log2_curve = cast(np.ndarray, model.log2_curve)
    if model.offset:

        if (
            model.log2_curve[model.offset: -model.offset][right]
            - model.log2_curve[model.offset: -model.offset][left]
        ) * (
            -1 if phase is CurvePhases.Collapse else 1
        ) < thresholds[Thresholds.NonFlatLinearMinimumYield]:

            # print("***Failed phase ({2}, {3}): {0:.2f}".format(
            #    np.abs(model.log2_curve[left] - model.log2_curve[right]),
            #    None,
            #    model.plate,
            #    model.pos,
            # ))

            return False
    elif (
        model.log2_curve[right] - model.log2_curve[left]
    ) * (
        -1 if phase is CurvePhases.Collapse else 1
    ) < thresholds[Thresholds.NonFlatLinearMinimumYield]:
        # print("***Failed phase ({2}, {3}): {0:.2f}".format(
        #    np.abs(model.log2_curve[left] - model.log2_curve[right]),
        #    None,
        #    model.plate,
        #    model.pos,
        # ))
        return False

    """
    print("*Good phase ({2}, {3}): {0:.2f}, {1:.2f}".format(
        model.log2_curve[left],
        model.log2_curve[right],
        model.plate,
        model.pos,
    ))
    """
    return True


def classifier_nonflat_linear(
    model: SegmentationModel,
    thresholds: ThresholdsDict,
    filt: FilterArray,
) -> tuple[CurvePhases, FilterArray, bool]:
    """

    Args:
        model (scanomatic.models.phases_models.SegmentationModel):
            Data container for the log2_curve.
        thresholds (dict):
            Set of thresholds to use
        filt (numpy.ndarray):
            Boolean arrays of what positions to consider

    Returns:

    """

    # Verify that there's data
    model.dydt = cast(np.ndarray, model.dydt)
    model.phases = cast(np.ndarray, model.phases)
    if model.dydt[filt].any() in (np.ma.masked, False):

        model.phases[filt] = CurvePhases.UndeterminedNonLinear.value

        # Since no segment was detected there are no bordering segments
        return (
            CurvePhases.Undetermined,
            np.zeros_like(filt).astype(bool),
            False,
        )

    # Determine value and position of steepest slope
    loc_slope = np.abs(model.dydt[filt]).max()
    loc = np.where((np.abs(model.dydt) == loc_slope) & filt)[0][0]
    # if model.pos == (8, 3):
    #     print loc

    # Update filt to allow extension into undetermined positions
    filt = (
        filt
        | (model.phases == CurvePhases.Undetermined.value)
        | (model.phases == CurvePhases.UndeterminedNonFlat.value)
    )

    filt, _ = label(filt)
    filt = filt == filt[loc]

    # if model.pos == (8, 3):
    #     print filt.sum()

    # Determine comparison operator for first derivative
    phase = CurvePhases.Collapse if loc_slope < 0 else CurvePhases.Impulse

    candidates = get_tangent_proximity(model, loc, thresholds)

    # if model.pos == (8, 3):
    #    print candidates.sum()

    candidates &= filt

    # if model.pos == (8, 3):
    #    print candidates.sum()

    candidates = _bridge_candidates(candidates)
    candidates, n_found = label(candidates)

    # if model.pos == (8, 3):
    #   print candidates.sum()

    # Verify that there's actually still a candidate at the peak value
    if n_found == 0 or not candidates[loc]:

        # model.phases[filt] = CurvePhases.UndeterminedNonLinear.value
        model.phases[loc] = CurvePhases.Undetermined.value
        # Since no segment was detected there are no bordering segments
        return (
            CurvePhases.Undetermined,
            np.zeros_like(candidates).astype(bool),
            False,
        )

    elected = candidates == candidates[loc]

    if not _validate_linear_non_flat_phase(model, elected, phase, thresholds):
        if elected.sum() < thresholds[Thresholds.NonFlatLinearMergeLengthMax]:
            # If flanking is consistent and elected not too long
            # Rewrite region as flanks and return that nothing was detected
            flanks = set(
                f for f in _get_flanks(model.phases, elected)
                if f is not None
            )
            if len(flanks) == 1:
                # We must ensure that we don't return phase to more initial
                # states of indeterminate.
                flank = flanks.pop()
                if flank not in (
                    CurvePhases.Undetermined.value,
                    CurvePhases.UndeterminedNonFlat.value,
                ):
                    if model.pos == (8, 3):
                        print(
                            "***Special condition setting elected on curve ({2}, {3}) to flank {0} {1}".format(  # noqa: E501
                                flank,
                                elected,
                                model.plate,
                                model.pos,
                            ),
                        )
                    model.phases[elected] = flank
                    return (
                        CurvePhases.Undetermined,
                        np.zeros_like(candidates).astype(bool),
                        False,
                    )

        # if model.pos == (8, 3):
        #    print(
        #        "*** Writing loc {0} as {1}".format(
        #            loc,
        #            CurvePhases.Undetermined,
        #        ),
        #    )
        model.phases[loc] = CurvePhases.Undetermined.value
        return (
            CurvePhases.Undetermined,
            np.zeros_like(candidates).astype(bool),
            False,
        )

    return phase, elected, True


def _set_nonflat_linear_segment(
    model: SegmentationModel,
    thresholds: ThresholdsDict,
) -> FilterArray:
    """

    Args:
        model (scanomatic.models.phases_models.SegmentationModel):
            Data container for the log2_curve
        thresholds (dict):
            Set of thresholds used.

    Returns:

    """

    # yield / total yield maybe though if total yield failed nothing
    # will be reported

    # All positions with sufficient slope
    model.phases = cast(np.ndarray, model.phases)
    filt = (model.phases == CurvePhases.UndeterminedNonFlat.value)

    # In case there are small regions left
    if not filt.any():

        # Since no segment was detected there are no bordering segments
        # print "Empty filt"
        return __EMPTY_FILT

    phase, elected, valid = classifier_nonflat_linear(model, thresholds, filt)

    # Verify that the elected phase fulfills length threshold
    if not valid:
        # Since no segment was detected there are no bordering segments
        # print "Not valid {0}".format(elected)
        # print "Phases {0}".format(model.phases)
        return __EMPTY_FILT

    # Update filt for border detection below before updating elected!
    filt = (
        (model.phases == CurvePhases.Undetermined.value)
        | (model.phases == CurvePhases.UndeterminedNonLinear.value)
        | (model.phases == CurvePhases.UndeterminedNonFlat.value)
    )

    # Only consider flanking those that have valid sign.
    # TODO: Note that it can cause an issue if log2_curve is very wack, could
    # merge two segments that shouldn't be Probably extremely unlikely
    op1 = operator.le if phase is CurvePhases.Collapse else operator.ge
    if model.dydt_signs is None:
        raise ValueError("Phase classification requires first derivative signs")
    filt &= op1(model.dydt_signs, 0)

    # Set the detected phase
    if model.offset:
        model.phases[model.offset: -model.offset][elected] = phase.value
    else:
        model.phases[elected] = phase.value

    # Locate flanking segments
    loc = np.where(elected)[0][0]
    border_candidates, _ = label(filt)
    loc_label = border_candidates[loc]
    return (border_candidates == loc_label) - elected


def _get_candidate_lengths_and_edges(
    candidates: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    kernel = [-1, 1]
    edges = convolve(candidates, kernel, mode='same')
    lefts, = np.where(edges == -1)
    rights, = np.where(edges == 1)
    if rights.size < lefts.size:
        rights = np.hstack((rights, candidates.size))
    return rights - lefts, lefts, rights


def _bridge_candidates(
    candidates: np.ndarray,
    structure: tuple[bool, ...] | np.ndarray = (True, True, True, True, True),
) -> FilterArray:

    return (
        binary_closing(candidates.astype(bool), structure=structure)
        | candidates.astype(bool)
    )


def classifier_nonlinear(
    model: SegmentationModel,
    thresholds: ThresholdsDict,
    filt: np.ndarray,
    test_edge: PhaseEdge,
) -> tuple[CurvePhases, FilterArray]:
    """ Classifies non-linear segments

    Args:
        model:
            Data container for the log2_curve
        thresholds:
            The set of thresholds used
        filt:
            A boolean vector for what positions are considered
        test_edge:
            Which edge to test of the filted segment.

    Returns:

    """

    phase = classify_non_linear_segment_type(
        model,
        thresholds,
        filt,
        test_edge,
    )
    if phase is CurvePhases.Undetermined:
        return phase, np.zeros_like(filt).astype(bool)

    # Determine which operators to be used for first (op1) and second (op2)
    # derivative signs
    if (
        phase is CurvePhases.GrowthAcceleration
        or phase is CurvePhases.GrowthRetardation
    ):
        op1 = operator.ge
    else:
        op1 = operator.le

    if (
        phase is CurvePhases.GrowthAcceleration
        or phase is CurvePhases.CollapseRetardation
    ):
        op2 = operator.ge
    else:
        op2 = operator.le

    if model.dydt_signs is None or model.d2yd2t_signs is None:
        raise ValueError("Phase classification requires first and second derivative signs")
    candidates = filt & op1(model.dydt_signs, 0) & op2(model.d2yd2t_signs, 0)
    candidates = generic_filter(
        candidates,
        _custom_filt,
        size=9,
        mode='nearest'
    )
    candidates, label_count = label(candidates)

    if label_count:
        candidates = candidates == (
            1 if test_edge is PhaseEdge.Left else label_count
        )
        return phase, candidates

    return CurvePhases.Undetermined, np.zeros_like(candidates).astype(bool)


def classify_non_linear_segment_type(
    model: SegmentationModel,
    thresholds: ThresholdsDict,
    filt: np.ndarray,
    test_edge: PhaseEdge,
) -> CurvePhases:
    """Classifies the primary non-linear phase in a segment

    Args:
        model:
            Data container for the log2_curve
        thresholds:
            Set of thresholds used
        filt:
            Boolean array defining the segment of interest
        test_edge:
            Which side of the segment is of most concern

    Returns:
        The type of phase most likely present.
    """
    phase = CurvePhases.Undetermined
    model.dydt = cast(np.ndarray, model.dydt)
    model.d2yd2t = cast(np.ndarray, model.d2yd2t)
    if any((
        v < thresholds[Thresholds.PhaseMinimumLength]
        for v in (
            filt.sum(),
            (~model.dydt[filt].mask).sum(),
            (~model.d2yd2t[filt].mask).sum(),
        )
    )):
        return CurvePhases.Undetermined

    # Define type at one of the edges
    if test_edge is PhaseEdge.Intelligent:

        # This takes a rough estimate of which side is more interesting
        # based on the location of the steepest slope
        steepest_loc = np.abs(model.dydt[filt]).argmax()
        test_edge = (
            PhaseEdge.Left if steepest_loc / filt.sum() < 0.5
            else PhaseEdge.Right
        )

    model.dydt_signs = cast(np.ndarray, model.dydt_signs)
    model.d2yd2t_signs = cast(np.ndarray, model.d2yd2t_signs)
    if test_edge is PhaseEdge.Left:
        for test_length in range(
            int(thresholds[Thresholds.PhaseMinimumLength]),
            model.dydt.size,
            4
        ):
            d2yd2t_section = model.d2yd2t_signs[filt][:test_length]
            dydt_section = model.dydt_signs[filt][:test_length]
            phase = _classify_non_linear_segment_type(
                dydt_section,
                d2yd2t_section,
                thresholds,
            )
            if phase != CurvePhases.Undetermined:
                break
    elif test_edge is PhaseEdge.Right:
        for test_length in range(
            int(thresholds[Thresholds.PhaseMinimumLength]),
            model.dydt.size,
            4,
        ):
            d2yd2t_section = model.d2yd2t_signs[filt][-test_length:]
            dydt_section = model.dydt_signs[filt][-test_length:]
            phase = _classify_non_linear_segment_type(
                dydt_section,
                d2yd2t_section,
                thresholds,
            )
            if phase != CurvePhases.Undetermined:
                break

    return phase


def _set_nonlinear_phase_type(
    model: SegmentationModel,
    thresholds: ThresholdsDict,
    filt: np.ndarray,
    test_edge: PhaseEdge,
) -> CurvePhases:
    """ Determines type of non-linear phase.

    Function filters the first and second derivatives, only looking
    at a number of measurements near one of the two edges of the
    candidate region. The signs of each (1st and 2nd derivative)
    are used to determine the type of phase.

    Note:
        Both derivatives need a sufficient deviation from 0 to be
        considered to have a sign.

    Args:
        model:
            Data container for the log2_curve analysed.
        thresholds:
            A collection of thresholds to use
        filt:
            Boolean array of positions considered
        test_edge:
            At which edge (left or right) of the filt the
            test should be performed


    Returns: The phase type, any of the following
        CurvePhases.Undetermined (failed detection),
        CurvePhases.GrowthAcceleration,
        CurvePhases.CollapseAcceleration,
        CurvePhases.GrowthRetardation,
        CurvePhases.CollapseRetardation

    """

    phase, candidates = classifier_nonlinear(
        model,
        thresholds,
        filt,
        test_edge,
    )

    if (
        phase is CurvePhases.Undetermined
        or candidates.sum() < thresholds[Thresholds.PhaseMinimumLength]
    ):
        return CurvePhases.Undetermined

    model.phases = cast(np.ndarray, model.phases)
    if model.offset:
        model.phases[model.offset: -model.offset][candidates] = phase.value
    else:
        model.phases[candidates] = phase.value

    return phase


def _classify_non_linear_segment_type(
    dydt_section: np.ndarray,
    d2yd2t_section: np.ndarray,
    thresholds: ThresholdsDict,
) -> CurvePhases:
    """Classifies non linear segment

    Args:
        dydt_section: First derivative signs
        d2yd2t_section: Second derivative signs

    Returns: CurvePhase

    """

    if (
        d2yd2t_section.size == 0
        or d2yd2t_section.sum() == 0
        or dydt_section.sum() == 0
    ):
        return CurvePhases.Undetermined

    # Classify as acceleration or retardation
    sign = np.sign(d2yd2t_section.mean())
    if sign == 0:
        return CurvePhases.Undetermined
    op = operator.le if sign < 0 else operator.ge
    value = op(d2yd2t_section, 0).mean() * sign

    if value > thresholds[Thresholds.UniformityThreshold]:
        candidate_phase_types = (
            CurvePhases.GrowthAcceleration,
            CurvePhases.CollapseRetardation,
        )
    elif value < -thresholds[Thresholds.UniformityThreshold]:
        candidate_phase_types = (
            CurvePhases.GrowthRetardation,
            CurvePhases.CollapseAcceleration,
        )
    else:
        return CurvePhases.Undetermined

    # Classify as acceleration or retardation
    sign = np.sign(dydt_section.mean())
    if sign == 0:
        return CurvePhases.Undetermined
    op = operator.le if sign < 0 else operator.ge
    value = op(dydt_section, 0).mean() * sign

    if value > thresholds[Thresholds.UniformityThreshold]:
        return candidate_phase_types[0]
    elif value < -thresholds[Thresholds.UniformityThreshold]:
        return candidate_phase_types[1]
    else:
        return CurvePhases.Undetermined


def _custom_filt(v: FilterArray, max_gap: int = 3, min_length: float = 3) -> bool | np.bool_:
    w, = np.where(v)
    if not w.any():
        return False
    filtered = convolve(
        v[w[0]:w[-1] + 1] == np.False_,
        (1,) * max_gap,
        mode='same',
    ) < max_gap
    padded = np.hstack([(0,), filtered, (0,)]).astype(int)
    diff = np.diff(padded)
    return (np.where(diff < 0)[0] - np.where(diff > 0)[0]).max() >= min_length


def get_linear_non_flat_extension_per_position(
    model: SegmentationModel,
    thresholds: ThresholdsDict,
) -> tuple[np.ndarray, dict[int, FilterArray]]:
    if model.phases is None:
        raise ValueError("Cannot extend phases before segmentation")
    filt = (model.phases != CurvePhases.Flat.value)
    if isinstance(filt, np.ma.masked_array):
        filt = filt.filled(False)

    extension_lengths = np.zeros_like(filt, dtype=int)
    extension_borders = {}

    for loc in range(extension_lengths.size):

        if not filt[loc]:
            continue

        candidates = get_tangent_proximity(model, loc, thresholds)

        candidates &= filt

        candidates = _bridge_candidates(candidates)
        candidates, n_found = label(candidates)

        # Verify that there's actually still a candidate at the peak value
        if n_found == 0 or not candidates[loc]:
            continue

        elected = candidates == candidates[loc]

        # Count length of linear phase
        extension_lengths[loc] = elected.sum()

        # e_where = np.where(extension_lengths)[0]
        extension_borders[loc] = elected  # (e_where[0], e_where[-1] + 1)

    return extension_lengths, extension_borders


def get_barad_dur_towers(
    extension_lengths: np.ndarray,
    filt: FilterArray,
    thresholds: ThresholdsDict,
) -> tuple[np.ndarray | None, int]:

    peaks = np.hstack((
        [0],
        convolve(extension_lengths, [-1, 2, -1], mode='valid'),
        [0],
    ))
    peaks = (peaks > thresholds[Thresholds.LinearityPeak]) & filt

    # slopes = np.hstack((
    #     [0],
    #     convolve(extension_lengths, [1, 0, -1], mode='valid'),
    #     [0],
    # ))
    # peak_directions = slopes[peaks]

    if not peaks.any():
        return None, 0

    # Do once per non flat segment!

    positions = np.where(peaks)[0]

    if len(positions) > 1:

        lefts = positions[::2]
        rights = positions[1::2]

    else:

        lefts = [None]
        rights = positions

    arange = np.arange(filt.size)
    in_out_filt = np.zeros_like(filt)
    for left, right in zip(lefts, rights):
        in_out_filt = in_out_filt | (
            (arange >= left if left is not None else 0)
            & (arange <= right)
        )

    out_in_filt = (~ in_out_filt) & filt
    in_out_filt &= filt

    io_mean = extension_lengths[in_out_filt].mean()
    oi_mean = extension_lengths[out_in_filt].mean()
    # print ("{0} vs {1}".format(io_mean, oi_mean))

    if io_mean > oi_mean:
        candidates = in_out_filt
    else:
        candidates = out_in_filt

    return label(candidates)


def set_nonflat_linearity_segments(
    model: SegmentationModel,
    extension_lengths: np.ndarray,
    thresholds: ThresholdsDict,
) -> SegmentationModel:
    model.phases = cast(np.ndarray, model.phases)
    filt = model.phases != CurvePhases.Flat.value
    model.phases[filt] = CurvePhases.UndeterminedNonFlat.value

    # print("{0}, {1}: Candidates ({3}) {2}".format(
    #     model.plate,
    #     model.pos,
    #     labeled_candidates,
    #     n_candidates,
    # ))
    labeled_candidates, n_candidates = get_barad_dur_towers(
        extension_lengths,
        filt,
        thresholds,
    )

    if labeled_candidates is None or n_candidates == 0:
        return model

    for candidate in range(1, n_candidates + 1):

        cur_filt = labeled_candidates == candidate
        attempt = 0

        # print cur_filt.astype(int)
        # print model.phases.data

        while cur_filt.any():
            # print("Segment {0}: {1}".format(
            #     positions[i],
            #     positions[i + 1] + 1,
            # ))
            phase, elected, valid = classifier_nonflat_linear(
                model,
                thresholds,
                cur_filt,
            )
            if valid:
                model.phases[elected] = phase.value

                # Expand so that two segments may not collide
                ext_elected = convolve(
                    elected,
                    [1, 1, 1],
                    mode='same',
                ).astype(bool)
                elected_padding = (
                    ext_elected.astype(int) - elected.astype(int)
                ) > 0
                filt[ext_elected] = False

                model.phases[elected_padding] = (
                    CurvePhases.UndeterminedNonLinear.value
                )
                # print("***{1} Found segment, phases now {0}".format(
                #     model.phases.data,
                #     model.pos,
                # ))
                break
            else:
                # print("***Invalid segment {1}, filt was {0}".format(
                #     cur_filt.astype(int),
                #     elected.astype(int),
                # ))
                cur_filt = cur_filt & (
                    model.phases == CurvePhases.UndeterminedNonFlat.value
                )

            attempt += 1
            if attempt > 100:
                break

    return model
