"""CCC-data io.

Data structure for CCC-jsons
{
    CellCountCalibration.status:
        CalibrationEntryStatus,  # One of UnderConstruction, Active, Deleted
    CellCountCalibration.edit_access_token:
        string, # During CalibrationEntryStatus.UnderConstruction this is
                # needed to edit.
    CellCountCalibration.species:
        string,  # The species & possibly strain, combo of this and reference
                 # must be unique.
    CellCountCalibration.reference:
        string,  # Typically publication reference or contact info i.e. email
    CellCountCalibration.identifier:
        string,  # Unique ID of CCC
    CellCountCalibration.images:
        list,  # The images in sequence added, must correspond to order
               # in reference data (below)
        [
            {
            CCCImage.identifier: string,  # How to find the saved image
            CCCImage.plates:
                {
                int :  # plate index (get valid from fixture),
                    {
                    CCCPlate.grid_shape: (16, 24),
                        # Number of rows and columns of colonies on plate
                    CCCPlate.grid_cell_size: (52.5, 53.1),
                        # Number of pixels for each colony (yes is in decimal)
                    CCCPlate.compressed_ccc_data:
                        # Row, column info on CCC analysis of each colony
                        [
                            [
                                {
                                    CCCMeasurement.source_values:
                                        [123.1, 10.4, ...],
                                        # GS transf pixel transparencies
                                    CCCMeasurement.source_value_counts:
                                        [100, 1214, ...],
                                        # Num of corresponding pixels
                                    CCCMeasurement.cell_count: 300000
                                        # Num of cells (independent data)
                                },
                                ...
                            ],
                            ...
                        ],
                    }
                },
            CCCImage.grayscale_name: string,
            CCCImage.grayscale_source_values:
                [123, 2.14, ...],  # reference values
            CCCImage.grayscale_target_values:
                [123, 12412, ...], # Analysis values
            CCCImage.fixture: string,
            },
            ...
        ],
    CellCountCalibration.polynomial:
        {
            CCCPolynomial.power: int,
            CCCPolynomial.coefficients: [10, 0, 0, 0, 150, 0]
        },
        # Or None
    }
}

"""
import json
import os
import re
from collections.abc import Iterator, Mapping, Sequence
from enum import Enum
from glob import iglob
from typing import Annotated, Literal, TypeVar, overload
from uuid import uuid1

from pydantic import StringConstraints, TypeAdapter
from typing_extensions import NotRequired, TypedDict

from scanomatic.io.logger import get_logger
from scanomatic.io.paths import Paths

_logger = get_logger("CCC-data")


class CCCFormatError(Exception):
    pass


class CellCountCalibration(Enum):
    status = 0
    species = 1
    reference = 2
    identifier = 3
    images = 4
    polynomial = 6
    edit_access_token = 7


class CCCImage(Enum):
    identifier = 0
    plates = 1
    grayscale_name = 2
    grayscale_source_values = 3
    grayscale_target_values = 4
    fixture = 5
    marker_x = 6
    marker_y = 7


class CCCPlate(Enum):
    grid_shape = 0
    grid_cell_size = 1
    compressed_ccc_data = 2


class CCCMeasurement(Enum):
    source_values = 1
    source_value_counts = 2
    cell_count = 3


class CCCPolynomial(Enum):
    power = 0
    coefficients = 1


class CalibrationEntryStatus(Enum):
    UnderConstruction = 0
    Active = 1
    Deleted = 2


_RecordKey = Enum | int | tuple[int, int] | str
_Key = TypeVar("_Key")


class CalibrationPolynomial(dict[_RecordKey, object]):
    @overload
    def __getitem__(self, key: Literal[CCCPolynomial.power]) -> int: ...

    @overload
    def __getitem__(self, key: Literal[CCCPolynomial.coefficients]) -> Sequence[float]: ...

    @overload
    def __getitem__(self, key: _RecordKey) -> object: ...

    def __getitem__(self, key: _RecordKey) -> object:
        return super().__getitem__(key)


class CalibrationMeasurement(dict[_RecordKey, object]):
    @overload
    def __getitem__(self, key: Literal[CCCMeasurement.cell_count]) -> float: ...

    @overload
    def __getitem__(
        self, key: Literal[CCCMeasurement.source_values, CCCMeasurement.source_value_counts]
    ) -> Sequence[float]: ...

    @overload
    def __getitem__(self, key: _RecordKey) -> object: ...

    def __getitem__(self, key: _RecordKey) -> object:
        return super().__getitem__(key)


class CalibrationPlate(dict[_RecordKey, object]):
    @overload
    def __getitem__(self, key: Literal[CCCPlate.grid_shape]) -> Sequence[int] | None: ...

    @overload
    def __getitem__(self, key: Literal[CCCPlate.grid_cell_size]) -> Sequence[float] | None: ...

    @overload
    def __getitem__(
        self, key: Literal[CCCPlate.compressed_ccc_data]
    ) -> dict[tuple[int, int], CalibrationMeasurement]: ...

    @overload
    def __getitem__(self, key: _RecordKey) -> object: ...

    def __getitem__(self, key: _RecordKey) -> object:
        return super().__getitem__(key)


class CalibrationImage(dict[_RecordKey, object]):
    @overload
    def __getitem__(self, key: Literal[CCCImage.identifier]) -> str: ...

    @overload
    def __getitem__(
        self, key: Literal[CCCImage.grayscale_name, CCCImage.fixture]
    ) -> str | None: ...

    @overload
    def __getitem__(
        self,
        key: Literal[
            CCCImage.grayscale_source_values,
            CCCImage.grayscale_target_values,
            CCCImage.marker_x,
            CCCImage.marker_y,
        ],
    ) -> Sequence[float] | None: ...

    @overload
    def __getitem__(self, key: Literal[CCCImage.plates]) -> dict[int, CalibrationPlate]: ...

    @overload
    def __getitem__(self, key: _RecordKey) -> object: ...

    def __getitem__(self, key: _RecordKey) -> object:
        return super().__getitem__(key)


class CalibrationEntry(dict[_RecordKey, object]):
    @overload
    def __getitem__(
        self,
        key: Literal[
            CellCountCalibration.identifier,
            CellCountCalibration.species,
            CellCountCalibration.reference,
        ],
    ) -> str: ...

    @overload
    def __getitem__(self, key: Literal[CellCountCalibration.edit_access_token]) -> str | None: ...

    @overload
    def __getitem__(self, key: Literal[CellCountCalibration.images]) -> list[CalibrationImage]: ...

    @overload
    def __getitem__(self, key: Literal[CellCountCalibration.status]) -> CalibrationEntryStatus: ...

    @overload
    def __getitem__(
        self, key: Literal[CellCountCalibration.polynomial]
    ) -> CalibrationPolynomial | None: ...

    @overload
    def __getitem__(self, key: _RecordKey) -> object: ...

    def __getitem__(self, key: _RecordKey) -> object:
        return super().__getitem__(key)


def get_empty_ccc_entry(
    ccc_id: str,
    species: str,
    reference: str,
) -> CalibrationEntry:
    return CalibrationEntry({
        CellCountCalibration.identifier: ccc_id,
        CellCountCalibration.species: species,
        CellCountCalibration.reference: reference,
        CellCountCalibration.images: [],
        CellCountCalibration.edit_access_token: uuid1().hex,
        CellCountCalibration.polynomial: None,
        CellCountCalibration.status: CalibrationEntryStatus.UnderConstruction,
    })


def get_polynomal_entry(power: int, poly_coeffs: Sequence[float]) -> CalibrationPolynomial:
    return CalibrationPolynomial({
        CCCPolynomial.power: power,
        CCCPolynomial.coefficients: poly_coeffs,
    })


def validate_polynomial_format(polynomial: object) -> None:
    if isinstance(polynomial, Mapping):
        fields = dict(polynomial.items())
        power = fields.get(CCCPolynomial.power)
        coefficients = fields.get(CCCPolynomial.coefficients)
        if isinstance(power, int) and isinstance(coefficients, list) and len(coefficients) == power + 1:
            return
    raise ValueError(f"Invalid polynomial representation: {polynomial}")


def _get_new_image_identifier(ccc: CalibrationEntry) -> str:

    return "CalibIm_{0}".format(len(ccc[CellCountCalibration.images]))


def get_empty_image_entry(ccc: CalibrationEntry) -> CalibrationImage:
    return CalibrationImage({
        CCCImage.identifier: _get_new_image_identifier(ccc),
        CCCImage.plates: {},
        CCCImage.grayscale_name: None,
        CCCImage.grayscale_source_values: None,
        CCCImage.grayscale_target_values: None,
        CCCImage.marker_x: None,
        CCCImage.marker_y: None,
        CCCImage.fixture: None,
    })


# File keys carry the original enum class and member names. Validate this
# representation before exposing typed, mutable records to calibration code.
_MeasurementFile = TypedDict("_MeasurementFile", {
    "CCCMeasurement.cell_count": float,
    "CCCMeasurement.source_values": list[float],
    "CCCMeasurement.source_value_counts": list[float],
})
_ColonyKey = Annotated[str, StringConstraints(pattern=r"^\(\d+, \d+\)$")]
_PlateKey = Annotated[str, StringConstraints(pattern=r"^\d+$")]
_PlateFile = TypedDict("_PlateFile", {
    "CCCPlate.grid_shape": list[int] | None,
    "CCCPlate.grid_cell_size": list[float] | None,
    "CCCPlate.compressed_ccc_data": dict[_ColonyKey, _MeasurementFile],
})
_ImageFile = TypedDict("_ImageFile", {
    "CCCImage.identifier": str,
    "CCCImage.plates": dict[_PlateKey, _PlateFile],
    "CCCImage.fixture": str | None,
    "CCCImage.grayscale_name": str | None,
    "CCCImage.grayscale_source_values": list[float] | None,
    "CCCImage.grayscale_target_values": list[float] | None,
    "CCCImage.marker_x": NotRequired[list[float] | None],
    "CCCImage.marker_y": NotRequired[list[float] | None],
})
_PolynomialFile = TypedDict("_PolynomialFile", {
    "CCCPolynomial.power": int,
    "CCCPolynomial.coefficients": list[float],
})
_CalibrationFile = TypedDict("_CalibrationFile", {
    "CellCountCalibration.identifier": str,
    "CellCountCalibration.species": str,
    "CellCountCalibration.reference": str,
    "CellCountCalibration.edit_access_token": str | None,
    "CellCountCalibration.status": Literal[
        "CalibrationEntryStatus.Active", "CalibrationEntryStatus.Deleted",
        "CalibrationEntryStatus.UnderConstruction",
    ],
    "CellCountCalibration.images": list[_ImageFile],
    "CellCountCalibration.polynomial": _PolynomialFile | None,
})
_CALIBRATION_FILE = TypeAdapter(_CalibrationFile)


def parse_calibration_entry(data: Mapping[str, object]) -> CalibrationEntry | None:
    try:
        _CALIBRATION_FILE.validate_python(data, strict=True)
        decoded = _decode_dict(data)
    except (ValueError, CCCFormatError) as error:
        _logger.warning("Invalid calibration record: %s", error)
        return None

    entry = CalibrationEntry(decoded)
    polynomial = entry[CellCountCalibration.polynomial]
    if polynomial is not None:
        entry[CellCountCalibration.polynomial] = CalibrationPolynomial(polynomial)
    images = entry[CellCountCalibration.images]
    for i, raw_image in enumerate(images):
        image = images[i] = CalibrationImage(raw_image)
        plates = image[CCCImage.plates]
        for j, raw_plate in plates.items():
            plate = plates[j] = CalibrationPlate(raw_plate)
            measurements = plate[CCCPlate.compressed_ccc_data]
            for colony, measurement in measurements.items():
                measurements[colony] = CalibrationMeasurement(measurement)
    return entry


def parse_ccc(data: Mapping[str, object]) -> dict[_RecordKey, object] | None:
    decoded = _decode_dict(data)
    for ccc_data_type in CellCountCalibration:
        if ccc_data_type not in decoded:
            _logger.error(
                "Corrupt CCC-data, missing {0} in {1}".format(
                    ccc_data_type,
                    data,
                )
            )
            return None

    return decoded


__DECODABLE_ENUMS = {
    "CellCountCalibration": CellCountCalibration,
    "CalibrationEntryStatus": CalibrationEntryStatus,
    "CCCImage": CCCImage,
    "CCCMeasurement": CCCMeasurement,
    "CCCPlate": CCCPlate,
    "CCCPolynomial": CCCPolynomial,
}


def _decode_ccc_key(key: object) -> _RecordKey:
    if isinstance(key, str):
        if '.' in key:
            try:
                return _decode_ccc_enum(key)
            except (ValueError, CCCFormatError):
                return key
        else:
            coords = re.fullmatch(r'\((\d+), (\d+)\)', key)
            if coords:
                return int(coords[1]), int(coords[2])
            else:
                try:
                    return int(key)
                except ValueError:
                    return key
    raise CCCFormatError("{} not recognized".format(key))


def _decode_ccc_enum(value: str) -> Enum:
    enum_name, enum_value = value.split(".")
    try:
        return __DECODABLE_ENUMS[enum_name][enum_value]
    except (ValueError, KeyError):
        raise CCCFormatError("'{}' not a valid property of '{}'".format(
            enum_value,
            enum_name,
        ))


def _decode_val(v: object) -> object:
    if isinstance(v, dict):
        return _decode_dict(v)
    if isinstance(v, list):
        return [_decode_val(e) for e in v]
    if isinstance(v, tuple):
        return tuple(_decode_val(e) for e in v)
    elif isinstance(v, str):
        try:
            return _decode_ccc_enum(v)
        except (CCCFormatError, ValueError):
            return v
    else:
        return v


_TEXT_FIELDS = {
    CellCountCalibration.identifier, CellCountCalibration.reference,
    CellCountCalibration.species, CellCountCalibration.edit_access_token,
    CCCImage.identifier, CCCImage.grayscale_name, CCCImage.fixture,
}


def _decode_dict(d: Mapping[_Key, object]) -> dict[_RecordKey, object]:
    decoded = {}
    for key, value in d.items():
        field = _decode_ccc_key(key)
        if isinstance(field, str) or (field in _TEXT_FIELDS and isinstance(value, str)):
            decoded[field] = value
        else:
            decoded[field] = _decode_val(value)
    return decoded


def _encode_ccc_key(key: object) -> object:
    if isinstance(key, tuple):
        return str(key)
    elif isinstance(key, Enum):
        return _encode_ccc_enum(key)
    return key


def _encode_ccc_enum(key: object) -> str:
    if isinstance(key, Enum) and type(key) in __DECODABLE_ENUMS.values():
        return "{}.{}".format(str(key).split(".")[-2], key.name)
    else:
        raise CCCFormatError("'{}' not usable in CCC keys".format(key))


def _encode_val(v: object) -> object:
    if isinstance(v, dict):
        return _encode_dict(v)
    if isinstance(v, list):
        return [_encode_val(e) for e in v]
    if isinstance(v, tuple):
        return tuple(_encode_val(e) for e in v)
    else:
        try:
            return _encode_ccc_enum(v)
        except CCCFormatError:
            return v


def _encode_dict(d: Mapping[_Key, object]) -> dict[object, object]:
    return {_encode_ccc_key(k): _encode_val(v) for k, v in d.items()}


def save_ccc(data: CalibrationEntry) -> bool:
    identifier = data[CellCountCalibration.identifier]
    try:
        os.makedirs(
            os.path.dirname(Paths().ccc_file_pattern.format(identifier)),
        )
    except os.error:
        pass

    with open(Paths().ccc_file_pattern.format(identifier), 'w') as fh:
        json.dump(_encode_dict(data), fh)

    return True


def load_cccs() -> Iterator[CalibrationEntry]:

    for ccc_path in iglob(Paths().ccc_file_pattern.format("*")):

        with open(ccc_path, mode='r') as fh:
            try:
                data = json.load(fh)
            except ValueError:
                _logger.warning("JSON format corrupt in file '{}'".format(
                    ccc_path
                ))
                continue
        entry = parse_calibration_entry(data)
        if entry is None or not entry[CellCountCalibration.identifier]:
            _logger.error("Data file '{0}' is corrupt.".format(ccc_path))

        else:
            yield entry
