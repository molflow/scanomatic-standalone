import numpy as np

from scanomatic.image_analysis import grid_cell_extra
from scanomatic.image_analysis.grid_cell import GridCell
from scanomatic.models.analysis_model import COMPARTMENTS


def test_filter_array_is_bool() -> None:
    """filter_array should have dtype bool regardless of dtype of data"""
    blob = grid_cell_extra.Blob(
        identifier=(0, 0, 0),
        grid_array=np.ones((5, 5), dtype=float),
    )
    assert blob.filter_array.dtype == bool


def test_selected_threshold_detector_applies_configured_threshold() -> None:
    image = np.arange(9).reshape(3, 3)
    blob = grid_cell_extra.Blob(
        identifier=(0, 0, 0),
        grid_array=image,
        threshold=4,
        blob_detect=grid_cell_extra.BlobDetectionTypes.THRESHOLD,
    )

    np.testing.assert_array_equal(blob.filter_array, image > 4)


def test_manual_detection_clips_the_kernel_at_image_edges() -> None:
    blob = grid_cell_extra.Blob(
        identifier=(0, 0, 0),
        grid_array=np.zeros((5, 5)),
        center=(0, 0),
        radius=2,
    )

    kernel = grid_cell_extra.get_round_kernel(2)
    half = kernel.shape[0] // 2
    expected = np.zeros((5, 5), dtype=bool)
    expected[:half + 1, :half + 1] = kernel[half:, half:]
    np.testing.assert_array_equal(blob.filter_array, expected)


def test_get_item_accepts_compartment_name_by_keyword() -> None:
    cell = GridCell(["image", 0, (0, 0)], None)
    assert cell.get_item(item_name=COMPARTMENTS.Blob) is None
    cell.source = np.zeros((5, 5))
    cell.attach_analysis()
    assert cell.get_item(item_name=COMPARTMENTS.Blob) is cell.blob
