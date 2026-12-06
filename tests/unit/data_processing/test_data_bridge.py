import numpy as np

from scanomatic.data_processing.data_bridge import Data_Bridge


def test_feature_dictionary_roundtrip_preserves_plate_and_measure_order() -> None:
    source = {
        5: [[{'colony': {'area': 7., 'mean': 2.}}]],
        2: [[{'colony': {'area': 3., 'mean': 9.}}]],
    }
    bridge = Data_Bridge(source)
    values = bridge.get_as_array()
    np.testing.assert_array_equal(values[:, 0, 0, :], [[7., 2.], [3., 9.]])

    values[1, 0, 0, 1] = 4.
    bridge.update_source()
    assert source[2][0][0]['colony']['mean'] == 4.
    assert source[5][0][0]['colony']['mean'] == 2.


def test_array_writeback_updates_existing_ragged_plate_arrays_in_place() -> None:
    small = np.zeros((1, 2, 1))
    large = np.zeros((3, 1, 1))
    source = np.empty(2, dtype=object)
    source[0], source[1] = small, large
    bridge = Data_Bridge(source)
    replacement = np.empty(2, dtype=object)
    replacement[0], replacement[1] = np.full(small.shape, 3.), np.full(large.shape, 4.)
    bridge.set_array_representation(replacement)

    bridge.update_source()

    assert source[0] is small
    assert source[1] is large
    np.testing.assert_array_equal(small, replacement[0])
    np.testing.assert_array_equal(large, replacement[1])
