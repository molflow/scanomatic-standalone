import glob
import os
from collections.abc import Sequence
from typing import Optional

import numpy as np

from scanomatic.image_analysis.image_basics import load_image_to_numpy
from scanomatic.io.jsonizer import load_models
from scanomatic.io.logger import get_logger
from scanomatic.io.paths import Paths
from scanomatic.io.pickler import safe_load
from scanomatic.models.compile_project_model import CompileImageAnalysisModel

_logger = get_logger("Image loader")


def _get_project_compilation(analysis_directory: str, file_name: str | None = None) -> str:

    experiment_directory = os.sep.join(analysis_directory.split(os.sep)[:-1])
    if file_name:
        project_compilation = os.path.join(experiment_directory, file_name)
    else:
        experiment_name = experiment_directory.split(os.sep)[-1]
        project_compilation = os.path.join(
            experiment_directory,
            Paths().project_compilation_pattern.format(experiment_name),
        )

    if not os.path.isfile(project_compilation):
        candidates = glob.glob(os.path.join(
            experiment_directory,
            Paths().project_compilation_pattern.format("*"),
        ))

        if not candidates:
            _logger.error("Could not find any project.compilation file in '{0}'".format(  # noqa: E501
                experiment_directory,
            ))
            raise ValueError()
        elif len(candidates) != 1:
            _logger.error(
                "Found several project.compilation files in '{0}', unsure which to use.".format(  # noqa: E501
                    experiment_directory,
                ) +
                "Either remove one of {0} or specify compilation-file in function call".format(  # noqa: E501
                    candidates,
                ),
            )
            raise ValueError()

        project_compilation = candidates[0]
    return project_compilation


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
            bounds_check(bounds[0], a[1]),
        ),
        (
            bounds_check(bounds[1], b[0]),
            bounds_check(bounds[1], b[1]),
        ),
    )


def slice_im(
    plate_im: np.ndarray, colony_position: np.ndarray, colony_size: np.ndarray
) -> np.ndarray:
    lbound = (colony_position - np.floor(colony_size / 2)).astype(int)
    ubound = (colony_position + np.ceil(colony_size / 2)).astype(int)
    if (ubound - lbound != colony_size).any():
        ubound += colony_size - (ubound - lbound)

    return plate_im[lbound[0]: ubound[0], lbound[1]: ubound[1]]


def _load_grid_info(analysis_directory: str, plate: int) -> tuple[np.ndarray, np.ndarray]:
    # grids number +1
    grid = np.load(
        safe_load(os.path.join(
            analysis_directory,
            Paths().grid_pattern.format(plate + 1),
        )),
        allow_pickle=True,
    )
    grid_size = np.load(
        safe_load(os.path.join(
            analysis_directory,
            Paths().grid_size_pattern.format((plate + 1)),
        )),
        allow_pickle=True,
    )
    return grid, grid_size


def load_colony_image(
    position: Sequence[int],
    compilation_result: CompileImageAnalysisModel | None = None,
    analysis_directory: str | None = None,
    time_index: int | None = None,
    compilation_file_name: str | None = None,
    experiment_directory: str | None = None,
    grid: np.ndarray | None = None,
    grid_size: np.ndarray | None = None,
) -> np.ndarray:
    if compilation_result is None:
        if analysis_directory is None or time_index is None:
            raise ValueError("An analysis directory and time index are required to load a frame")
        compilation_file = _get_project_compilation(
            analysis_directory,
            file_name=compilation_file_name,
        )
        compilation_result = load_models(compilation_file, CompileImageAnalysisModel)[time_index]
        if not experiment_directory:
            experiment_directory = os.path.dirname(compilation_file)

    try:
        im = load_image_to_numpy(compilation_result.image.path, dtype=np.uint8)
    except IOError:
        if experiment_directory is None:
            raise
        im = load_image_to_numpy(
            os.path.join(
                experiment_directory,
                os.path.basename(compilation_result.image.path),
            ),
            dtype=np.uint8,
        )

    if grid is None or grid_size is None:
        if analysis_directory is None:
            raise ValueError("An analysis directory is required to load the grid")
        grid, grid_size = _load_grid_info(analysis_directory, position[0])

    plate_model = compilation_result.fixture.plates[position[0]]
    x = sorted((plate_model.x1, plate_model.x2))
    y = sorted((plate_model.y1, plate_model.y2))

    y, x = _bound(im.shape, y, x)

    # As gridding is done on plates as seen in the scanner while plate
    # positioning is done on plates as seen by the scanner the inverse
    # direction of the short dimension is needed and needed after slicing out
    # the plate
    im = im[y[0]: y[1], x[0]: x[1]][:, ::-1]

    return slice_im(
        im,
        grid[:, grid.shape[1] - position[2] - 1, position[1]],
        grid_size,
    )


def load_colony_images_for_animation(
    analysis_directory: str,
    position: Sequence[int],
    project_compilation: Optional[str] = None,
    positioning: str = "one-time",
) -> tuple[np.ndarray, np.ndarray, None]:
    """

    :param analysis_directory: path to analysis directory
    :param position: list/tuple of colony to extract. (Plate, Row, Colum)
    Note that all positions should be enumerated from 1. because confusion!
    :param project_compilation: Path to the associated compilation file,
    inferred if not submitted
    :param positioning: Type of positioning to simulate. Default is "one-time",
    which uses the gridding image positioning all through.Use "detected" for
    the position actually detected.
    :return: First array is a 1D time-vector, second array is a 3D image
    sequence vector where the last dimension is time, the final entry is reserved and is currently None.
    """

    assert (
        positioning in ('one-time', 'detected')
    ), "Unknown positioning argument"

    analysis_directory = os.path.abspath(analysis_directory)

    if not project_compilation:
        project_compilation = _get_project_compilation(analysis_directory)

    experiment_directory = os.path.dirname(project_compilation)

    grid, grid_size = _load_grid_info(analysis_directory, position[0])

    compilation_results = load_models(project_compilation, CompileImageAnalysisModel)
    compilation_results = sorted(
        compilation_results,
        key=lambda e: e.image.index,
    )

    times = np.array(tuple(
        entry.image.time_stamp for entry in compilation_results
    ))
    images = np.zeros(tuple(grid_size) + times.shape, dtype=np.uint16)
    im = None
    ref_plate_model = compilation_results[-1].fixture.plates

    for i, entry in enumerate(compilation_results):
        if positioning == 'one-time':
            entry.fixture.plates = tuple(
                ref_plate_model[position[0]] if j == position[0] else p
                for j, p in enumerate(entry.fixture.plates)
            )
        elif positioning == 'detected':
            pass
        else:
            raise ValueError("Positioning can't be '{0}'".format(positioning))

        images[..., i] = load_colony_image(
            position,
            grid=grid,
            grid_size=grid_size,
            compilation_result=entry,
            experiment_directory=experiment_directory,
        )

    return times, images, im
