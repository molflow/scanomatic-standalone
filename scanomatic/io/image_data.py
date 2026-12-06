import glob
import os
import re
from collections.abc import Iterable, Iterator, Sequence
from typing import TYPE_CHECKING, Optional, Protocol, TypeVar, Union

import numpy as np

import scanomatic.io.paths as paths
from scanomatic.io.logger import get_logger
from scanomatic.io.pickler import safe_load
from scanomatic.models.analysis_model import (
    COMPARTMENTS,
    MEASURES,
    AnalysisFeatures,
    AnalysisModel,
)
from scanomatic.models.compile_project_model import CompileImageAnalysisModel

if TYPE_CHECKING:
    from scanomatic.image_analysis.grid_cell import CellFeatures

T_co = TypeVar("T_co", covariant=True)


class _FeatureView(Protocol[T_co]):
    """Read-only view accepting features stored in either sets or sequences."""

    @property
    def shape(self) -> tuple[int, ...]: ...

    @property
    def index(self) -> int | tuple[int, int] | COMPARTMENTS: ...

    @property
    def populated_data(self) -> T_co: ...


_Plate = _FeatureView[Iterable[AnalysisFeatures["CellFeatures"]]]
_Frame = _FeatureView[Iterable[_Plate | None]]


_SECONDS_PER_HOUR = 60.0 * 60.0


def _pack_plates(plates: list[np.ndarray | None]) -> np.ndarray:
    """Keep homogeneous plates dense, and preserve separate arrays for mixed formats."""
    try:
        return np.array(plates)
    except ValueError:
        result = np.empty(len(plates), dtype=object)
        for i, plate in enumerate(plates):
            result[i] = plate
        return result


class ImageData:

    _LOGGER = get_logger("Static Image Data Class")
    _PATHS = paths.Paths()

    @staticmethod
    def write_image(
        analysis_model: AnalysisModel,
        image_model: CompileImageAnalysisModel,
        features: _Frame | None,
    ) -> bool:
        if image_model.image is None:
            raise ValueError("Need an image to write!")
        return ImageData._write_image(
            analysis_model.output_directory,
            image_model.image.index,
            features,
            analysis_model.image_data_output_item,
            analysis_model.image_data_output_measure,
        )

    @staticmethod
    def _write_image(
        path: str,
        image_index: int,
        features: _Frame | None,
        output_item: COMPARTMENTS,
        output_value: MEASURES,
    ) -> bool:

        path = os.path.join(*ImageData.directory_path_to_data_path_tuple(
            path,
            image_index=image_index,
        ))

        if features is None:
            ImageData._LOGGER.warning(f"Image {image_index} had no data")
            return False

        number_of_plates = features.shape[0]
        plates: list[np.ndarray | None] = [None] * number_of_plates
        ImageData._LOGGER.info(
            "Writing features for {0} plates ({1})".format(
                number_of_plates,
                features.shape,
            ),
        )

        for plate_features in features.populated_data:
            if plate_features is None:
                continue

            plate = np.zeros(plate_features.shape) * np.nan
            ImageData._LOGGER.info(
                "Writing plate features for plates index {0}".format(
                    plate_features.index
                ),
            )
            if not isinstance(plate_features.index, int):
                raise ValueError(f"Expected a plate number, got {plate_features.index}")
            plates[plate_features.index] = plate
            for cell_features in plate_features.populated_data:
                if output_item in cell_features.populated_data:
                    measurements = cell_features.populated_data[output_item].populated_data
                    if output_value in measurements:
                        if not isinstance(cell_features.index, tuple):
                            raise ValueError(f"Expected a cell coordinate, got {cell_features.index}")

                        try:
                            plate[cell_features.index[::-1]] = (
                                measurements[output_value]
                            )
                        except IndexError:

                            ImageData._LOGGER.critical(
                                "Shape mismatch between plate {0} and colony position {1}".format(  # noqa: E501
                                    plate_features.shape,
                                    cell_features.index,
                                ),
                            )

                            return False
                    else:
                        ImageData._LOGGER.info("Missing data for colony position {0}, plate {1}".format(  # noqa: E501
                            cell_features.index,
                            plate_features.index,
                        ))
                else:
                    ImageData._LOGGER.info("Missing compartment for colony position {0}, plate {1}".format(  # noqa: E501
                        cell_features.index,
                        plate_features.index,
                    ))

        ImageData._LOGGER.info(
            "Saved Image Data '{0}' with {1} plates".format(
                path,
                len(plates),
            ),
        )
        np.save(path, _pack_plates(plates))
        return True

    @staticmethod
    def write_times(
        analysis_model: AnalysisModel,
        image_model: CompileImageAnalysisModel,
        overwrite: bool,
    ) -> None:
        global _SECONDS_PER_HOUR
        image = image_model.image
        if image is None:
            raise ValueError("Need an image to write times!")

        if not overwrite:
            current_data = ImageData.read_times(
                analysis_model.output_directory,
            )
        else:
            current_data = np.array([], dtype=float)

        if not (image.index < current_data.size):
            current_data = np.r_[
                current_data,
                [None] * (1 + image.index - current_data.size)
            ].astype(float)

        current_data[image.index] = image.time_stamp / _SECONDS_PER_HOUR
        np.save(
            os.path.join(*ImageData.directory_path_to_data_path_tuple(
                analysis_model.output_directory,
                times=True,
            )),
            current_data,
        )

    @staticmethod
    def read_times(path: str) -> np.ndarray:
        path = os.path.join(*ImageData.directory_path_to_data_path_tuple(
            path,
            times=True,
        ))
        ImageData._LOGGER.info("Reading times from {0}".format(
            path,
        ))
        if os.path.isfile(path):
            return np.load(
                safe_load(path),
                allow_pickle=True,
            )
        else:
            ImageData._LOGGER.warning("Times data file not found")
            return np.array([], dtype=float)

    @staticmethod
    def read_image(path: str) -> np.ndarray | None:
        if os.path.isfile(path):
            return np.load(
                safe_load(path),
                allow_pickle=True,
            )
        else:
            return None

    @staticmethod
    def directory_path_to_data_path_tuple(
        directory_path: str,
        image_index: Union[int, str] = "*",
        times: bool = False,
    ) -> tuple[str, str]:
        if (
            os.path.isdir(directory_path)
            and not directory_path.endswith(os.path.sep)
        ):
            directory_path += os.path.sep

        path_dir = os.path.dirname(directory_path)
        if times:
            path_basename = ImageData._PATHS.image_analysis_time_series
        else:
            path_basename = ImageData._PATHS.image_analysis_img_data

        return path_dir, path_basename.format(image_index)

    @staticmethod
    def iter_image_paths(path_pattern: str) -> Iterator[str]:
        return (
            p for p in glob.iglob(os.path.join(
                *ImageData.directory_path_to_data_path_tuple(path_pattern)
            ))
        )

    @staticmethod
    def iter_read_images(path: str) -> Iterator[np.ndarray | None]:
        """A generator for reading image data given a directory path.

        Args:

            path (str): The path to the directory where the image data is

        Returns:

            Generator of image data

        Simple Usage::

            ``D = np.array((list(Image_Data.iterReadImages("."))))``

        Note::

            This method will not return image data as expected by downstream
            feature extraction.

        Note::

            This method does **not** return the data in time order.

        """
        for p in ImageData.iter_image_paths(path):
            yield ImageData.read_image(p)

    @staticmethod
    def convert_per_time_to_per_plate(
        data: Sequence[np.ndarray] | np.ndarray,
    ) -> np.ndarray | None:
        """Group scans into (row, column, time) arrays without dropping time points."""
        if len(data) == 0:
            ImageData._LOGGER.error("There is no data")
            return None

        plate_count = max(len(scan) for scan in data)
        plates: list[np.ndarray | None] = []
        for plate_index in range(plate_count):
            frames = [
                scan[plate_index] if plate_index < len(scan) else None
                for scan in data
            ]
            present = [frame for frame in frames if frame is not None]
            if not present:
                plates.append(None)
            elif len(present) == len(frames):
                plates.append(np.stack(present, axis=-1))
            else:
                missing = np.full(
                    present[0].shape, np.nan, dtype=np.result_type(*present, np.float32),
                )
                plates.append(np.stack(
                    [missing if frame is None else frame for frame in frames], axis=-1,
                ))
        return _pack_plates(plates)

    @staticmethod
    def read_image_data_and_time(
        path: str,
    ) -> tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """Reads all images data files in a directory and report the
        indices used and data restructured per plate.

        Args:

            path (string):  The path to the directory with the files.

        Retruns:

            tuple (numpy array of time points, numpy array of data)

        """
        times = ImageData.read_times(path)

        data = []
        time_indices = []
        for p in ImageData.iter_image_paths(path):

            try:
                time_indices.append(int(re.findall(r"\d+", p)[-1]))
                data.append(np.load(
                    safe_load(p),
                    allow_pickle=True,
                ))
            except AttributeError:
                ImageData._LOGGER.warning(
                    f"File '{p}' has no index number in it, need that!",
                )

        try:
            times = np.array(times[time_indices])
        except IndexError:
            ImageData._LOGGER.error(
                "Could not filter image times to match data",
            )
            return None, None

        sort_list = np.array(time_indices).argsort()
        return (
            times[sort_list],
            ImageData.convert_per_time_to_per_plate([data[i] for i in sort_list])
        )
