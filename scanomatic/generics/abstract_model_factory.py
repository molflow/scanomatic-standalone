import copy
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from enum import Enum
from logging import Logger
from typing import (
    TYPE_CHECKING,
    Generic,
    Never,
    Optional,
    SupportsFloat,
    SupportsIndex,
    Type,
    TypeGuard,
    TypeVar,
    Union,
    cast,
)

from scanomatic.generics.model import Model
from scanomatic.io.logger import get_logger


class UnserializationError(ValueError):
    pass


FloatInput = str | bytes | bytearray | SupportsFloat | SupportsIndex


def float_list_serializer(
    enforce: Iterable[FloatInput] | None = None,
    serialize: object = None,
) -> list[FloatInput] | list[float] | str | None:
    if enforce is not None:
        if isinstance(enforce, str):
            try:
                return [float(m.strip()) for m in enforce.split(",")]
            except ValueError:
                raise UnserializationError(
                    "Could not parse '{0}' as float list".format(enforce),
                )
        items = list(enforce)
        if isinstance(enforce, list):
            if items and not items[-1]:
                items.pop()
            return [float(item) for item in items]
        return items

    elif serialize is not None:

        if isinstance(serialize, str):
            return serialize
        else:
            try:
                if isinstance(serialize, Iterable):
                    return ", ".join(str(e) for e in serialize)
                return str(serialize)
            except TypeError:
                return str(serialize)

    else:
        return None


def email_serializer(
    enforce: Sequence[str] | None = None,
    serialize: Sequence[str] | None = None,
) -> str:
    if enforce is not None:
        if isinstance(enforce, str):
            return enforce
        elif isinstance(enforce, Sequence):
            return ', '.join(enforce)

    elif serialize is not None:
        if isinstance(serialize, str):
            return serialize
        elif isinstance(serialize, list):
            return ", ".join(serialize)

    return ''


def _field_settings(value: object) -> dict[str, object]:
    if isinstance(value, Model):
        return {key: value[key] for key in value.keys()}
    if not isinstance(value, Mapping):
        raise TypeError("Expected a mapping for a model field")
    result: dict[str, object] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise TypeError("Expected a string model field name")
        result[key] = item
    return result


def _is_model_type(value: object) -> TypeGuard[type[Model]]:
    return isinstance(value, type) and issubclass(value, Model)


def _is_sequence_serializer(value: object) -> TypeGuard[tuple[type, ...]]:
    return isinstance(value, tuple) and all(isinstance(item, type) for item in value)


def _get_coordinates_and_items_to_validate(
    structure: tuple[type, ...],
    obj: object,
) -> Iterator[tuple[tuple[object, ...], object]]:
    if obj is None or obj is False and structure[0] is not bool:
        return

    if not isinstance(obj, Iterable):
        raise TypeError("Expected an iterable serialized field")
    is_next_to_leaf = len(structure) == 2
    iterator = iter(obj.items()) if isinstance(obj, dict) else enumerate(obj)

    try:
        for pos, item in iterator:
            if (
                is_next_to_leaf
                and not (
                    item is None or item is False and structure[1] is not bool
                )
            ):
                yield (pos, ), item
            elif not is_next_to_leaf:
                for coord, validation_item in (
                    _get_coordinates_and_items_to_validate(
                        structure[1:],
                        item
                    )
                ):
                    yield (pos,) + coord, validation_item
    except TypeError:
        pass


def _update_object_at(obj: object, coordinate: tuple[object, ...], value: object) -> None:
    pos, *rest = coordinate
    if isinstance(obj, list) and isinstance(pos, int):
        sequence = cast(list[object], obj)
        if rest:
            _update_object_at(sequence[pos], tuple(rest), value)
        else:
            sequence[pos] = value
    elif isinstance(obj, dict):
        mapping = cast(dict[object, object], obj)
        if rest:
            _update_object_at(mapping[pos], tuple(rest), value)
        else:
            mapping[pos] = value
    else:
        raise TypeError(f"Cannot update serialized field at {coordinate}")


def _toggle_tuple(structure: tuple[type, ...], obj: object, locked: bool) -> object:
    if obj is None or obj is False and structure[0] is not bool:
        return None
    if structure[0] is tuple:
        if not isinstance(obj, Iterable):
            raise TypeError("Expected an iterable for a tuple field")
        items = list(obj)
        if len(structure) > 2:
            items = [_toggle_tuple(structure[1:], item, locked) for item in items]
        return tuple(items) if locked else items
    if len(structure) > 2:
        if isinstance(obj, list):
            return [_toggle_tuple(structure[1:], item, locked) for item in obj]
        if isinstance(obj, dict):
            return {key: _toggle_tuple(structure[1:], item, locked) for key, item in obj.items()}
    return obj


SubFactoryDict = dict[Type[Model], Type["AbstractModelFactory"]]


ModelT = TypeVar("ModelT", bound=Model)


class AbstractModelFactory(Generic[ModelT]):
    _LOGGER = None
    if TYPE_CHECKING:
        MODEL: type[ModelT]
    else:
        MODEL = Model
    _SUB_FACTORIES: SubFactoryDict = {}
    STORE_SECTION_SERIALIZERS: Mapping[str, type | tuple[type, ...] | Callable[..., object]] = {}

    def __new__(cls, *args: object) -> Never:
        raise Exception("This class is static, can't be instantiated")

    @classmethod
    def get_logger(cls) -> Logger:
        if cls._LOGGER is None:
            cls._LOGGER = get_logger(cls.__name__)

        return cls._LOGGER

    @classmethod
    def get_default_model(cls) -> ModelT:
        defaults = {
            k: cls._SUB_FACTORIES[v].create()
            for k, v in
            cls.STORE_SECTION_SERIALIZERS.items()
            if _is_model_type(v) and v is not Model
        }
        return cls.MODEL(**defaults)

    @classmethod
    def verify_correct_model(cls, model: object) -> TypeGuard[ModelT]:
        if not isinstance(model, cls.MODEL):
            raise TypeError(
                f"Wrong model for factory {cls.MODEL} is not a {model}",
            )

        return True

    @classmethod
    def create(cls, **settings: object) -> ModelT:
        valid_keys = tuple(cls.get_default_model().keys())

        cls.drop_keys(settings, valid_keys)
        cls.enforce_serializer_type(
            settings,
            set(valid_keys).intersection(cls.STORE_SECTION_SERIALIZERS.keys()),
        )
        cls.populate_with_default_submodels(settings)
        return cls.MODEL(**settings)

    @classmethod
    def all_keys_valid(cls, keys: Iterable[object]) -> bool:
        expected = set(cls.get_default_model().keys())
        return (
            expected.issuperset(keys)
            and len(expected.intersection(keys)) > 0
        )

    @classmethod
    def drop_keys(
        cls,
        settings: dict[str, object],
        valid_keys: Sequence[str],
    ) -> None:
        keys = tuple(settings.keys())
        for key in keys:
            if key not in valid_keys:
                cls.get_logger().warning(
                    "Removing key \"{0}\" from {1} creation, since not among {2}".format(  # noqa: E501
                       key,
                       cls.MODEL,
                       tuple(valid_keys),
                    ),
                )
                del settings[key]

    @classmethod
    def enforce_serializer_type(cls, settings: dict[str, object], keys: Iterable[str] = ()) -> None:
        """Especially good for enums and Models

        :param settings:
        :param keys:
        :return:
        """

        def _enforce_model(factory: type[AbstractModelFactory], obj: object) -> Model | None:
            factories = tuple(
                f for f in list(cls._SUB_FACTORIES.values()) if f != factory
            )
            index = 0
            while True:
                if factory in list(cls._SUB_FACTORIES.values()):
                    try:
                        return factory.create(**_field_settings(obj))
                    except TypeError as e:
                        cls.get_logger().warning(
                            f"Could not use {factory} on key {obj} to create sub-class",  # noqa: E501
                        )
                        raise e

                if index < len(factories):
                    factory = factories[index]
                    index += 1
                else:
                    break

        def _enforce_other(dtype: type, obj: object) -> object:
            if obj is None or obj is False and dtype is not bool:
                return None
            elif (
                isinstance(dtype, type)
                and issubclass(dtype, AbstractModelFactory)
            ):
                if isinstance(obj, dtype.MODEL):
                    return obj
                else:
                    try:
                        return dtype.create(**_field_settings(obj))
                    except AttributeError:
                        cls.get_logger().error(
                            f"Contents mismatch between factory {dtype} and model data '{obj}'",  # noqa: E501
                        )
                        return obj
            try:
                return dtype(obj)
            except (AttributeError, ValueError, TypeError):
                try:
                    if not isinstance(obj, str) or not issubclass(dtype, Enum):
                        raise TypeError
                    return dtype[obj]
                except (AttributeError, KeyError, IndexError, TypeError):
                    cls.get_logger().error(
                        "Having problems enforcing '{0}' to be type '{1}' in supplied settings '{2}'.".format(  # noqa: E501
                            obj,
                            dtype,
                            settings,
                        ),
                    )
                    return obj

        for key in keys:
            if (
                key not in settings
                or settings[key] is None
                or key not in cls.STORE_SECTION_SERIALIZERS
            ):
                if key in settings and settings[key] is not None:
                    cls.get_logger().warning(
                        f"'{key}' ({settings[key]}) not enforced when loaded by {cls.__name__}",  # noqa: E501
                    )
                continue

            serializer = cls.STORE_SECTION_SERIALIZERS[key]
            if _is_sequence_serializer(serializer):

                ref_settings = copy.deepcopy(settings[key])
                settings[key] = _toggle_tuple(
                    serializer,
                    settings[key],
                    False,
                )
                dtype_leaf = serializer[-1]
                for coord, item in (
                    _get_coordinates_and_items_to_validate(
                        serializer,
                        ref_settings
                    )
                ):
                    if (
                        isinstance(dtype_leaf, type)
                        and issubclass(dtype_leaf, Model)
                    ):
                        _update_object_at(
                            settings[key],
                            coord,
                            _enforce_model(
                                cls._SUB_FACTORIES[dtype_leaf],
                                item,
                            )
                        )
                    else:
                        _update_object_at(
                            settings[key],
                            coord,
                            _enforce_other(dtype_leaf, item),
                        )

                settings[key] = _toggle_tuple(
                    serializer,
                    settings[key],
                    True,
                )

            elif not isinstance(serializer, (tuple, type)):
                settings[key] = serializer(
                    enforce=settings[key],
                )

            elif isinstance(serializer, type) and not isinstance(settings[key], serializer):
                dtype = serializer
                if (
                    isinstance(dtype, type)
                    and issubclass(dtype, Model)
                    and isinstance(settings[key], dict)
                ):
                    settings[key] = _enforce_model(
                        cls._SUB_FACTORIES[dtype],
                        settings[key],
                    )
                else:
                    settings[key] = _enforce_other(dtype, settings[key])
            # else it is already correct type

    @classmethod
    def to_dict(cls, model: Model) -> dict[str, object]:
        model_as_dict: dict[str, object] = {}
        for key in model.keys():
            if key not in cls.STORE_SECTION_SERIALIZERS:
                continue
            serializer = cls.STORE_SECTION_SERIALIZERS[key]
            value = model[key]
            if not isinstance(serializer, (tuple, type)):
                value = serializer(serialize=value)
            elif isinstance(value, Model):
                factory = cls._SUB_FACTORIES.get(type(value), AbstractModelFactory)
                value = factory.to_dict(value)
            elif _is_sequence_serializer(serializer):
                value = _toggle_tuple(serializer, value, False)
                leaf = serializer[-1]
                if issubclass(leaf, Model):
                    for coord, item in _get_coordinates_and_items_to_validate(serializer, value):
                        if not isinstance(item, Model):
                            raise TypeError(f"Expected a model in field {key}")
                        _update_object_at(value, coord, cls._SUB_FACTORIES[leaf].to_dict(item))
                value = _toggle_tuple(serializer, value, True)
            model_as_dict[key] = value
        return model_as_dict

    @classmethod
    def populate_with_default_submodels(cls, obj: dict[str, object] | Model) -> None:
        """Fill absent submodels using their factory defaults."""
        for key, serializer in cls.STORE_SECTION_SERIALIZERS.items():
            if isinstance(serializer, type) and issubclass(serializer, Model) and serializer in cls._SUB_FACTORIES:
                if key not in obj or obj[key] is None:
                    obj[key] = cls._SUB_FACTORIES[serializer].get_default_model()

    @classmethod
    def contains_model_type(
        cls,
        key: str,
    ) -> tuple[bool, Optional[Union[SubFactoryDict, tuple[type | SubFactoryDict, ...]]]]:
        type_def = cls.STORE_SECTION_SERIALIZERS.get(key)
        if type_def is None:
            return False, None
        elif _is_sequence_serializer(type_def):
            if Model in type_def:
                return True, tuple(
                    cls._SUB_FACTORIES if td is Model else td
                    for td in type_def
                )
            return (
                any(issubclass(td, Model) for td in type_def),
                tuple(
                    {td: cls._SUB_FACTORIES[td]}
                    if _is_model_type(td) else td for td in type_def
                )
            )
        elif isinstance(type_def, Type):
            if type_def is Model:
                return True, cls._SUB_FACTORIES
            elif issubclass(type_def, Model):
                return True, {type_def: cls._SUB_FACTORIES[type_def]}
        elif isinstance(type_def, Callable):
            return False, None
        return False, None


def rename_setting(
    settings: dict[str, object],
    old_name: str,
    new_name: str,
) -> None:
    if old_name in settings:
        if new_name not in settings:
            settings[new_name] = settings[old_name]
        del settings[old_name]
