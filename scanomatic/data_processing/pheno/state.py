from collections import deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Literal, Optional, cast, overload

import numpy as np
import numpy.typing as npt
from pydantic import BeforeValidator

from scanomatic.data_processing.growth_phenotypes import Phenotypes
from scanomatic.data_processing.norm import (
    NormState,
    OffsetMask,
    Offsets,
    get_reference_positions,
)
from scanomatic.data_processing.phases.features import CurvePhaseMetaPhenotypes
from scanomatic.data_processing.phenotypes import (
    Phenotype,
    PhenotypeDataType,
    infer_phenotype_from_name,
)
from scanomatic.generics.phenotype_filter import Filter, FilterArray
from scanomatic.io.logger import get_logger
from scanomatic.io.meta_data import MetaData2

_logger = get_logger("Phenotyper State")

# Saved projects use a NumPy object array with one phenotype dictionary per plate.
PlateByPhenotypeArrays = npt.NDArray[np.object_]
PlatePhenotypes = dict[Phenotype, np.ndarray]
# Older QC histories may contain NumPy integer coordinates from array indexing.
_SavedIndex = Annotated[int, BeforeValidator(lambda x: int(x) if isinstance(x, np.integer) else x)]
PositionAxis = _SavedIndex | Sequence[_SavedIndex] | np.ndarray
UndoAction = tuple[tuple[PositionAxis, ...], Phenotype | None, int | np.integer | np.ndarray]


def _plate_mapping(value: object) -> PlatePhenotypes | None:
    """Expose the dictionary inside a plate's NumPy object-array slot by reference."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Expected a phenotype dictionary per plate")
    # NumPy records only dtype=object. The extraction and legacy conversion
    # paths store enum-keyed arrays, and QC edits mutate that same dictionary.
    return cast(PlatePhenotypes, value)


def _plate_mappings(plates: PlateByPhenotypeArrays) -> Iterator[PlatePhenotypes | None]:
    return (_plate_mapping(value) for value in plates)


DEFAULT_NO_GROWTH_THRESHOLD = 0.6
DEFAULT_DOUBLING_THRESHOLD = 1.0


@dataclass
class PhenotyperSettings:
    median_kernel_size: int
    gaussian_filter_sigma: float
    linear_regression_size: int
    phenotypes_inclusion: Optional[PhenotypeDataType] = (
        PhenotypeDataType.Trusted
    )
    no_growth_monotonicity_threshold: float = DEFAULT_NO_GROWTH_THRESHOLD
    no_growth_pop_doublings_threshold: float = DEFAULT_DOUBLING_THRESHOLD

    @property
    def inclusion(self) -> PhenotypeDataType:
        return self.phenotypes_inclusion or PhenotypeDataType.Trusted

    def __post_init__(self) -> None:
        assert (
            self.median_kernel_size % 2 == 1
        ), "Median kernel size must be odd"


@dataclass
class PhenotyperState:
    phenotypes: Optional[PlateByPhenotypeArrays]
    raw_growth_data: np.ndarray

    normalized_phenotypes: Optional[PlateByPhenotypeArrays] = field(
        default=None,
    )
    meta_data: Optional[MetaData2] = field(default=None)
    phenotype_filter: Optional[PlateByPhenotypeArrays] = field(
        default=None,
    )
    phenotype_filter_undo: Optional[tuple[deque[UndoAction], ...]] = field(default=None)
    reference_surface_positions: object = field(default_factory=list)
    smooth_growth_data: Optional[np.ndarray] = field(default=None)
    times_data: Optional[np.ndarray] = field(default=None)
    vector_meta_phenotypes: Optional[PlateByPhenotypeArrays] = field(
        default=None,
    )
    vector_phenotypes: Optional[PlateByPhenotypeArrays] = field(default=None)

    def __post_init__(self) -> None:
        if len(self._stored_offsets()) != len(self.raw_growth_data):
            self.reference_surface_positions = [
                Offsets.LowerRight() for _ in self.enumerate_plates
            ]

    @property
    def enumerate_plates(self) -> Iterator[int]:
        for i in range(len(self.raw_growth_data)):
            yield i

    @property
    def plate_shapes(self) -> Iterator[tuple[int, int] | None]:
        for plate in self.raw_growth_data:
            if plate is None:
                yield None
            else:
                yield plate.shape[:2]

    def get_plate_shape(self, plate: int) -> Optional[tuple[int, int]]:
        plate_arr = self.raw_growth_data[plate]
        if plate_arr is None:
            return None
        return plate_arr.shape[:2]

    def _stored_offsets(self) -> Sequence[object]:
        value = self.reference_surface_positions
        if isinstance(value, np.ndarray):
            array = np.asarray(value)
            return list(array) if array.ndim else ()
        return value if isinstance(value, (list, tuple)) else ()

    def reference_offsets(self) -> list[OffsetMask]:
        """Read the per-plate masks used by normalization from the saved representation."""
        positions = self._stored_offsets()
        if len(positions) != len(self.raw_growth_data):
            raise ValueError("Reference offsets must contain one control mask per plate")
        offsets = [np.asarray(mask, dtype=bool) for mask in positions]
        if any(mask.shape != (2, 2) or mask.sum() != 1 for mask in offsets):
            raise ValueError("Each control mask must select one of four reference positions")
        return offsets

    def has_reference_surface_positions(self) -> bool:
        return (
            self.phenotypes is not None
            and len(self._stored_offsets()) == len(self.phenotypes)
        )

    def has_phenotype_filter_undo(self) -> bool:
        return (
            self.phenotype_filter_undo is not None
            and self.phenotypes is not None
            and len(self.phenotypes) == len(self.phenotype_filter_undo)
        )

    def has_phenotypes_for_plate(self, plate: int) -> bool:
        return (
            self.phenotypes is not None
            and self.phenotypes[plate] is not None
        )

    def has_phenotype_on_any_plate(self, phenotype: Phenotypes) -> bool:
        return (
            self.phenotypes is not None
            and any(
                phenotype in plate
                for plate in _plate_mappings(self.phenotypes)
                if plate is not None
            )
        )

    def has_phenotype(
        self,
        phenotype: str | Phenotype,
    ) -> bool:
        if isinstance(phenotype, str):
            try:
                phenotype = infer_phenotype_from_name(phenotype)
            except ValueError:
                return False

        if isinstance(phenotype, Phenotypes):
            return self.has_phenotype_on_any_plate(phenotype)
        elif (
            isinstance(phenotype, CurvePhaseMetaPhenotypes)
            and self.vector_meta_phenotypes is not None
        ):
            return any(
                phenotype in plate for plate in
                _plate_mappings(self.vector_meta_phenotypes)
                if plate is not None
            )
        return False

    def has_normalized_phenotype(self, phenotype: Phenotype) -> bool:
        return (
            self.normalized_phenotypes is not None
            and all(
                True if p is None else phenotype in p
                for p in _plate_mappings(self.normalized_phenotypes)
            )
        )

    def has_normalized_data(self) -> bool:
        return (
            isinstance(self.normalized_phenotypes, np.ndarray)
            and not all(
                plate is None
                or all(plate[phenotype].size == 0 for phenotype in plate)
                for plate in _plate_mappings(self.normalized_phenotypes)
            )
            and self.normalized_phenotypes.size > 0
        )

    def has_phenotype_filter(self) -> bool:
        return (
            self.phenotype_filter is not None
            and self.phenotypes is not None
            and len(self.phenotypes) == len(self.phenotype_filter)
        )

    def has_any_colony_removed_from_plate(self, plate: int) -> bool:
        if self.phenotype_filter is None:
            return False
        filters = _plate_mapping(self.phenotype_filter[plate])
        return filters is not None and any(mask.any() for mask in filters.values())

    def has_any_colony_removed(self) -> bool:
        return (
            self.phenotype_filter is not None
            and any(
                self.has_any_colony_removed_from_plate(i)
                for i in range(self.phenotype_filter.shape[0])
            )
        )

    def has_smooth_growth_data(self) -> bool:
        if (
            self.smooth_growth_data is None
            or len(self.smooth_growth_data) != len(self.raw_growth_data)
        ):
            return False

        return all(
            (None if a is None else a.shape)
            == (None if b is None else b.shape)
            for a, b in zip(
                self.raw_growth_data,
                self.smooth_growth_data,
            )
        )

    def get_phenotype(
        self,
        settings: PhenotyperSettings,
        phenotype: Phenotype,
        filtered: bool = True,
        norm_state: NormState = NormState.Absolute,
        reference_values: Optional[tuple[float | None, ...]] = None,
        **kwargs: object,
    ) -> Sequence[FilterArray | np.ndarray | None]:
        """Getting phenotype data

        Args:
            phenotype:
                The phenotype, either a `.growth_phenotypes.Phenotypes`
                or a `.phases.features.CurvePhaseMetaPhenotypes`
            filtered:
                Optional, if the curve-markings should be present or not on
                the returned object. Defaults to including curve markings.
            norm_state:
                Optional, the type of data-state to return.
                If `NormState.NormalizedAbsoluteNonBatched`, then
                `reference_values` must be supplied.
            reference_values:
                Optional, tuple of the means of all comparable plates-medians
                of their reference positions.
                One value per plate in the current project.

        Returns:
            List of plate-wise phenotype data. Depending on the `filtered`
            argument this is either `FilterArray` that behave similar to
            `numpy.ma.masked_array` or pure `numpy.ndarray`s for non-filtered
            data.

        See Also:
            Phenotyper.get_reference_median:
                Produces reference values for plates.
        """
        if not self.has_phenotype(phenotype):
            raise ValueError(
                "'{0}' has not been extracted, please re-run 'extract_phenotypes()' to include it.".format(  # noqa: E501
                    phenotype.name,
                ),
            )

        if 'normalized' in kwargs:
            _logger.warning(
                "Deprecation warning: Use phenotyper.NormState enums instead",
            )
            norm_state = (
                NormState.NormalizedRelative if kwargs['normalized']
                else NormState.Absolute
            )

        if not PhenotypeDataType.Trusted(phenotype):
            _logger.warning(
                "The phenotype '{0}' has not been fully tested and verified!".format(  # noqa: E501
                    phenotype.name,
                ),
            )

        self.init_remove_filter_and_undo_actions(settings)

        if norm_state is NormState.NormalizedRelative:
            return self._get_norm_phenotype(phenotype, filtered)

        elif norm_state is NormState.Absolute:
            return self._get_abs_phenotype(phenotype, filtered)

        else:
            normed_plates = self._get_norm_phenotype(phenotype, filtered)
            if norm_state is NormState.NormalizedAbsoluteBatched:
                reference_values = self.get_reference_median(
                    settings,
                    phenotype,
                )
            if reference_values is None:
                _logger.error(
                    f"Can't produce {norm_state.name} values for {phenotype.name} without supplied reference values",  # noqa: E501
                )
                return [None for _ in normed_plates]
            return tuple(
                (
                    None if ref_val is None or plate is None
                    else ref_val * np.power(2, plate.masked() if isinstance(plate, FilterArray) else plate)
                )
                for ref_val, plate in zip(reference_values, normed_plates)
            )

    def _get_phenotype_data(self, phenotype: Phenotype) -> list[np.ndarray | None]:
        if (
            isinstance(phenotype, CurvePhaseMetaPhenotypes)
            and self.vector_meta_phenotypes is not None
        ):
            return [
                None if p is None else p[phenotype]
                for p in _plate_mappings(self.vector_meta_phenotypes)
            ]
        return [None for _ in self.enumerate_plates]

    def _restructure_growth_phenotype(self, phenotype: Phenotypes) -> list[np.ndarray | None]:
        def _plate_type_converter_vector(plate: np.ndarray) -> np.ndarray:
            out = plate.copy()
            if out.dtype == np.floating and out.shape[-1] == 1:
                return out.reshape(out.shape[:2])

            return out

        def _plate_type_converter_scalar(plate: np.ndarray) -> np.ndarray:
            dtype = type(plate[0, 0])
            out = np.zeros(plate.shape, dtype=dtype)

            if issubclass(type(out.dtype), np.floating):
                out *= np.nan

            out[...] = plate
            return out

        def _plate_type_converter(plate: np.ndarray) -> np.ndarray:
            if plate.ndim == 3:
                return _plate_type_converter_vector(plate)
            else:
                return _plate_type_converter_scalar(plate)

        if self.phenotypes is None:
            return [None for _ in self.enumerate_plates]
        return [
            None if (
                plate_arr is None
                or phenotype not in plate_arr
                or plate_arr[phenotype].size == 0
            ) else _plate_type_converter(plate_arr[phenotype])
            for plate_arr in _plate_mappings(self.phenotypes)
        ]

    @overload
    def _get_abs_phenotype(
        self,
        phenotype: Phenotype,
        filtered: Literal[False],
    ) -> list[np.ndarray | None]: ...

    @overload
    def _get_abs_phenotype(
        self,
        phenotype: Phenotype,
        filtered: bool,
    ) -> Sequence[FilterArray | np.ndarray | None]: ...

    def _get_abs_phenotype(
        self, phenotype: Phenotype, filtered: bool
    ) -> Sequence[FilterArray | np.ndarray | None]:

        if isinstance(phenotype, Phenotypes):
            data = self._restructure_growth_phenotype(phenotype)
        else:
            data = self._get_phenotype_data(phenotype)

        return self._filter_plates(data, phenotype) if filtered else data

    def _filter_plates(
        self,
        data: Sequence[np.ndarray | None],
        phenotype: Phenotype,
    ) -> list[FilterArray | None]:
        result = []
        for index, values in enumerate(data):
            if values is None:
                result.append(None)
                continue
            filters = self.require_plate_filter(index)
            mask = filters.get(phenotype)
            result.append(None if mask is None else FilterArray(values, mask))
        return result

    def _get_norm_phenotype(
        self, phenotype: Phenotype, filtered: bool
    ) -> Sequence[FilterArray | np.ndarray | None]:
        if self.normalized_phenotypes is None:
            _logger.warning("No phenotypes have been normalized")
            return [None for _ in self.enumerate_plates]
        if not self.has_normalized_phenotype(phenotype):
            _logger.warning(f"Phenotype {phenotype} not included in normalized phenotypes")
            return [None for _ in self.enumerate_plates]

        data = [
            None if plate is None else plate[phenotype]
            for plate in _plate_mappings(self.normalized_phenotypes)
        ]
        return self._filter_plates(data, phenotype) if filtered else data

    def get_reference_median(
        self,
        settings: PhenotyperSettings,
        phenotype: Phenotype,
    ) -> tuple[float | None, ...]:
        """ Getting reference position medians per plate."""
        plates = self.get_phenotype(
            settings,
            phenotype,
            filtered=False,
        )
        return tuple(
            np.ma.median(np.ma.masked_invalid(
                get_reference_positions([plate], [offset]),
            )) if plate is not None else None
            for plate, offset in
            zip(plates, self.reference_offsets())
        )

    def wipe_extracted_phenotypes(self, keep_filter: bool = False) -> None:
        """ This clears all extracted phenotypes but keeps the log2_curve data

        Args:
            keep_filter: Optional, if the markings of curves should be kept,
                default is to not keep them
        """
        if self.phenotypes is not None:
            _logger.info("Removing previous phenotypes")
        self.phenotypes = None

        if self.vector_phenotypes is not None:
            _logger.info("Removing previous vector phenotypes")
        self.vector_phenotypes = None

        if self.vector_meta_phenotypes is not None:
            _logger.info("Removing previous vector meta phenotypes")
        self.vector_meta_phenotypes = None

        if keep_filter:
            _logger.warning(
                "Keeping the filter may cause inconsistencies with what curves are marked as bad."  # noqa: E501
                " Use with care, and consider running the `infer_filter` method."  # noqa: E501
            )
        if not keep_filter:
            if self.phenotype_filter is not None:
                _logger.info("Removing previous remove filter")
            self.phenotype_filter = None

            if self.phenotype_filter_undo is not None:
                _logger.info("Removing filter undo history")
            self.phenotype_filter_undo = None

    def init_remove_filter_and_undo_actions(self, settings: PhenotyperSettings) -> None:
        if self.phenotypes is None:
            self.phenotype_filter = None
            self.phenotype_filter_undo = None
            return

        if not self.has_phenotype_filter():
            _logger.warning(
                "Filter doesn't match number of plates. Rewriting...",
            )
            self.phenotype_filter = np.array(
                [{} for _ in self.phenotypes],
                dtype=object,
            )
            self.phenotype_filter_undo = tuple(
                deque() for _ in self.phenotypes
            )

        elif not self.has_phenotype_filter_undo():
            _logger.warning(
                "Undo doesn't match number of plates. Rewriting...",
            )
            self.phenotype_filter_undo = tuple(
                deque() for _ in self.phenotypes
            )

        if (
            self.has_phenotype(Phenotypes.Monotonicity)
            and self.has_phenotype(Phenotypes.ExperimentPopulationDoublings)
        ):
            growth_filter = [
                (
                    (
                        plate[Phenotypes.Monotonicity]
                        < settings.no_growth_monotonicity_threshold
                    )
                    | (
                        np.isfinite(plate[Phenotypes.Monotonicity])
                        == np.False_
                    )
                )
                & (
                    (
                        plate[Phenotypes.ExperimentPopulationDoublings]
                        < settings.no_growth_pop_doublings_threshold
                    )
                    | (
                        np.isfinite(
                            plate[Phenotypes.ExperimentPopulationDoublings],
                        )
                        == np.False_
                    )
                )
                for plate in self.phenotypes
            ]
        elif self.has_phenotype(Phenotypes.Monotonicity):
            growth_filter = [
                (
                    (
                        plate[Phenotypes.Monotonicity]
                        < settings.no_growth_monotonicity_threshold
                    )
                    | (
                        np.isfinite(plate[Phenotypes.Monotonicity])
                        == np.False_
                    )
                )
                for plate in self.phenotypes
            ]
        elif self.has_phenotype(Phenotypes.ExperimentPopulationDoublings):
            growth_filter = [
                (
                    (
                        plate[Phenotypes.ExperimentPopulationDoublings]
                        < settings.no_growth_pop_doublings_threshold
                    )
                    | (
                        np.isfinite(
                            plate[Phenotypes.ExperimentPopulationDoublings],
                        )
                        == np.False_
                    )
                )
                for plate in self.phenotypes
            ]
        else:
            growth_filter = [np.array([], dtype=int) for _ in self.phenotypes]

        for phenotype in settings.inclusion():
            if not self.has_phenotype(phenotype):
                continue

            phenotype_data = self._get_abs_phenotype(phenotype, False)

            for plate_index in range(self.phenotypes.shape[0]):
                plate_data = phenotype_data[plate_index]
                if plate_data is None:
                    continue

                filters = self.require_plate_filter(plate_index)
                if phenotype not in filters:
                    self._init_plate_filter(
                        plate_index,
                        phenotype,
                        plate_data,
                        growth_filter[plate_index],
                    )

                elif (
                    filters[phenotype].shape
                    != plate_data.shape
                ):
                    _logger.warning(
                        "The phenotype filter doesn't match plate {0} shape!".format(  # noqa: E501
                            plate_index + 1,
                        )
                    )
                    self._init_plate_filter(
                        plate_index,
                        phenotype,
                        plate_data,
                        growth_filter[plate_index],
                    )

    def require_plate_filter(self, plate_index: int) -> PlatePhenotypes:
        if self.phenotype_filter is None:
            raise ValueError("Phenotype filter has not been initialized")
        plate = _plate_mapping(self.phenotype_filter[plate_index])
        if plate is None:
            raise ValueError(f"No phenotype filter for plate {plate_index}")
        return plate

    def _init_plate_filter(
        self,
        plate_index: int,
        phenotype: Phenotype,
        phenotype_data: np.ndarray | None,
        growth_filter: np.ndarray,
    ) -> None:
        filters = self.require_plate_filter(plate_index)
        filters[phenotype] = np.zeros(
            self.raw_growth_data[plate_index].shape[:2],
            dtype=np.int8,
        )
        if phenotype_data is not None:
            filters[phenotype][
                np.where(np.isfinite(phenotype_data) == False)  # noqa: E712
            ] = Filter.UndecidedProblem.value

            filters[phenotype][
                growth_filter
            ] = Filter.NoGrowth.value

        if self.phenotype_filter_undo is not None and self.phenotype_filter_undo[plate_index]:
            _logger.warning(
                "Undo cleared for plate {0} because of rewriting, better solution not yet implemented.".format(  # noqa: E501
                    plate_index + 1,
                ),
            )
