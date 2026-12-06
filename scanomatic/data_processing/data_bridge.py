from collections.abc import Mapping, MutableMapping, Sequence
from typing import Generic, TypeVar

import numpy as np

from . import mock_numpy_interface

PlateKey = TypeVar('PlateKey')
CompartmentKey = TypeVar('CompartmentKey')
MeasureKey = TypeVar('MeasureKey')

FeatureCell = Mapping[CompartmentKey, MutableMapping[MeasureKey, float]]
FeaturePlates = Mapping[
    PlateKey, Sequence[Sequence[FeatureCell[CompartmentKey, MeasureKey]]]
]


class Data_Bridge(
    mock_numpy_interface.NumpyArrayInterface,
    Generic[PlateKey, CompartmentKey, MeasureKey],
):

    def __init__(
        self,
        source: np.ndarray | FeaturePlates[PlateKey, CompartmentKey, MeasureKey],
        **kwargs: object,
    ) -> None:
        """The data structure is expected to be convertable into
        a four dimensional array where dimensions are as follows:

            1:   Plate
            2,3: Positional Coordinates
            4:   Data Measure

        For importing primary analysis data, this means that measures
        for the different compartments will be enumerated after each other
        along the 4th dimension as they come.

        """

        self._time_index = None
        self._source = source
        super().__init__(self._create_array_representation(**kwargs))

    def _create_array_representation(self, **kwargs: object) -> np.ndarray:

        if isinstance(self._source, np.ndarray):
            return self._source.copy()

        elif isinstance(self._source, Mapping):
            plates = [
                [
                    [
                        [value for compartment in cell.values() for value in compartment.values()]
                        for cell in row
                    ]
                    for row in plate
                ]
                for plate in self._source.values()
            ]
            return np.array(plates)

        else:

            raise Exception(
                "Unknown data format {0}".format(type(self._source)))

    def update_source(self) -> None:
        """Write the current array values back into the original containers."""
        if isinstance(self._source, np.ndarray):
            for index, plate in enumerate(self._source):
                plate[...] = self._data[index]
            return

        for plate_index, plate in enumerate(self._source.values()):
            for row_index, row in enumerate(plate):
                for column_index, cell in enumerate(row):
                    values = iter(self._data[plate_index, row_index, column_index])
                    for measures in cell.values():
                        for measure in measures:
                            measures[measure] = next(values)

    def get_source(self) -> np.ndarray | FeaturePlates[PlateKey, CompartmentKey, MeasureKey]:
        """Returns a reference to the source"""

        return self._source

    def get_as_array(self) -> np.ndarray:
        """Returns the data as a normalisations compatible array"""
        return self._data

    def set_array_representation(self, array: np.ndarray) -> None:
        """Method for overwriting the array representation of the data"""
        if array.shape == self._data.shape:
            self._data = array
        else:
            raise Exception(
                "New representation must match current shape: {0}".format(
                    self._data.shape,
                ),
            )
