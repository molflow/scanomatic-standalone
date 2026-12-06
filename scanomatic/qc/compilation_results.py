import glob
import os
import re
from collections.abc import Iterator, Sequence
from pathlib import Path

import numpy as np
from matplotlib import pyplot as plt
from matplotlib.figure import Figure

from scanomatic.io.jsonizer import load_models
from scanomatic.io.movie_writer import MovieWriter
from scanomatic.models.compile_project_model import CompileImageAnalysisModel

_img_pattern = re.compile(r".*_[0-9]{4}_[0-9.]+\.tiff$")
_time_pattern = re.compile(r'[0-9]+\.[0-9]*')


def _load_compilation(
    source: Sequence[CompileImageAnalysisModel] | str,
) -> Sequence[CompileImageAnalysisModel]:
    if isinstance(source, str):
        return load_models(source, CompileImageAnalysisModel)
    return source


def simulate_positioning(
    project_compilation: Sequence[CompileImageAnalysisModel],
    positioning: str,
) -> np.ndarray:
    assert positioning in (
        'detected', 'probable', 'one-time',
    ), "Not understood positioning mode"
    positions = np.array([
        (image.fixture.orientation_marks_x, image.fixture.orientation_marks_y)
        for image in project_compilation
    ])

    if positioning == "probable":
        positions[:] = np.round(np.median(positions, axis=0))
    elif positioning == "one-time":
        positions[:] = positions[-1]
    return positions


def get_grayscale_variability(
    project_compilation: Sequence[CompileImageAnalysisModel] | str,
) -> np.ndarray:
    project_compilation = _load_compilation(project_compilation)
    data = np.array([
        i.fixture.grayscale.section_values for i in project_compilation
    ])
    return np.var(data, axis=0) / np.mean(data, axis=0)


def get_grayscale_outlier_images(
    project_compilation: Sequence[CompileImageAnalysisModel] | str,
    max_distance: float = 3.0,
    only_image_indices: bool = False,
) -> list[int | CompileImageAnalysisModel]:
    project_compilation = _load_compilation(project_compilation)
    indices = _grayscale_outlier_indices(project_compilation, max_distance)
    return [i if only_image_indices else project_compilation[i] for i in indices]


def _grayscale_outlier_indices(
    compilation: Sequence[CompileImageAnalysisModel], max_distance: float
) -> list[int]:
    data = np.array([image.fixture.grayscale.section_values for image in compilation])
    norm = np.median(data, axis=0)
    sq_distances = np.sum((data - norm) ** 2, axis=1)
    threshold = max_distance ** 2 * np.median(sq_distances)
    return [i for i, dist in enumerate(sq_distances) if dist > threshold]


def plot_grayscale_histogram(
    project_compilation: Sequence[CompileImageAnalysisModel] | str,
    mark_outliers: bool = True,
    max_distance: float = 3.0,
    save_target: str | Path | None = None,
) -> Figure:

    project_compilation = _load_compilation(project_compilation)
    data = [
        image.fixture.grayscale.section_values
        for image in project_compilation
    ]
    length = max(len(v) for v in data if v is not None)
    empty = np.zeros((length,), dtype=float) * np.inf
    data = [empty if d is None else d for d in data]
    data = np.array(data)
    outliers = _grayscale_outlier_indices(project_compilation, max_distance) if mark_outliers else []
    f = plt.figure()
    f.clf()
    ax = f.gca()
    ax.imshow(data, interpolation='nearest', aspect='auto')
    ax.set_ylabel("Image index")
    ax.set_xlabel("Grayscale segment")
    ax.set_title(
        "Grayscale segment measured values as colors" +
        (
            (" (arrows, outliers)" if outliers else " (no outliers)")
            if mark_outliers else ""
        )
    )
    if outliers:
        segments = data.shape[1]
        for outlier in outliers:
            image_index = project_compilation[outlier].image.index
            ax.annotate(
                str(image_index),
                (segments, image_index),
                color='k',
            )
        ax.set_xlim(0, segments)

    if save_target is not None:
        f.savefig(save_target)
    return f


def animate_marker_positions(
    project_compilation: Sequence[CompileImageAnalysisModel] | str,
    fig: Figure | None = None,
    slice_size: int = 201,
    positioning: str = 'detected',
    save_target: str | Path = "marker_positions.avi",
    title: str = "Position markers",
    comment: str = "",
    fps: int = 12,
) -> Figure:
    project_compilation = _load_compilation(project_compilation)
    assert slice_size % 2 == 1, "Slice size may not be even"
    positions = simulate_positioning(project_compilation, positioning)

    paths = [
        image.image.path if os.path.isfile(image.image.path)
        else os.path.basename(image.image.path)
        for image in project_compilation
    ]

    plt.ion()
    if fig is None:
        fig = plt.figure()

    fig.clf()

    images = []
    num_markers = positions.shape[-1]
    half_slice_size = slice_size // 2

    for idx in range(num_markers):
        ax = fig.add_subplot(num_markers, 1, idx + 1)
        images.append(ax.imshow(
            np.zeros((slice_size, slice_size), dtype=float),
            cmap=plt.get_cmap("gray"),
            vmin=0,
            vmax=255
        ))
        ax.axvline(half_slice_size, color='c')
        ax.axhline(half_slice_size, color='c')

    def make_cutout(img: np.ndarray, pos_y: int, pos_x: int) -> np.ndarray:
        pos_y, pos_x = round(pos_y), round(pos_x)
        cutout = np.zeros((slice_size, slice_size), dtype=float) * np.nan
        cutout[
            abs(min(pos_x - half_slice_size, 0)):
            min(cutout.shape[0], img.shape[0] - pos_x),
            abs(min(pos_y - half_slice_size, 0)):
            min(cutout.shape[1], img.shape[1] - pos_y)
        ] = img[
            max(pos_x - half_slice_size, 0):
            min(pos_x + half_slice_size + 1, img.shape[0]),
            max(pos_y - half_slice_size, 0):
            min(pos_y + half_slice_size + 1, img.shape[1])
        ]
        return cutout

    @MovieWriter(save_target, title=title, comment=comment, fps=fps, fig=fig)
    def _animate() -> Iterator[None]:
        for index, path in enumerate(paths):
            image = plt.imread(path)
            for im_index, im in enumerate(images):
                im.set_data(make_cutout(image, *positions[index, :, im_index]))

            fig.axes[0].set_title("Time {0}".format(index))
            yield

    _animate()

    return fig


def get_irregular_intervals(
    project_compilation: Sequence[CompileImageAnalysisModel] | str,
    max_deviation: float = 0.05,
) -> tuple[tuple[int, float], ...]:
    project_compilation = _load_compilation(project_compilation)
    return _get_irregular_intervals(
        [i.image.time_stamp for i in project_compilation],
        max_deviation,
    )


def get_irregular_intervals_from_file_names(
    directory: str, max_deviation: float = 0.05
) -> tuple[tuple[int, float], ...]:
    images = [
        float(_time_pattern.findall(f)[-1])
        for f in sorted(glob.glob(os.path.join(directory, "*.tiff")))
        if _img_pattern.match(f)
    ]
    return _get_irregular_intervals(images, max_deviation)


def _get_irregular_intervals(
    data: Sequence[float], max_deviation: float
) -> tuple[tuple[int, float], ...]:
    diff = np.diff(data)
    norm = np.abs(np.median(diff))
    irregulars = np.where(np.abs(1 - diff / norm) > max_deviation)[0]
    return tuple((i + 1, diff[i]) for i in irregulars)


def plot_positional_markers(
    project_compilation: Sequence[CompileImageAnalysisModel] | str,
    save_target: str | Path | None = None,
) -> Figure:
    project_compilation = _load_compilation(project_compilation)
    data = _get_marker_sorted_data(project_compilation)
    shape = np.max(
        [image.fixture.shape for image in project_compilation],
        axis=0,
    )
    scans = data.shape[0]

    f = plt.figure()
    f.clf()
    ax = f.add_subplot(2, 2, 1)
    for x, y in data:
        ax.plot(x, y, 'x')
    for i in range(data.shape[2])[:3]:
        ax.annotate(
            str(i + 1),
            (data[:, 0, i].mean(), data[:, 1, i].mean()),
            textcoords='offset points',
            xytext=(10, -5),
        )
    ax.set_xlim(0, shape[1])
    ax.set_ylim(0, shape[0])
    ax.set(adjustable='box', aspect=1)
    ax.set_title("Position marker centers")
    cm = plt.get_cmap("Blues")

    for i in range(data.shape[2])[:3]:
        ax = f.add_subplot(2, 2, i + 2)
        x = data[:, 0, i]
        y = data[:, 1, i]
        x -= x.min()
        y -= y.min()
        im = np.zeros((round(x.max()) + 1, round(y.max()) + 1), dtype=int)
        for x_val, y_val in zip(x, y):
            im[round(x_val), round(y_val)] += 1

        print("Marker ", i + 1, '\n', im, '\n')
        ax.imshow(im.T, interpolation="none", cmap=cm, vmin=0, vmax=scans)
        for idx0, series in enumerate(im):
            for idx1, value in enumerate(series):
                ax.annotate(
                    value,
                    (idx0, idx1),
                    color=cm(0.9) if value < scans/2.0 else cm(0.1),
                    ha='center',
                    va='center',
                )
        ax.set_title("Marker {0} pos freqs".format(i + 1))
        ax.axis('off')

    f.tight_layout()

    if save_target is not None:
        f.savefig(save_target)

    return f


def get_positional_markers_variability(
    project_compilation: Sequence[CompileImageAnalysisModel] | str,
) -> np.ndarray:
    project_compilation = _load_compilation(project_compilation)
    data = _get_marker_sorted_data(project_compilation)
    return np.var(data, axis=0) / np.median(data, axis=0)


def get_positional_marker_outlier_images(
    project_compilation: Sequence[CompileImageAnalysisModel] | str,
    max_distance: float = 4,
    only_image_indices: bool = False,
) -> np.ndarray | tuple[CompileImageAnalysisModel, ...]:
    project_compilation = _load_compilation(project_compilation)
    irregulars = _positional_outlier_indices(project_compilation, max_distance)
    return irregulars if only_image_indices else tuple(project_compilation[i] for i in irregulars)


def _positional_outlier_indices(
    project_compilation: Sequence[CompileImageAnalysisModel], max_distance: float
) -> np.ndarray:
    data = _get_marker_sorted_data(project_compilation)
    norm = np.median(data, axis=0)
    sq_distances = np.sum((data - norm) ** 2, axis=(1, 2))
    return np.where(sq_distances > max_distance ** 2)[0]


def _get_marker_sorted_data(
    project_compilation: Sequence[CompileImageAnalysisModel],
) -> np.ndarray:
    data = np.array([
        (image.fixture.orientation_marks_x, image.fixture.orientation_marks_y)
        for image in project_compilation
    ])
    lengths = data.sum(axis=1)
    norm = np.median(lengths, axis=0)
    sortorder = np.argmin(np.subtract.outer(lengths, norm) ** 2, axis=-1)
    return np.array([d[:, s] for d, s in zip(data, sortorder)])


def get_images_with_irregularities(
    project_compilation: Sequence[CompileImageAnalysisModel] | str,
    only_image_indices: bool = False,
) -> list[int] | list[CompileImageAnalysisModel]:
    project_compilation = _load_compilation(project_compilation)
    indices = set(_grayscale_outlier_indices(project_compilation, 3.0))
    indices.update(int(i) for i in _positional_outlier_indices(project_compilation, 4))
    if only_image_indices:
        return sorted(indices)
    return sorted((project_compilation[i] for i in indices), key=lambda image: image.image.index)
