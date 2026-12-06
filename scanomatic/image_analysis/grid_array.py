from __future__ import annotations

import os
from collections.abc import Sequence
from threading import Semaphore
from typing import Protocol

import numpy as np

import scanomatic.io.paths as paths
from scanomatic.image_analysis.grayscale import get_grayscale
from scanomatic.io.logger import get_logger
from scanomatic.io.pickler import safe_load
from scanomatic.models.analysis_model import (
    IMAGE_ROTATIONS,
    AnalysisFeatures,
    AnalysisModel,
)
from scanomatic.models.compile_project_model import CompileImageAnalysisModel
from scanomatic.models.factories.analysis_factories import AnalysisFeaturesFactory

from . import grid, image_basics
from .grid_cell import CellFeatures, GridCell


class InvalidGridException(Exception):
    pass


def _analyse_grid_cell(
    grid_cell: GridCell,
    im: np.ndarray,
    transpose_polynomial: image_basics.Image_Transpose | None,
    image_index: int,
    semaphore: Semaphore | None = None,
    analysis_job_model: AnalysisModel | None = None,
) -> None:
    save_extra_data = grid_cell.save_extra_data
    source = _get_image_slice(im, grid_cell)
    grid_cell.source = (
        source.astype(np.float64) if source is not None else None
    )
    if grid_cell.source is None:
        GridArray._LOGGER.error(
            "Tried to analyse grid cell that doesn't have any area",
        )
        if semaphore is not None:
            semaphore.release()
        return

    grid_cell.image_index = image_index

    if save_extra_data:
        grid_cell.save_data_image(
            suffix=".raw",
            base_path=analysis_job_model.output_directory
            if analysis_job_model else None,
        )

    if transpose_polynomial is not None:
        _set_image_transposition(grid_cell, transpose_polynomial)

    if save_extra_data:
        grid_cell.save_data_image(
            suffix=".calibrated",
            base_path=analysis_job_model.output_directory
            if analysis_job_model else None,
        )

    if not grid_cell.ready:
        grid_cell.attach_analysis(
            blob=True,
            background=True,
            cell=True,
            run_detect=False,
        )

    # TODO: Deterimine if it is best to remember history or not!
    grid_cell.analyse(remember_filter=True)

    if save_extra_data:
        grid_cell.save_data_detections(
            base_path=analysis_job_model.output_directory
            if analysis_job_model else None,
        )

    if semaphore is not None:
        semaphore.release()


def _set_image_transposition(
    grid_cell: GridCell, transpose_polynomial: image_basics.Image_Transpose
) -> None:
    source = grid_cell.source
    if source is None:
        raise ValueError("Cannot transpose a grid cell before loading the image")
    source[...] = transpose_polynomial(source)


class CellBounds(Protocol):
    @property
    def xy1(self) -> Sequence[int] | np.ndarray | None: ...

    @property
    def xy2(self) -> Sequence[int] | np.ndarray | None: ...


def _get_image_slice(im: np.ndarray | None, grid_cell: CellBounds | None) -> np.ndarray | None:
    if not grid_cell or im is None:
        return None

    xy1 = grid_cell.xy1
    xy2 = grid_cell.xy2

    if xy1 is not None and len(xy1) == 2 and xy2 is not None and len(xy2) == 2:
        return im[xy1[0]: xy2[0], xy1[1]: xy2[1]].copy()
    return None


def _create_grid_array_identifier(
    identifier: int | Sequence[int | str | None],
) -> list[int | str | None]:
    no_image_reference = "unknown image"
    if isinstance(identifier, int):
        return [no_image_reference, identifier]
    elif len(identifier) == 1:
        return [no_image_reference, identifier[0]]
    return [identifier[0], identifier[1]]


def _get_grid_to_im_axis_mapping(pm: Sequence[int], im: np.ndarray) -> tuple[int, int]:
    pm_max_pos = int(max(pm) == pm[1])
    im_max_pos = int(max(im.shape) == im.shape[1])

    if pm_max_pos == im_max_pos:
        return (0, 1)
    else:
        return (1, 0)


class GridCellSizes:
    _LOGGER = get_logger("Grid Cell Sizes")
    _APPROXIMATE_GRID_CELL_SIZES = {
        (8, 12): (212, 212),
        (16, 24): (106, 106),
        (32, 48): (53.64928854, 52.69155633),
        (64, 96): (40.23696640, 39.5186672475),
    }

    @staticmethod
    def get(item: tuple[int, int]) -> tuple[float, float] | None:
        if not isinstance(item, tuple):
            GridCellSizes._LOGGER.error(
                "Grid formats can only be tuples {0}".format(type(item)),
            )
            return None

        approximate_size = None

        for rotation in IMAGE_ROTATIONS:
            if rotation is IMAGE_ROTATIONS.Unknown:
                continue
            elif item in GridCellSizes._APPROXIMATE_GRID_CELL_SIZES:
                approximate_size = (
                    GridCellSizes._APPROXIMATE_GRID_CELL_SIZES[item]
                )
                if rotation is IMAGE_ROTATIONS.Portrait:
                    approximate_size = (approximate_size[1], approximate_size[0])
                break
            else:
                item = item[1], item[0]

        if not approximate_size:
            GridCellSizes._LOGGER.warning(
                "Unknown pinning format {0}".format(item),
            )

        return approximate_size


class GridArray:
    _LOGGER = get_logger("Grid Array")

    def __init__(
        self,
        image_identifier: int | Sequence[int | str | None],
        pinning: tuple[int, int],
        analysis_model: AnalysisModel,
    ) -> None:
        self._paths = paths.Paths()
        self._identifier = _create_grid_array_identifier(image_identifier)
        self._analysis_model = analysis_model
        self._pinning_matrix = pinning

        self._guess_grid_cell_size = None
        self._grid_cell_size = None
        self._grid_cells: dict[tuple[int, int], GridCell] = {}
        self._grid = None
        self._valid_grid = False
        self._grid_cell_corners = None

        cells: set[AnalysisFeatures[CellFeatures]] = set()
        self._features = AnalysisFeaturesFactory.create(
            index=self._identifier[-1],
            shape=tuple(pinning),
            data=cells,
        )
        self._first_analysis = True

    def __getitem__(self, item: tuple[int, int]) -> GridCell:
        return self._grid_cells[item]

    @property
    def valid_grid(self) -> bool:
        return self._valid_grid and self._grid is not None

    @property
    def features(self) -> AnalysisFeatures[set[AnalysisFeatures[CellFeatures]]]:
        return self._features

    @property
    def grid_cell_size(self) -> list[int] | None:
        return self._grid_cell_size

    @property
    def grid(self) -> list[list[list[float]]]:
        """Return grid as list with direction of the first (not zeroth)
        axis flipped to make offsetting more logical from user perspective.
        """
        if self._grid is None:
            raise InvalidGridException("Grid coordinates are unavailable before gridding")
        return self._grid[:, ::-1, :].tolist()

    @property
    def grid_shape(self) -> tuple[int, ...]:
        if self._grid is None:
            raise InvalidGridException("Grid shape is unavailable before gridding")
        return self._grid.shape[1:]

    @property
    def index(self) -> int | None:
        number = self._identifier[-1]
        if isinstance(number, str):
            raise ValueError(f"Expected a numeric plate index, got {number!r}")
        return number

    @property
    def _plate_number(self) -> int | str:
        return self.index + 1 if self.index is not None else "unknown"

    @property
    def image_index(self) -> str | int | None:
        return self._identifier[0]

    @image_index.setter
    def image_index(self, value: int) -> None:
        self._identifier[0] = value

    @property
    def has_grid(self) -> bool:
        return self._grid is not None

    def set_grid(
        self,
        im: np.ndarray,
        analysis_directory: str | None = None,
        offset: Sequence[int] | None = None,
        grid: str | None = None,
    ) -> bool:
        self._LOGGER.info(
            "Setting manual re-gridding for plate "
            "{0} using offset {1} on reference grid {2}".format(
                self._plate_number,
                offset,
                grid,
            ),
        )

        if not offset or grid is None:
            return self.detect_grid(
                im,
                analysis_directory=analysis_directory,
                grid_correction=offset,
                )

        try:
            reference_grid: np.ndarray = np.load(
                safe_load(grid),
                allow_pickle=True,
            )
        except IOError:
            self._LOGGER.error("No grid file named '{0}'".format(grid))
            self._LOGGER.info("Invoking grid detection instead")
            return self.detect_grid(
                im,
                analysis_directory=analysis_directory,
                grid_correction=offset,
            )

        self._init_grid_cells(
            _get_grid_to_im_axis_mapping(self._pinning_matrix, im),
        )

        spacings = (
            (reference_grid[0, 1:] - reference_grid[0, :-1]).ravel().mean(),
            (reference_grid[1, :, 1:] - reference_grid[1, :, :-1]).ravel().mean(),
        )

        if offset and not all(offs == 0 for offs in offset):

            # The direction of the first (not zeroth) axis is flipped to make
            # offsetting more logical from user perspective.
            # This inversion must be matched by equal inversion in detect_grid

            offs = offset[0] * -1
            delta = spacings[0]
            if offs > 0:

                reference_grid[0, :-offs] = reference_grid[0, offs:]
                for idx in range(-offs, 0):
                    reference_grid[0, idx] = reference_grid[0, idx - 1] + delta

            elif offs < 0:

                reference_grid[0, -offs:] = reference_grid[0, :offs]
                for idx in range(-offs)[::-1]:
                    reference_grid[0, idx] = reference_grid[0, idx + 1] - delta

            offs = offset[1]
            delta = spacings[1]
            if offs > 0:

                reference_grid[1, :, :-offs] = reference_grid[1, :, offs:]
                for idx in range(-offs, 0):
                    reference_grid[1, :, idx] = reference_grid[1, :, idx - 1] + delta

            elif offs < 0:

                reference_grid[1, :, -offs:] = reference_grid[1, :, :offs]
                for idx in range(-offs)[::-1]:
                    reference_grid[1, :, idx] = reference_grid[1, :, idx + 1] - delta

        self._grid = reference_grid

        if not self._is_valid_grid_shape():

            raise InvalidGridException(
                "Grid shape {0} missmatch with pinning matrix {1}".format(
                    self._grid.shape,
                    self._pinning_matrix,
                ),
            )

        self._grid_cell_size = [int(round(x)) for x in spacings]
        self._set_grid_cell_corners()
        self._update_grid_cells()

        if analysis_directory is not None:

            np.save(
                os.path.join(
                    analysis_directory,
                    self._paths.grid_pattern.format(self._plate_number),
                ),
                self._grid)

            np.save(
                os.path.join(
                    analysis_directory,
                    self._paths.grid_size_pattern.format(self._plate_number),
                ),
                self._grid_cell_size)
        return True

    def detect_grid(
        self,
        im: np.ndarray,
        analysis_directory: str | None = None,
        grid_correction: Sequence[int] | None = None,
    ) -> bool:

        self._LOGGER.info(
            "Detecting grid on plate {0} using grid correction {1}".format(
                self._plate_number,
                grid_correction,
            ),
        )

        # The direction of the first (not zeroth) axis is flipped to make
        # offsetting more logical from user perspective.
        # This inversion must be matched by equal inversion in set_grid

        if grid_correction:
            grid_correction = list(grid_correction)
            grid_correction[0] *= -1

        self._init_grid_cells(
            _get_grid_to_im_axis_mapping(self._pinning_matrix, im),
        )

        spacings = self._calculate_grid_and_get_spacings(
            im,
            grid_correction=grid_correction,
        )

        if (
            self._grid is None
            or not self._valid_grid
            or spacings is None
            or np.isnan(spacings).any()
        ):
            if self._analysis_model.output_directory:
                error_file = os.path.join(
                    self._analysis_model.output_directory,
                    self._paths.experiment_grid_error_image.format(self.index),
                )
                np.save(error_file, im)

            self._LOGGER.warning(
                "Failed to detect grid on plate {0}".format(self._plate_number),
            )

            return False

        if not self._is_valid_grid_shape():

            raise InvalidGridException(
                "Grid shape {0} missmatch with pinning matrix {1}".format(
                    self._grid.shape,
                    self._pinning_matrix,
                ),
            )

        self._grid_cell_size = [int(round(x)) for x in spacings]
        self._set_grid_cell_corners()
        self._update_grid_cells()

        if analysis_directory is not None:

            np.save(
                os.path.join(
                    analysis_directory,
                    self._paths.grid_pattern.format(self._plate_number)),
                self._grid)

            np.save(
                os.path.join(
                    analysis_directory,
                    self._paths.grid_size_pattern.format(self._plate_number)),
                self._grid_cell_size)

        return True

    def _calculate_grid_and_get_spacings(
        self, im: np.ndarray, grid_correction: Sequence[int] | None = None
    ) -> tuple[float, float] | None:

        validate_parameters = False
        expected_spacings = self._guess_grid_cell_size
        expected_center = (im.shape[0] / 2.0, im.shape[1] / 2.0)

        draft_grid, _, _, _, spacings, adjusted_values = grid.get_grid(
            im,
            expected_spacing=expected_spacings,
            expected_center=expected_center,
            validate_parameters=validate_parameters,
            grid_shape=self._pinning_matrix,
            grid_correction=grid_correction,
        )

        if draft_grid is None or spacings is None:
            return None

        dx, dy = spacings

        self._grid, _, self._valid_grid = grid.get_validated_grid(
            im,
            draft_grid,
            dy,
            dx,
            adjusted_values,
        )
        return spacings

    def _is_valid_grid_shape(self) -> bool:

        return self._grid is not None and all((
            g == i for g, i in
            zip(self._grid.shape[1:], self._pinning_matrix)
        ))

    def _set_grid_cell_corners(self) -> None:
        if self._grid is None or self._grid_cell_size is None:
            raise InvalidGridException("Grid and cell size are required to locate cell corners")
        self._grid_cell_corners = np.zeros(
            (2, 2, self._grid.shape[1], self._grid.shape[2]),
        )

        # For all sets lower values boundaries
        self._grid_cell_corners[0, 0, :, :] = (
            self._grid[0] - self._grid_cell_size[0] * 0.5
        )
        self._grid_cell_corners[1, 0, :, :] = (
            self._grid[1] - self._grid_cell_size[1] * 0.5
        )

        # For both dimensions sets higher value boundaries
        self._grid_cell_corners[0, 1, :, :] = (
            self._grid[0] + self._grid_cell_size[0] * 0.5
        )
        self._grid_cell_corners[1, 1, :, :] = (
            self._grid[1] + self._grid_cell_size[1] * 0.5
        )

    def _update_grid_cells(self) -> None:
        if self._grid_cell_corners is None:
            raise InvalidGridException("Grid cell corners are unavailable before gridding")
        for grid_cell in self._grid_cells.values():
            grid_cell.set_grid_coordinates(self._grid_cell_corners)

    def _init_grid_cells(self, dimension_order: tuple[int, int] = (0, 1)) -> None:
        self._pinning_matrix = (
            self._pinning_matrix[dimension_order[0]],
            self._pinning_matrix[dimension_order[1]]
        )
        pinning_matrix = self._pinning_matrix

        self._guess_grid_cell_size = GridCellSizes.get(pinning_matrix)
        self._grid = None
        self._grid_cell_size = None
        self._grid_cells.clear()
        self._features.populated_data.clear()

        focus_position = (
            self._analysis_model.focus_position[0],
            self._analysis_model.focus_position[2],
            self._analysis_model.focus_position[1]
        ) if self._analysis_model.focus_position else None

        for row in range(pinning_matrix[0]):
            for column in range(pinning_matrix[1]):
                cur_position = (self.index, row, column)
                if (
                    not self._analysis_model.suppress_non_focal
                    or focus_position == cur_position
                ):

                    is_focus = focus_position == (
                        cur_position if focus_position else False
                    )
                    grid_cell = GridCell(
                        [self._identifier, (row, column)],
                        self._analysis_model.cell_count_calibration,
                        save_extra_data=is_focus,
                    )
                    self._features.populated_data.add(grid_cell.features)
                    self._grid_cells[grid_cell.position] = grid_cell

    def clear_features(self) -> None:
        for grid_cell in self._grid_cells.values():
            grid_cell.clear_features()

    def analyse(self, im: np.ndarray, image_model: CompileImageAnalysisModel) -> None:
        index = image_model.image.index
        self.image_index = index
        self._LOGGER.info(
            "Processing {0}, index {1}".format(self._identifier, index),
        )

        try:
            transpose_polynomial = image_basics.Image_Transpose(
                sourceValues=image_model.fixture.grayscale.section_values,
                targetValues=get_grayscale(
                    image_model.fixture.grayscale.name,
                ).targets,
            )

        except Exception:
            transpose_polynomial = None

        if self._grid is None:
            if not self.detect_grid(im):
                self.clear_features()
                return

        m = self._analysis_model

        for grid_cell in self._grid_cells.values():
            if grid_cell.save_extra_data:
                self._LOGGER.info(
                    "Starting analysis of extra monitored position {0}".format(
                        grid_cell.position,
                    ),
                )
            _analyse_grid_cell(
                grid_cell,
                im,
                transpose_polynomial,
                index,
                None,
                m,
            )

        self._LOGGER.info("Plate {0} completed".format(self._identifier))
