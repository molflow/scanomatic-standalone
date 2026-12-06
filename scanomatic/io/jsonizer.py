import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, is_dataclass
from enum import Enum, unique
from pathlib import Path
from typing import TextIO, Type, TypeGuard, TypeVar, Union, overload

import numpy as np
from pydantic import TypeAdapter, ValidationError

from scanomatic.data_processing.pheno.state import PhenotyperSettings
from scanomatic.data_processing.phenotypes import PhenotypeDataType
from scanomatic.generics.model import Model, assert_models_deeply_equal
from scanomatic.io.logger import get_logger
from scanomatic.io.power_manager import POWER_MANAGER_TYPE, POWER_MODES
from scanomatic.models.analysis_model import COMPARTMENTS, MEASURES, VALUES
from scanomatic.models.compile_project_model import COMPILE_ACTION, FIXTURE
from scanomatic.models.factories.analysis_factories import (
    AnalysisFeaturesFactory,
    AnalysisModelFactory,
    GridModelFactory,
)
from scanomatic.models.factories.compile_project_factory import (
    CompileImageAnalysisFactory,
    CompileImageFactory,
    CompileProjectFactory,
)
from scanomatic.models.factories.features_factory import FeaturesFactory
from scanomatic.models.factories.fixture_factories import (
    FixtureFactory,
    FixturePlateFactory,
    GrayScaleAreaModelFactory,
)
from scanomatic.models.factories.rpc_job_factory import RPC_Job_Model_Factory
from scanomatic.models.factories.scanning_factory import (
    PlateDescriptionFactory,
    ScannerFactory,
    ScannerOwnerFactory,
    ScanningAuxInfoFactory,
    ScanningModelFactory,
)
from scanomatic.models.factories.settings_factories import (
    ApplicationSettingsFactory,
    HardwareResourceLimitsFactory,
    MailFactory,
    PathsFactory,
    PowerManagerFactory,
    RPCServerFactory,
    UIServerFactory,
)
from scanomatic.models.features_model import FeatureExtractionData
from scanomatic.models.rpc_job_models import JOB_STATUS, JOB_TYPE
from scanomatic.models.scanning_model import CULTURE_SOURCE, PLATE_STORAGE


class JSONSerializationError(ValueError):
    pass


class JSONDecodingError(JSONSerializationError):
    pass


class JSONEncodingError(JSONSerializationError):
    pass


_LOGGER = get_logger("Jsonizer")
CONTENT = "__CONTENT__"


MODEL_CLASSES: dict[str, Callable[..., Model]] = {
    # From analysis_factories.py
    "GridModel": GridModelFactory.create,
    "AnalysisModel": AnalysisModelFactory.create,
    "AnalysisFeatures": AnalysisFeaturesFactory.create,
    # From compile_project_factory.py
    "CompileImageModel": CompileImageFactory.create,
    "CompileInstructionsModel": CompileProjectFactory.create,
    "CompileImageAnalysisModel": CompileImageAnalysisFactory.create,
    # From features_factory.py
    "FeaturesModel": FeaturesFactory.create,
    # From fixture_factories.py
    "FixturePlateModel": FixturePlateFactory.create,
    "GrayScaleAreaModel": GrayScaleAreaModelFactory.create,
    "FixtureModel": FixtureFactory.create,
    # From rpc_job_factory.py
    "RPCjobModel": RPC_Job_Model_Factory.create,
    # From scanning_factory.py
    "PlateDescription": PlateDescriptionFactory.create,
    "ScanningAuxInfoModel": ScanningAuxInfoFactory.create,
    "ScanningModel": ScanningModelFactory.create,
    "ScannerOwnerModel": ScannerOwnerFactory.create,
    "ScannerModel": ScannerFactory.create,
    # From settings_factories.py
    "PowerManagerModel": PowerManagerFactory.create,
    "RPCServerModel": RPCServerFactory.create,
    "UIServerModel": UIServerFactory.create,
    "HardwareResourceLimitsModel": HardwareResourceLimitsFactory.create,
    "MailModel": MailFactory.create,
    "PathsModel": PathsFactory.create,
    "ApplicationSettingsModel": ApplicationSettingsFactory.create,
}


T = TypeVar('T')


def _registered_type(name: object, registry: Mapping[str, T], kind: str) -> T:
    if isinstance(name, str) and name in registry:
        return registry[name]
    msg = f"'{name}' is not a recognized {kind}"
    _LOGGER.error(msg)
    raise JSONDecodingError(msg)


def _is_object(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def decode_model(obj: dict[str, object]) -> Model:
    name = obj.get(SOMSerializers.MODEL.encoding)
    creator = _registered_type(name, MODEL_CLASSES, "model")
    content = obj.get(CONTENT)
    if not _is_object(content):
        raise JSONDecodingError(f"Serialized model {name} has no content object")

    try:
        return creator(**{
            k: object_hook(v) if _is_object(v) else v
            for k, v in content.items()
        })
    except (TypeError, AttributeError):
        msg = f"Serialized model {name} couldn't parse content: {content}"  # noqa: E501
        _LOGGER.exception(msg)
        raise JSONDecodingError(msg)


ENUM_CLASSES: dict[str, Type[Enum]] = {
    "COMPARTMENTS": COMPARTMENTS,
    "VALUES": VALUES,
    "MEASURES": MEASURES,
    "JOB_TYPE": JOB_TYPE,
    "JOB_STATUS": JOB_STATUS,
    "COMPILE_ACTION": COMPILE_ACTION,
    "FIXTURE": FIXTURE,
    "FeatureExtractionData": FeatureExtractionData,
    "PLATE_STORAGE": PLATE_STORAGE,
    "CULTURE_SOURCE": CULTURE_SOURCE,
    "POWER_MANAGER_TYPE": POWER_MANAGER_TYPE,
    "POWER_MODES": POWER_MODES,
    "PhenotypeDataType": PhenotypeDataType,
}


def decode_enum(obj: dict[str, object]) -> Enum:
    e = _registered_type(obj.get(SOMSerializers.ENUM.encoding), ENUM_CLASSES, "enum")
    content = obj.get(CONTENT)
    if not isinstance(content, str):
        msg = f"'{content}' is not one of the allowed string values for {type(e).__name__}"  # noqa: E501
        _LOGGER.error(msg)
        raise JSONDecodingError(msg)
    try:
        return e[content]
    except KeyError:
        msg = f"'{content}' is not a recognized enum value of {type(e).__name__}"  # noqa: E501
        _LOGGER.error(msg)
        raise JSONDecodingError(msg)


def decode_array(obj: dict[str, object]) -> np.ndarray:
    name = obj.get(SOMSerializers.ARRAY.encoding)
    if not isinstance(name, str):
        raise JSONDecodingError(f"Expected a dtype name, got {name!r}")
    try:
        dtype = np.dtype(name)
    except TypeError:
        msg = f"'{name}' is not a recognized array type"
        _LOGGER.error(msg)
        raise JSONDecodingError(msg)
    try:
        content = obj[CONTENT]
    except KeyError:
        msg = "Array data missing from serialized object"
        _LOGGER.error(msg)
        raise JSONDecodingError(msg)
    try:
        return np.array(content, dtype=dtype)
    except TypeError:
        msg = f"Array could not be created with {dtype}"
        _LOGGER.error(msg)
        raise JSONDecodingError(msg)


DATA_CLASSES = {"PhenotyperSettings": TypeAdapter(PhenotyperSettings)}


def decode_dataclass(obj: dict[str, object]) -> PhenotyperSettings:
    name = obj.get(SOMSerializers.DATACLASS.encoding)
    adapter = _registered_type(name, DATA_CLASSES, "dataclass")
    try:
        return adapter.validate_python(obj.get(CONTENT), extra="forbid")
    except ValidationError as error:
        raise JSONDecodingError(f"Invalid content for dataclass {name}") from error


DecodedRecord = Model | Enum | np.ndarray | PhenotyperSettings
Creator = Callable[[dict[str, object]], DecodedRecord]


@unique
class SOMSerializers(Enum):
    MODEL = ("__MODEL__", decode_model)
    ENUM = ("__ENUM__", decode_enum)
    ARRAY = ("__ARRAY__", decode_array)
    DATACLASS = ("__DATACLASS__", decode_dataclass)

    @property
    def encoding(self) -> str:
        return self.value[0]

    @property
    def decoder(self) -> Creator:
        return self.value[1]


class SOMEncoder(json.JSONEncoder):
    def default(self, o: object) -> object:
        name = type(o).__name__
        if isinstance(o, Model):
            if name not in MODEL_CLASSES:
                msg = f"'{name}' not a recognized serializable model"
                _LOGGER.error(msg)
                raise JSONEncodingError(msg)
            return {
                SOMSerializers.MODEL.encoding: name,
                CONTENT: {k: o[k] for k in o.keys()},
            }
        if isinstance(o, Enum):
            if name not in ENUM_CLASSES:
                msg = f"'{name}' not a recognized serializable enum"
                _LOGGER.error(msg)
                raise JSONEncodingError(msg)
            return {
                SOMSerializers.ENUM.encoding: name,
                CONTENT: o.name,
            }
        if isinstance(o, np.ndarray):
            return {
                SOMSerializers.ARRAY.encoding: o.dtype.name,
                CONTENT: np.asarray(o).tolist()
            }
        if is_dataclass(o) and not isinstance(o, type):
            if name not in DATA_CLASSES:
                msg = f"'{name}' not a recognized serializable dataclass"
                _LOGGER.error(msg)
                raise JSONEncodingError(msg)
            return {
                SOMSerializers.DATACLASS.encoding: name,
                CONTENT: asdict(o),
            }
        if isinstance(o, bytes):
            return o.decode()
        return super().default(o)


def dumps(o: object) -> str:
    return json.dumps(o, cls=SOMEncoder)


def object_hook(obj: dict[str, object]) -> dict[str, object] | DecodedRecord:
    for special in SOMSerializers:
        if special.encoding in obj:
            return special.decoder(obj)
    return obj


def loads(s: Union[str, bytes]) -> object:
    return json.loads(s, object_hook=object_hook)


CopyT = TypeVar('CopyT', bound=DecodedRecord | None)


def loads_model(source: str | bytes, model_type: type[T]) -> T:
    value = loads(source)
    if not isinstance(value, model_type):
        raise JSONDecodingError(f"Expected {model_type.__name__}, got {type(value).__name__}")
    return value


@overload
def copy(o: CopyT) -> CopyT: ...


@overload
def copy(o: object) -> object: ...


def copy(o: object) -> object:
    return loads(dumps(o))


def load(path: Union[str, Path]) -> object:
    if isinstance(path, str):
        path = Path(path)
    try:
        return loads(path.read_text())
    except (IOError, json.JSONDecodeError):
        _LOGGER.warning(
            f"Attempted to load model from '{path}', but failed",
        )
        return None


def load_first(path: Union[str, Path]) -> object:
    content = load(path)
    if isinstance(content, list):
        if len(content) > 0:
            return content[0]
        return None
    return content


def load_models(path: str | Path, model_type: type[T]) -> list[T]:
    value = load(path)
    if value is None:
        return []
    if not isinstance(value, list):
        raise JSONDecodingError(f"Expected a list in {path}")
    models: list[T] = []
    for item in value:
        if not isinstance(item, model_type):
            raise JSONDecodingError(f"Expected {model_type.__name__} in {path}, got {type(item).__name__}")
        models.append(item)
    return models


def load_first_model(path: str | Path, model_type: type[T]) -> T | None:
    """Read one model from a standalone file or the first entry in a list."""
    value = load_first(path)
    if isinstance(value, model_type):
        return value
    if value is not None:
        _LOGGER.warning(f"Expected {model_type.__name__} in {path}, got {type(value).__name__}")
    return None


def _merge(model: Model, update: object) -> bool:
    for key in model.keys():
        item = model[key]
        if item.__class__ is update.__class__:
            model[key] = update
            return True
        elif isinstance(item, Model):
            if _merge(item, update):
                return True
    return False


def merge_into(
    model: object,
    update: object,
) -> object:
    """Merges update with or into the model.

    There's currently a limitation that when the update
    is a list, it simply replaces model without checking
    if there's a reasonable type match. The feature is
    needed to cover all type cases, but should not be
    in use in the code.
    """
    if isinstance(update, Sequence):
        _LOGGER.warning(
            f"Mergining {update} into {model} not implemented."
            " Will simply replace."
        )
        return update
    elif isinstance(model, Sequence) and not isinstance(model, Model):
        ret = []
        merged = False
        for m in model:
            if merged:
                ret.append(m)
            elif m.__class__ is update.__class__:
                ret.append(update)
                merged = True
            else:
                merged = isinstance(m, Model) and _merge(m, update)
                ret.append(m)
        return ret
    elif model is None or model.__class__ is update.__class__:
        return update
    elif not isinstance(model, Model) or not _merge(model, update):
        _LOGGER.warning(
            f"Attempted to update {model} with {update}, but found no matching part of the model",  # noqa: E501
        )
    return model


def dump(
    model: object,
    path: Union[str, Path],
    merge: bool = False,
) -> bool:
    if merge:
        model = merge_into(load(path), model)
    try:
        with open(path, 'w') as fh:
            fh.write(dumps(model))
    except IOError:
        _LOGGER.exception(f'Could not save {model} to: {path}')
        return False
    return True


def dump_to_stream(
    model: Model,
    stream: TextIO,
    as_if_appending: bool = False,
) -> None:
    if as_if_appending:
        stream.seek(0)
        contents = stream.read().strip()
        if contents:
            previous = loads(contents)
        else:
            previous = []
        if not isinstance(previous, list):
            previous = [previous]
        previous = [*previous, model]
        stream.seek(0)
        stream.write(dumps(previous))
    else:
        stream.write(dumps(model))


def _models_equal(a: object, b: object) -> bool:
    try:
        assert_models_deeply_equal(a, b)
        return True
    except (ValueError, AssertionError):
        return False


def _purge(
    original: object,
    model: Model,
    equality: Callable[[Model, Model], bool],
) -> object:
    if isinstance(original, list):
        return [
            _purge(item, model, equality) for item in original
            if not isinstance(item, Model) or not equality(item, model)
        ]
    elif isinstance(original, tuple):
        return tuple(
            _purge(item, model, equality) for item in original
            if not isinstance(item, Model) or not equality(item, model)
        )
    elif isinstance(original, Model):
        if equality(original, model):
            return None
        elif original.__class__ is not model.__class__:
            for key in original.keys():
                original[key] = _purge(original[key], model, equality)
    return original


def purge(
    model: Model,
    path: Union[str, Path],
    equality: Callable[[Model, Model], bool] = _models_equal,
) -> bool:
    try:
        original = load(path)
    except IOError:
        return False

    updated = _purge(original, model, equality)
    if _models_equal(updated, original):
        return False
    else:
        with open(path, 'w') as fh:
            fh.write(dumps(updated))
        return True
