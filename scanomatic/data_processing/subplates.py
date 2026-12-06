from __future__ import annotations

from collections.abc import Sequence
from typing import Optional, Union

import numpy as np

from . import mock_numpy_interface

PlateShape = Union[tuple[int, int], tuple[int, int, int]]


class SubPlates(mock_numpy_interface.NumpyArrayInterface):

    def __init__(
        self, data: np.ndarray, kernels: Sequence[np.ndarray | None] | None = None
    ) -> None:
        """This class puts an interchangeable subsampling level
        onto any applicable data.

        If no kernel is set the layer is transparent and the original
        data in its original conformation can be directly accessed.

        If a kernel is in place, that plate will become strided such
        that it will expose an array as it would have looked before
        it got interleaved into the current plate.

        The

        Parameters:
            data      An object holding several plates

            kernels         An array of kernels or None(s)

        """
        super().__init__(data)
        self.kernels = kernels

    @property
    def kernels(self) -> Sequence[np.ndarray | None] | None:
        return self._kernels

    @kernels.setter
    def kernels(self, kernels: Sequence[np.ndarray | None] | None) -> None:
        if kernels is not None:
            assert len(kernels) == len(self._data), (
                "Must have exactly as many kernels {0} as plates {1}".format(
                    len(kernels),
                    len(self._data),
                )
            )

            for i, kernel in enumerate(kernels):
                if kernel is not None:
                    assert kernel.sum() == 1, (
                        "All kernels must have exactly one true value "
                        "(kernel {0} has {1})".format(i, kernel.sum())
                    )

                    assert np.array([
                        p % k == 0 for p, k in zip(
                            self._data[0].shape[:2],
                            kernel.shape,
                        )
                    ]).all(), (
                        "Dimension missmatch between kernel and plate"
                        " ({0} not evenly divisable with {1})".format(
                            self._data.shape[:2],
                            kernel.shape,
                        )
                    )

        self._kernels = kernels

    def __getitem__(self, key: int | str | tuple[int | slice, ...]) -> np.ndarray | np.generic:
        plate = self._data[key]
        if self._kernels is None:
            return plate
        if not isinstance(key, int):
            raise TypeError("Select a plate by index when subsampling")
        kernel = self._kernels[key]
        if kernel is None:
            return plate

        else:
            kernel_d1, kernel_d2 = (v[0] for v in np.where(kernel))
            plate_shape: Optional[PlateShape] = None
            ravel_offset = None
            plate_strides: Optional[PlateShape] = None

            assert plate.ndim in (2, 3), (
                "Plate {0} has wrong number of dimensions {1}".format(
                    key,
                    plate.ndim,
                )
            )

            if plate.ndim == 2:
                ravel_offset = plate.shape[1] * kernel_d1 + kernel_d2
                plate_shape = (
                    plate.shape[0] // kernel.shape[0],
                    plate.shape[1] // kernel.shape[1],
                )
                plate_strides = (
                    plate.strides[0] * kernel.shape[0],
                    plate.strides[1] * kernel.shape[1],
                )

            elif plate.ndim == 3:
                ravel_offset = (
                    plate.shape[2] * plate.shape[1] * kernel_d1
                    + plate.shape[2] * kernel_d2
                )
                plate_shape = (
                    plate.shape[0] // kernel.shape[0],
                    plate.shape[1] // kernel.shape[1],
                    plate.shape[2],
                )
                plate_strides = (
                    plate.strides[0] * kernel.shape[0],
                    plate.strides[1] * kernel.shape[1],
                    plate.strides[2],
                )

            return np.lib.stride_tricks.as_strided(
                plate.ravel()[ravel_offset:],
                shape=plate_shape,
                strides=plate_strides,
            )
