import warnings
from typing import Generic, ParamSpec, Self

P = ParamSpec("P")

_INSTANCES = {}
_INITED = {}


class Singleton:
    def __new__(cls, *args: object) -> Self:
        global _INSTANCES
        if cls not in _INSTANCES:
            if cls is Singleton:
                _INSTANCES[cls] = super(Singleton, cls).__new__(
                    Singleton,
                    *args,
                )
            else:
                _INSTANCES[cls] = super(Singleton, cls).__new__(cls)
        return _INSTANCES[cls]


class SingeltonOneInit(Singleton, Generic[P]):
    def __new__(cls, *args: object) -> Self:
        global _INITED
        instance = super(SingeltonOneInit, cls).__new__(cls)
        if instance not in _INITED:
            _INITED[instance] = False
        return instance

    def __init__(self, *args: P.args, **kwargs: P.kwargs) -> None:
        global _INITED
        if self not in _INITED or not _INITED[self]:
            self.__one_init__(*args, **kwargs)
            _INITED[self] = True

    def __one_init__(self, *args: P.args, **kwargs: P.kwargs) -> None:
        warnings.warn("One init not overwritten on {0}".format(type(self)))
