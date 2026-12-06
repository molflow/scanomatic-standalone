"""
Part of the analysis work-flow that holds the grid-cell object (A tile in a
grid-array with a potential blob at the center).
"""
from __future__ import annotations

import os
from collections.abc import Sequence

import numpy as np

import scanomatic.image_analysis.grid_cell_extra as grid_cell_extra
from scanomatic.generics.maths import mid50_mean as iqr_mean
from scanomatic.io.logger import get_logger
from scanomatic.io.paths import Paths
from scanomatic.models.analysis_model import COMPARTMENTS, VALUES, AnalysisFeatures
from scanomatic.models.factories.analysis_factories import AnalysisFeaturesFactory

CellFeatures = dict[COMPARTMENTS, AnalysisFeatures[grid_cell_extra.CellMeasurements]]


class GridCell:
    MAX_THRESHOLD = 4200
    MIN_THRESHOLD = 0
    _logger = get_logger("Grid Cell")

    def __init__(
        self,
        identifier: Sequence[Sequence[int | str | None] | str | int],
        polynomial_coeffs: Sequence[float] | np.ndarray | None,
        save_extra_data: bool = False,
    ) -> None:

        self._identifier = identifier
        coords = identifier[-1]
        if not isinstance(coords, Sequence) or len(coords) != 2:
            raise ValueError("Grid cell identifier must end in a row and column")
        row, column = coords
        if not isinstance(row, int) or not isinstance(column, int):
            raise ValueError("Grid cell coordinates must be integers")
        self.position = row, column
        self.save_extra_data = save_extra_data
        self._polynomial_coeffs = polynomial_coeffs
        self._adjustment_warning = False
        self.xy1 = []
        self.xy2 = []
        self.source: np.ndarray | None = None
        self.ready = False
        self._previous_image = None
        self.image_index = -1
        compartments: CellFeatures = {}
        self.features = AnalysisFeaturesFactory.create(
            index=tuple(self.position),
            data=compartments,
        )
        self._analysis_items: dict[COMPARTMENTS, grid_cell_extra.CellItem] = {}

    @property
    def _source_image(self) -> np.ndarray:
        if self.source is None:
            raise ValueError("Grid cell has no source image")
        return self.source

    @property
    def blob(self) -> grid_cell_extra.Blob:
        item = self._analysis_items.get(COMPARTMENTS.Blob)
        if not isinstance(item, grid_cell_extra.Blob):
            raise ValueError("Blob analysis has not been attached")
        return item

    @property
    def background(self) -> grid_cell_extra.Background:
        item = self._analysis_items.get(COMPARTMENTS.Background)
        if not isinstance(item, grid_cell_extra.Background):
            raise ValueError("Background analysis has not been attached")
        return item

    def __str__(self) -> str:
        text = "< {0}".format(self._identifier)
        if self.source is None:
            text += " No image set"
        else:
            text += " Image size: {0}".format(self.source.shape)

        text += " Layers: {0} >".format(list(self._analysis_items.keys()))

        return text

    def __repr__(self) -> str:
        return self.__str__()

    def set_grid_coordinates(self, grid_cell_corners: np.ndarray) -> None:
        """Set grid coordinates, flipping vertical (rows) axis so that the
        coordinate system is defined as right-handed x-y, not the native image
        left-handed y-x, with y reaching down."""

        flipped_long_axis_position = (
            grid_cell_corners.shape[2] - self.position[0] - 1)
        self.xy1 = grid_cell_corners[
            :,
            0,
            flipped_long_axis_position,
            self.position[1]
        ].astype(int)
        self.xy2 = grid_cell_corners[
            :,
            1,
            flipped_long_axis_position,
            self.position[1]
        ].astype(int)

    def set_new_data_source_space(
        self,
        space: VALUES = VALUES.Cell_Estimates,
        bg_sub_source: np.ndarray | None = None,
        polynomial_coeffs: Sequence[float] | np.ndarray | None = None,
    ) -> None:
        if space is VALUES.Cell_Estimates:
            source = self._source_image
            if bg_sub_source is not None:
                feature_array = source[np.where(bg_sub_source)]
                # bg_sub = tmean(
                #   feature_array,
                #   mquantiles(feature_array, prob=[0.25, 0.75]),
                # )
                bg_sub = iqr_mean(feature_array)
                if not np.isfinite(bg_sub):
                    bg_sub = np.mean(feature_array)
                    GridCell._logger.warning(
                        "{0} caused background mean ({1}) due to inf".format(
                            self._identifier,
                            bg_sub,
                        ),
                    )
                source = bg_sub - source

            source[source < self.MIN_THRESHOLD] = self.MIN_THRESHOLD

            if polynomial_coeffs is not None:
                source = np.polyval(polynomial_coeffs, source)
            self.source = source

            self._set_max_value_filter()

        self.push_source_data_to_cell_items()

    def _set_max_value_filter(self) -> None:

        max_detect_filter = self._source_image > self.MAX_THRESHOLD

        if self._adjustment_warning != max_detect_filter.any():
            self._adjustment_warning = not self._adjustment_warning
            if self._adjustment_warning:
                self._logger.warning(
                    "{0} got {1} pixel-values overshooting {2}.".format(
                        self._identifier, max_detect_filter.sum(),
                        self.MAX_THRESHOLD
                    ) +
                    " Further warnings for this colony suppressed."
                )
            else:
                self._logger.info(
                    "{0} no longer have pixels that reach {1} depth.".format(
                        self._identifier,
                        self.MAX_THRESHOLD,
                    ),
                )

    def push_source_data_to_cell_items(self) -> None:
        for item in self._analysis_items.values():
            item.grid_array = self._source_image

    def __getitem__(self, compartment: COMPARTMENTS) -> grid_cell_extra.CellItem:
        return self._analysis_items[compartment]

    def get_item(self, item_name: COMPARTMENTS) -> grid_cell_extra.CellItem | None:
        return self._analysis_items.get(item_name)

    def analyse(self, detect: bool = True, remember_filter: bool = True) -> None:
        """get_analysis iterates through all possible cell items
        and runs their detect and do_analysis if they are attached.

        The cell items' features dictionaries are put inside a
        dictionary with the items' names as keys.

        If cell item is not attached, a None is put in the
        dictionary to avoid key errors..
        """
        background = self.background

        if detect:
            self.detect(remember_filter=remember_filter)

        if background.filter_array.sum() == 0:
            self.clear_features()
        else:
            self._analyse()

    def get_save_data_path(self, base_path: str | None) -> str:
        if base_path is None:
            base_path = Paths().log

        plate = self._identifier[0]
        if isinstance(plate, Sequence) and not isinstance(plate, str):
            plate = plate[1]
        else:
            plate = self._identifier[1]
        return os.path.join(
            base_path,
            "grid_cell_{0}_{1}_{2}".format(
                self.image_index,
                plate,
                "_".join(map(str, self.position[::-1])),
            ),
        )

    def save_data_image(self, suffix: str = "", base_path: str | None = None) -> None:
        base_path = self.get_save_data_path(base_path)
        np.save(base_path + suffix + ".image.npy", self._source_image)

    def save_data_detections(self, base_path: str | None = None) -> None:
        base_path = self.get_save_data_path(base_path)
        blob = self.blob
        background = self.background

        np.save(base_path + ".background.filter.npy", background.filter_array)
        np.save(base_path + ".image.cells.npy", background.grid_array)
        np.save(base_path + ".blob.filter.npy", blob.filter_array)
        np.save(base_path + ".blob.trash.current.npy", np.asarray(blob.trash_array))
        np.save(base_path + ".blob.trash.old.npy", np.asarray(blob.old_trash))

    def clear_features(self) -> None:
        for item in self._analysis_items.values():
            if item:
                item.features.populated_data.clear()

    def _analyse(self) -> None:

        background = self.background

        self.set_new_data_source_space(
            space=VALUES.Cell_Estimates,
            bg_sub_source=background.filter_array,
            polynomial_coeffs=self._polynomial_coeffs
        )

        for item in self._analysis_items.values():
            if item:
                item.set_data_source(self._source_image)
                item.do_analysis()

    def detect(self, remember_filter: bool = True) -> None:
        blob = self.blob
        background = self.background

        blob.detect(remember_filter=remember_filter)
        background.detect()

    def attach_analysis(
        self,
        blob: bool = True,
        background: bool = True,
        cell: bool = True,
        blob_detect: grid_cell_extra.BlobDetectionTypes = grid_cell_extra.BlobDetectionTypes.DEFAULT,
        run_detect: bool = False,
        center: tuple[float, float] | None = None,
        radius: float | None = None,
    ) -> None:
        """attach_analysis connects the analysis modules to the Grid_Cell.

        Function has three optional boolean arguments:

        @blob           Attaches blob item (default)

        @background     Attaches background item (default)
                        Only possible if blob is attached

        @cell           Attaches cell item (default)

        @use_fallback_detection         Causes simple thresholding instead
                        of more sophisticated detection (default False)

        @run_detect     Causes the initiation to run detection

        @center         A manually set blob centrum (if set
                        radius must be set as well)
                        (if not supplied, blob will be detected
                        automatically)

       @radius          A manually set blob radus (if set
                        center must be set as well)
                        (if not supplied, blob will be detected
                        automatically)"""

        if cell:
            item = grid_cell_extra.Cell(
                (self._identifier, COMPARTMENTS.Total),
                self._source_image,
                run_detect=run_detect,
            )
            self.features.populated_data[COMPARTMENTS.Total] = item.features
            self._analysis_items[COMPARTMENTS.Total] = item

        if blob:
            item = grid_cell_extra.Blob(
                (self._identifier, COMPARTMENTS.Blob),
                self._source_image,
                blob_detect=blob_detect,
                run_detect=run_detect,
                center=center,
                radius=radius
            )

            self.features.populated_data[COMPARTMENTS.Blob] = item.features
            self._analysis_items[COMPARTMENTS.Blob] = item

        if background and COMPARTMENTS.Blob in self._analysis_items:

            item = grid_cell_extra.Background(
                (self._identifier, COMPARTMENTS.Background),
                self._source_image,
                self.blob,
                run_detect=run_detect,
            )
            self.features.populated_data[COMPARTMENTS.Background] = item.features
            self._analysis_items[COMPARTMENTS.Background] = item

        self.features.shape = (len(self.features.populated_data), )
        self.set_ready_state()

    def set_ready_state(self) -> None:
        self.ready = any(self._analysis_items.values())
