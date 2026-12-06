from collections.abc import Generator, Iterable, KeysView, Mapping
from itertools import chain


class Model(Mapping):
    _INITIALIZED = "_initialized"
    _RESERVED_WORDS = ('keys', 'values')
    _STR_PATTERN = "<{0} {1}={2}>"

    def __init__(self) -> None:
        content = [attribute for attribute in self]
        if content:
            fields, _ = zip(*content)

            if any(field in self._RESERVED_WORDS for field in fields):
                raise AttributeError(
                    "Attributes {0} are reserved and can't be defined".format(
                        self._RESERVED_WORDS,
                    ),
                )

            if any(k for k in fields if k.startswith("_")):
                raise AttributeError("Model attributes may not be hidden")

        self._set_initialized()

    def __iter__(self) -> Generator[tuple[str, object], None, None]:
        for attr, value in self.__dict__.items():
            if not attr.startswith("_"):
                yield attr, value

    def __setattr__(self, attr: str, value: object) -> None:
        if attr == Model._INITIALIZED:
            raise AttributeError(
                "Can't directly set model to initialized state",
            )
        elif self._is_initialized() and not hasattr(self, attr):
            raise AttributeError(
                "Can't add new attributes after initialization",
            )
        elif attr in self._RESERVED_WORDS:
            raise AttributeError("Can't set reserved words")
        else:
            self.__dict__[attr] = value

    def __contains__(self, item: object) -> bool:
        return item in self.__dict__

    def __getitem__(self, item: str) -> object:
        return getattr(self, item)

    def __setitem__(self, key: str, value: object) -> None:

        setattr(self, key, value)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Iterable):
            return False

        for key in self.keys():
            get_value = getattr(other, "__getitem__", None)
            if key not in other or not callable(get_value) or not (self[key] == get_value(key)):
                return False
        return True

    def __str__(self) -> str:

        classname = str(type(self)).split(".")[-1].rstrip("'>")
        value = None
        key = None

        for key in ("name", "id", "path"):
            if key in self and self[key]:
                value = self[key]
                break

        if value is None:

            for key in [
                key for key in self.keys()
                if key.endswith("id")
                or key.endswith("name")
            ]:
                if self[key]:
                    value = self[key]
                    break

        if value is None:
            key = None
            for key in self.keys():
                if self[key]:
                    value = self[key]
                    break

        return Model._STR_PATTERN.format(classname, key, value)

    def __len__(self) -> int:
        return len(tuple(self.keys()))

    def _set_initialized(self) -> None:
        self.__dict__[Model._INITIALIZED] = True

    def _is_initialized(self) -> bool:

        if Model._INITIALIZED not in self.__dict__:
            self.__dict__[Model._INITIALIZED] = False

        return self.__dict__[Model._INITIALIZED]

    def keys(self) -> KeysView[str]:
        return {key: None for key in self.__dict__ if not key.startswith("_") and key != "keys"}.keys()


class UnionModel(Model):
    _MODELS_KEY = "_models"

    def __init__(self, *models: Model) -> None:
        """UnionModel unifies several models referencing orignial models data

        **NOTE:** Model order takes presidence when getting and setting
        attributes"""
        self._models = models
        super(UnionModel, self).__init__()

    def __setattr__(self, attr: str, value: object) -> None:

        if attr == Model._INITIALIZED:
            raise AttributeError(
                "Can't directly set model to initialized state",
            )
        elif self._is_initialized() and not hasattr(self, attr):
            raise AttributeError(
                "Can't add new attributes after initialization",
            )
        elif not self._is_initialized() and attr == UnionModel._MODELS_KEY:
            self.__dict__[UnionModel._MODELS_KEY] = value
        elif attr in self._RESERVED_WORDS:
            raise AttributeError("Can't set reserved words")
        else:
            for model in self.__dict__[UnionModel._MODELS_KEY]:
                if attr in model:
                    setattr(model, attr, value)
                    return

    def __getattr__(self, item: str) -> object:
        for model in self.__dict__[UnionModel._MODELS_KEY]:
            if item in model:
                return getattr(model, item)

        raise AttributeError("Unknown attribute {0} in {1}".format(item, self))

    def __str__(self) -> str:
        classname = str(type(self)).split(".")[-1].rstrip("'>")
        key = "models"
        value = list(map(str, self.__dict__[UnionModel._MODELS_KEY]))
        return Model._STR_PATTERN.format(classname, key, value)

    def __contains__(self, item: object) -> bool:
        for model in self.__dict__[UnionModel._MODELS_KEY]:
            if item in model:
                return True
        return False

    def __dir__(self) -> list[str]:
        return list(self.keys())

    def keys(self) -> KeysView[str]:
        return dict.fromkeys(chain.from_iterable(model.keys() for model in self._models)).keys()


def assert_models_deeply_equal(a: object, b: object) -> None:
    if a is b:
        return
    elif a.__class__ is not b.__class__:
        raise ValueError(f'Model not equal types: {type(a)} != {type(b)}')

    assert isinstance(a, Model) and isinstance(b, Model), (
        f'Neither side is a model: {type(a).__name__} & {type(b).__name__}'
    )

    for key in a.keys():
        a_val = a[key]
        b_val = b[key]
        if isinstance(a_val, Model) or isinstance(b_val, Model):
            assert_models_deeply_equal(a_val, b_val)
        if a_val != b_val:
            raise ValueError(f"Model not equal on '{key}': {a_val} != {b_val}")
