from pathlib import Path

import numpy as np
from matplotlib.figure import Figure

from scanomatic.data_processing.growth_phenotypes import Phenotypes
from scanomatic.data_processing.phenotyper import Phenotyper
from scanomatic.io.jsonizer import dump
from scanomatic.models.factories.compile_project_factory import (
    CompileImageAnalysisFactory,
    CompileImageFactory,
)
from scanomatic.models.factories.fixture_factories import (
    FixtureFactory,
    GrayScaleAreaModelFactory,
)
from scanomatic.models.phases_models import SegmentationModel
from scanomatic.qc.analysis_results import plot_growth_curve, set_axvspan_width
from scanomatic.qc.compilation_results import get_images_with_irregularities
from scanomatic.qc.phenotype_results import (
    plot_curve_and_derivatives_from_model,
    plot_phases_from_data,
    plot_plate_heatmap,
)


def test_growth_plot_uses_scan_times_for_animation(tmp_path: Path) -> None:
    times = np.array([0.0, 0.5, 1.0])
    np.save(tmp_path / 'time_data.npy', times)
    for index in range(len(times)):
        np.save(tmp_path / f'image_{index}_data.npy', [[[2 ** index]]])

    ax = Figure().subplots()
    output = tmp_path / 'growth.png'
    returned_ax, curve_times, span = plot_growth_curve(
        str(tmp_path), (0, 0, 0), ax=ax, save_target=output,
    )
    assert returned_ax is ax
    assert output.stat().st_size > 0
    np.testing.assert_array_equal(curve_times, times)
    set_axvspan_width(span, 0.5)
    assert span.get_width() == 0.5


def test_phase_plot_reuses_supplied_axes_and_centres_shorter_derivative() -> None:
    fig = Figure()
    ax = fig.subplots()
    times = np.arange(6)
    result = plot_phases_from_data(
        times, times + 1, np.zeros(6), ax=ax, deriv=np.ones(4),
    )
    assert result is fig
    np.testing.assert_array_equal(fig.axes[1].lines[0].get_xdata(), times[1:-1])


def test_heatmap_preserves_qc_masks_when_scaling_across_plates() -> None:
    raw = np.ones((2, 1, 2, 3))
    project = Phenotyper(raw, np.arange(3))
    measure = Phenotypes.GenerationTime
    values = np.array([
        {measure: np.array([[1.0, 100.0]])},
        {measure: np.array([[3.0, 4.0]])},
    ])
    assert project.set("phenotypes", values)
    assert project.add_position_mark(0, (0, 1), measure)
    fig = plot_plate_heatmap(project, 0, measure, fig=Figure())
    image = fig.axes[0].images[-1]
    drawn = image.get_array()
    assert isinstance(drawn, np.ma.MaskedArray)
    np.testing.assert_array_equal(drawn.mask, [[False, True]])
    assert image.get_clim() == (1, 4)


def test_compile_outliers_from_saved_compilation(tmp_path: Path) -> None:
    frames = [
        CompileImageAnalysisFactory.create(
            image=CompileImageFactory.create(index=i),
            fixture=FixtureFactory.create(
                orientation_marks_x=[1., 2.], orientation_marks_y=[1., 2.],
                grayscale=GrayScaleAreaModelFactory.create(section_values=[value, value]),
            ),
        ) for i, value in enumerate((1., 1., 50., 1.))
    ]
    saved = tmp_path / "compilation.json"
    assert dump(frames, saved)
    assert get_images_with_irregularities(str(saved), only_image_indices=True) == [2]
    assert get_images_with_irregularities(frames) == [frames[2]]


def test_derivative_plot_preserves_masked_observations() -> None:
    values = np.ma.array(np.arange(4.0), mask=[False, True, False, False])
    model = SegmentationModel(
        times=np.arange(4), log2_curve=values, dydt=values, d2yd2t=values,
        dydt_signs=np.zeros(4), d2yd2t_signs=np.zeros(4),
    )
    fig = plot_curve_and_derivatives_from_model(model, f=Figure())
    drawn = fig.axes[0].lines[1].get_ydata()
    assert isinstance(drawn, np.ma.MaskedArray)
    np.testing.assert_array_equal(drawn.mask, values.mask)
