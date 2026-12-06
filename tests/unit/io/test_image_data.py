from pathlib import Path

import numpy as np

from scanomatic.image_analysis.grid_cell import CellFeatures
from scanomatic.io.image_data import ImageData
from scanomatic.models.analysis_model import COMPARTMENTS, MEASURES, AnalysisFeatures


def test_dense_images_keep_dtype_and_row_column_time_order() -> None:
    scans = np.arange(3 * 2 * 4 * 5, dtype=np.uint16).reshape(3, 2, 4, 5)
    plates = ImageData.convert_per_time_to_per_plate(scans)
    assert plates is not None
    assert plates.dtype == scans.dtype
    np.testing.assert_array_equal(plates, np.moveaxis(scans, 0, -1))


def test_mixed_plates_keep_missing_frames_aligned_with_times(tmp_path: Path) -> None:
    def plate(
        index: int, shape: tuple[int, int], value: int
    ) -> AnalysisFeatures[list[AnalysisFeatures[CellFeatures]]]:
        cell: AnalysisFeatures[CellFeatures] = AnalysisFeatures(
            index=(0, 0),
            data={COMPARTMENTS.Blob: AnalysisFeatures(data={MEASURES.Sum: value})},
        )
        return AnalysisFeatures(index=index, shape=shape, data=[cell])

    times = np.array([0.0, 0.3, 1.0])
    np.save(tmp_path / 'time_data.npy', times)
    # Write out of order. An early scan can have fewer slots than a later scan.
    for i, present in [(2, [1, 2]), (0, [0, 2]), (1, [0, 1])]:
        slots = 3 if i == 0 else 4
        features = AnalysisFeatures(
            shape=(slots,),
            data=[plate(index, (index + 1, 2), 10 * index + i) for index in present],
        )
        assert ImageData._write_image(
            str(tmp_path), i, features, COMPARTMENTS.Blob, MEASURES.Sum,
        )

    actual_times, data = ImageData.read_image_data_and_time(str(tmp_path))
    np.testing.assert_array_equal(actual_times, times)
    assert data is not None and data.dtype == object
    assert len(data) == 4 and data[3] is None
    for index, expected in enumerate([
        [0, 1, np.nan], [np.nan, 11, 12], [20, np.nan, 22],
    ]):
        assert data[index].shape == (index + 1, 2, 3)
        np.testing.assert_allclose(data[index][0, 0], expected)
