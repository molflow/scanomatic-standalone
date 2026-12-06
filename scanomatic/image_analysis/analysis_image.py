from __future__ import annotations

import os
from collections.abc import Sequence
from subprocess import call
from threading import Thread
from time import sleep

import numpy as np

from scanomatic.io.first_pass_results import CompilationResults
from scanomatic.io.logger import get_logger
from scanomatic.io.paths import Paths
from scanomatic.models.analysis_model import (
    IMAGE_ROTATIONS,
    AnalysisFeatures,
    AnalysisModel,
)
from scanomatic.models.compile_project_model import CompileImageAnalysisModel
from scanomatic.models.factories.analysis_factories import AnalysisFeaturesFactory
from scanomatic.models.fixture_models import FixturePlateModel

from . import grid_array
from .grayscale import get_grayscale
from .grayscale_detection import is_valid_grayscale
from .image_basics import load_image_to_numpy


def _get_init_features(
    grid_arrays: dict[int, grid_array.GridArray],
) -> AnalysisFeatures[
    tuple[AnalysisFeatures[set[AnalysisFeatures[grid_array.CellFeatures]]] | None, ...]
]:
    def length_needed(keys: Sequence[int]) -> int:

        return max(keys) + 1

    size = length_needed(list(grid_arrays.keys())) if grid_arrays else 0
    return AnalysisFeaturesFactory.create(
        shape=(size,),
        data=tuple(
            grid_arrays[i].features if i in grid_arrays else None for i in
            range(size)
        ),
        index=0,
    )


class ProjectImage:
    def __init__(
        self,
        analysis_model: AnalysisModel,
        first_pass_results: CompilationResults,
    ) -> None:
        """
        :param analysis_model: The model
        :param first_pass_results: The results of project compilation
        """

        self._analysis_model = analysis_model
        self._first_pass_results = first_pass_results

        self._logger = get_logger("Analysis Image")

        self._im_loaded = False
        self.im = None
        self._im_path_as_requested = None

        self._grid_arrays = self._new_grid_arrays
        self._plate_image_inclusion = self.image_inclusions

        self.features = _get_init_features(self._grid_arrays)

    @property
    def active_plates(self) -> int:
        return len(self._grid_arrays)

    def __getitem__(self, key: int) -> grid_array.GridArray:

        return self._grid_arrays[key]

    @property
    def _new_grid_arrays(self) -> dict[int, grid_array.GridArray]:
        grid_arrays = {}

        for index, pinning in enumerate(self._analysis_model.pinning_matrices):

            if pinning and self._plate_is_analysed(index):

                grid_arrays[index] = grid_array.GridArray(
                    index, pinning,
                    self._analysis_model,
                )

            else:

                if pinning:

                    self._logger.info(
                        f"Skipping plate {index} because suppressing non-focal positions",  # noqa: E501
                    )

                else:
                    self._logger.info(
                        f"Plate {index} not analysed because lacks pinning",
                    )

        return grid_arrays

    @property
    def image_inclusions(self) -> dict[int, set[int]]:
        all_images = set(self._first_pass_results.keys())
        highest_index_plus_one = 0 if not all_images else max(all_images) + 1

        instructions = self._analysis_model.plate_image_inclusion
        if instructions is None:
            return {plate: all_images for plate in self._grid_arrays}

        for plate, instruction in enumerate(instructions):
            if instruction and plate not in self._grid_arrays:
                self._logger.warning(f"Image selection refers to absent plate {plate}")

        included = {}
        for plate in self._grid_arrays:
            instruction = instructions[plate] if plate < len(instructions) else None
            if not instruction:
                included[plate] = all_images
                continue

            selected = set()
            try:
                for interval in instruction.split(","):
                    start, end = interval.strip().split("-")
                    selected.update(range(
                        int(start) if start.strip() else 0,
                        int(end) + 1 if end.strip() else highest_index_plus_one,
                    ))
            except ValueError:
                self._logger.error(
                    f"Malformed image selection {instruction!r} for plate {plate}; "
                    "excluding plate from analysis"
                )
                selected.clear()
            included[plate] = selected
        return included

    def _plate_is_analysed(self, index: int) -> bool:
        return (
            not self._analysis_model.suppress_non_focal
            or (self._analysis_model.focus_position is not None
                and index == self._analysis_model.focus_position[0])
        )

    def _get_index_for_gridding(self) -> int:
        if self._analysis_model.grid_images:
            pos = max(self._analysis_model.grid_images)
            if pos >= len(self._first_pass_results):
                pos = self._first_pass_results.last_index
        else:

            pos = self._first_pass_results.last_index

        return pos

    def set_grid(self) -> bool:
        """Sets grids if same index for everyone"""

        if self._analysis_model.plate_image_inclusion is not None:
            # This should be true because it is alright,
            # gridding will be fixed during analysis instead
            return True

        image_model = self._first_pass_results[self._get_index_for_gridding()]

        return self.set_grid_plates(
            list(self._grid_arrays.keys()),
            image_model,
        )

    def set_grid_plates(
        self, plate_indices: Sequence[int], image_model: CompileImageAnalysisModel | None
    ) -> bool:

        if image_model is None:
            self._logger.critical("No image model to grid on")
            return False

        self.load_image(image_model.image.path)

        if self._im_loaded:

            threads = set()

            self._logger.info(
                "Setting grids for plates {0} using image index {1}".format(
                    plate_indices,
                    image_model.image.index,
                ),
            )

            for index in plate_indices:

                plate_models = [
                    plate_model for plate_model in image_model.fixture.plates
                    if plate_model.index == index
                ]
                if plate_models:
                    plate_model = plate_models[0]
                else:
                    self._logger.error(
                        "Expected to find a plate model with index {0}, but only have {1}".format(  # noqa: E501
                            index,
                            [
                                plate_model.index for plate_model in
                                image_model.fixture.plates
                            ],
                        ),
                    )
                    continue

                im = self.get_im_section(plate_model)

                if im is None:
                    self._logger.error(
                        "Plate model {0} could not be used to slice image".format(  # noqa: E501
                            plate_model,
                        )
                    )
                    continue

                if (
                    self._analysis_model.grid_model.gridding_offsets
                    is not None
                    and index < len(
                        self._analysis_model.grid_model.gridding_offsets
                    )
                    and self._analysis_model.grid_model.gridding_offsets[
                        index
                    ]
                ):

                    reference_folder = (
                        self._analysis_model.grid_model.reference_grid_folder
                    )
                    if reference_folder:
                        reference_folder = os.path.join(
                            os.path.dirname(
                                self._analysis_model.output_directory,
                            ),
                            reference_folder,
                        )
                    else:
                        reference_folder = self._analysis_model.output_directory

                    if not self._grid_arrays[index].set_grid(
                        im,
                        analysis_directory=(
                            self._analysis_model.output_directory
                        ),
                        offset=(
                            self._analysis_model.grid_model.gridding_offsets[
                                index
                            ]
                        ),
                        grid=os.path.join(
                            reference_folder,
                            Paths().grid_pattern.format(index + 1),
                        ),
                    ):

                        self._logger.error(
                            "Could not use previous gridding with offset",
                        )

                else:

                    t = Thread(
                        target=self._grid_arrays[index].detect_grid,
                        args=(im,),
                        kwargs={
                            "analysis_directory": (
                                self._analysis_model.output_directory
                            ),
                        },
                    )
                    t.start()
                    threads.add(t)

            while threads:
                threads = set(t for t in threads if t.is_alive())
                sleep(0.01)

            self._logger.info(
                "Producing grid images for plates {0} based on image {1} and compilation '{2}'".format(  # noqa: E501
                    plate_indices,
                    image_model.image.path,
                    self._analysis_model.compilation,
                ),
            )

            call([
                "python",
                "-c",
                "from scanomatic.util.analysis import produce_grid_images;"
                " produce_grid_images('{0}', plates={1}, compilation='{2}')".format(  # noqa: E501
                    self._analysis_model.output_directory,
                    plate_indices,
                    self._analysis_model.compilation,
                ),
            ])
        else:

            self._logger.warning(
                "No gridding done for plates {0} because image not loaded.".format(  # noqa: E501
                    plate_indices,
                ),
            )

        return True

    def load_image(self, path: str) -> None:
        if path == self._im_path_as_requested:
            self._logger.info("Image was already loaded")
            return

        try:

            self.im = load_image_to_numpy(
                path,
                IMAGE_ROTATIONS.Portrait,
                dtype=np.uint8,
            )
            self._im_loaded = True

        except (TypeError, IOError):

            alt_path = os.path.join(
                os.path.dirname(self._analysis_model.compilation),
                os.path.basename(path),
            )

            self._logger.warning(
                "Failed to load image at '{0}', trying '{1}'.".format(
                    path,
                    alt_path,
                ),
            )
            try:

                self.im = load_image_to_numpy(
                    alt_path,
                    IMAGE_ROTATIONS.Portrait,
                    dtype=np.uint8,
                )
                self._im_loaded = True

            except (TypeError, IOError):

                self._im_loaded = False

        if self._im_loaded:
            self._logger.info("Image loaded")
            self._im_path_as_requested = path
        else:
            self._logger.error("Failed to load image")

        self.validate_rotation()
        self._convert_to_grayscale()

    def _convert_to_grayscale(self) -> None:
        if self.im is not None and self.im.ndim == 3:
            self.im = np.dot(self.im[..., :3], [0.299, 0.587, 0.144])

    def validate_rotation(self) -> None:

        pass

    @property
    def orientation(self) -> IMAGE_ROTATIONS:
        """The currently loaded image's rotation considered as first dimension
        of image array being image rows
        """
        if not self._im_loaded or self.im is None:
            return IMAGE_ROTATIONS.Unknown
        elif self.im.shape[0] > self.im.shape[1]:
            return IMAGE_ROTATIONS.Portrait
        else:
            return IMAGE_ROTATIONS.Landscape

    def get_im_section(
        self, plate_model: FixturePlateModel, im: np.ndarray | None = None
    ) -> np.ndarray | None:
        def _flip_axis(a: list[int], b: list[int]) -> tuple[list[int], list[int]]:

            return b, a

        def _bound(
            bounds: Sequence[int], a: Sequence[int], b: Sequence[int]
        ) -> tuple[tuple[int, int], tuple[int, int]]:

            def bounds_check(bound: int, val: int) -> int:

                if 0 <= val < bound:
                    return val
                elif val < 0:
                    return 0
                else:
                    return bound - 1

            return (
                (
                    bounds_check(bounds[0], a[0]),
                    bounds_check(bounds[0], a[1])
                ),
                (
                    bounds_check(bounds[1], b[0]),
                    bounds_check(bounds[1], b[1])
                ),
            )

        if im is None:
            if not self._im_loaded or self.im is None:
                return None
            im = self.im

        x = sorted((plate_model.x1, plate_model.x2))
        y = sorted((plate_model.y1, plate_model.y2))

        if self.orientation == IMAGE_ROTATIONS.Landscape:
            x, y = _flip_axis(x, y)

        y, x = _bound(im.shape, y, x)

        # In images, the first dimension is typically the y-axis
        section = im[y[0]: y[1], x[0]: x[1]]

        return self._flip_short_dimension(section, im.shape)

    @staticmethod
    def _flip_short_dimension(section: np.ndarray, im_shape: tuple[int, ...]) -> np.ndarray:

        short_dim = [p == min(im_shape) for
                     p in im_shape].index(True)

        def get_slicer(idx: int) -> slice:
            if idx == short_dim:
                return slice(None, None, -1)
            else:
                return slice(None)

        slicer = []
        for i in range(len(im_shape)):
            slicer.append(get_slicer(i))

        return section[tuple(slicer)]

    def _set_current_grid_move(self, d1: int, d2: int) -> None:
        self._grid_corrections = np.array((d1, d2))

    def clear_features(self) -> None:
        for grid_arr in self._grid_arrays.values():
            grid_arr.clear_features()

    def analyse(self, image_model: CompileImageAnalysisModel) -> None:
        self.load_image(image_model.image.path)
        self._logger.info("Image loaded")
        if self._im_loaded is False:
            self.clear_features()
            return

        if (
            not image_model.fixture.grayscale.section_values
            or not is_valid_grayscale(
                get_grayscale(image_model.fixture.grayscale.name).targets,
                image_model.fixture.grayscale.section_values,
            )
        ):
            self._logger.warning("Not a valid grayscale")
            self.clear_features()
            return

        self.features.index = image_model.image.index
        grid_arrays_processed = set()
        # threads = set()
        for plate in image_model.fixture.plates:

            if plate.index in self._grid_arrays:

                if (
                    image_model.image.index not in
                    self._plate_image_inclusion[plate.index]
                ):
                    self._logger.info(
                        "Skipping image {0} on plate {1} due to inclusion settings".format(  # noqa: E501
                            image_model.image.index,
                            plate.index,
                        ),
                    )
                    continue

                if not self._grid_arrays[plate.index].has_grid:
                    self.set_grid_plates([plate.index], image_model)

                grid_arrays_processed.add(plate.index)
                im = self.get_im_section(plate)
                grid_arr = self._grid_arrays[plate.index]
                if im is None:
                    grid_arr.clear_features()
                else:
                    grid_arr.analyse(im, image_model)
                """
                t = Thread(target=grid_arr.analyse, args=(im, image_model))
                t.start()
                threads.add(t)

        while threads:
            threads = set(t for t in threads if t.is_alive())
            sleep(0.01)
        """
        for index, grid_arr in self._grid_arrays.items():
            if index not in grid_arrays_processed:
                grid_arr.clear_features()

        self._logger.info(
            "Image {0} processed".format(image_model.image.index),
        )
