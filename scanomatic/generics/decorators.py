import datetime
import multiprocessing
import time
from collections.abc import Callable, Iterable, Mapping
from inspect import ismethod
from multiprocessing.synchronize import RLock
from threading import Thread
from typing import Concatenate, ParamSpec, TypeVar

from scanomatic.io.logger import get_logger

P = ParamSpec("P")
R = TypeVar("R")
T = TypeVar("T")


class UnknownLock(KeyError):
    pass


def _get_id_tuple(
    f: object,
    args: Iterable[object],
    kwargs: Mapping[str, object],
    mark: object = object(),
) -> tuple[int | str, ...]:
    ids: list[int | str] = [id(f), *(id(arg) for arg in args), id(mark)]
    for key, value in kwargs.items():
        ids.extend((key, id(value)))
    return tuple(ids)


def memoize(f: Callable[P, R]) -> Callable[P, R]:
    cache: dict[tuple[int | str, ...], R] = {}

    def memoized(*args: P.args, **kwargs: P.kwargs) -> R:
        key = _get_id_tuple(f, args, kwargs)
        if key not in cache:
            cache[key] = f(*args, **kwargs)
        return cache[key]
    return memoized


_TIME_LOGGER = get_logger("Time It")


def timeit(f: Callable[P, R]) -> Callable[P, R]:
    def timer(*args: P.args, **kwargs: P.kwargs) -> R:
        t = time.time()
        _TIME_LOGGER.info("Calling {0}".format(f))
        ret = f(*args, **kwargs)
        _TIME_LOGGER.info("Call to {0} lasted {1}".format(
            f,
            str(datetime.timedelta(seconds=time.time() - t)),
        ))
        return ret

    return timer


_PATH_LOCK: dict[object, RLock] = {}


def path_lock(f: Callable[P, R]) -> Callable[P, R]:
    path_index = 1 if ismethod(f) else 0

    def locking_wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        path = kwargs["path"] if "path" in kwargs else args[path_index]
        try:
            lock = _PATH_LOCK[path]
        except KeyError:
            raise UnknownLock(f"Path '{path}' not registered by {register_path_lock}")
        with lock:
            return f(*args, **kwargs)

    return locking_wrapper


def register_path_lock(path: str) -> None:
    _PATH_LOCK[path] = multiprocessing.RLock()


_TYPE_LOCK: dict[type, RLock] = {}


def register_type_lock(object_instance: object) -> None:
    _TYPE_LOCK[type(object_instance)] = multiprocessing.RLock()


def type_lock(f: Callable[Concatenate[T, P], R]) -> Callable[Concatenate[T, P], R]:
    def locking_wrapper(self: T, /, *args: P.args, **kwargs: P.kwargs) -> R:
        object_type = type(self)
        try:
            lock = _TYPE_LOCK[object_type]
        except KeyError:
            raise UnknownLock(f"{object_type} never registered by {register_type_lock}")
        with lock:
            try:
                return f(self, *args, **kwargs)
            except Exception:
                get_logger("Type Lock").critical(
                    f"Something failed attempting to call {f} with '{args}' as args and '{kwargs}' as kwargs"
                )
                raise

    return locking_wrapper


def threaded(f: Callable[P, object]) -> Callable[P, None]:
    def _threader(*args: P.args, **kwargs: P.kwargs) -> None:
        thread = Thread(target=f, args=args, kwargs=kwargs)
        thread.start()

    return _threader
