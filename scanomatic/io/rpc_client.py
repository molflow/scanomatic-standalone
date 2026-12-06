import enum
import socket
import xmlrpc.client
from collections.abc import Callable
from http.client import CannotSendRequest, ResponseNotReady
from subprocess import Popen
from types import GeneratorType
from typing import Literal, Optional, TypeVar, overload

from pydantic import ConfigDict, TypeAdapter, with_config
from typing_extensions import NotRequired, TypedDict

import scanomatic.io.app_config as app_config
from scanomatic.io.logger import get_logger


@with_config(ConfigDict(extra="allow"))
class _JobStatus(TypedDict, total=False):
    type: str
    label: str | None
    log_file: str | None


@with_config(ConfigDict(extra="allow"))
class _ScannerOwner(TypedDict, total=False):
    pid: int


@with_config(ConfigDict(extra="allow"))
class _ScannerStatus(TypedDict):
    scanner_name: str
    socket: int
    owner: NotRequired[_ScannerOwner | None]


@with_config(ConfigDict(extra="allow"))
class _PowerManagerInfo(TypedDict, total=False):
    host: str | None


_Key = TypeVar("_Key")
_Value = TypeVar("_Value")


@overload
def sanitize_communication(obj: bool | None) -> bool: ...


@overload
def sanitize_communication(obj: str | bool | None) -> str | bool: ...


@overload
def sanitize_communication(obj: dict[_Key, _Value]) -> dict[str, object]: ...


@overload
def sanitize_communication(obj: list[dict[str, object]]) -> list[dict[str, object]]: ...


@overload
def sanitize_communication(obj: tuple[str, ...]) -> tuple[str, ...]: ...


@overload
def sanitize_communication(obj: tuple[object, ...]) -> tuple[object, ...]: ...


@overload
def sanitize_communication(obj: object) -> object: ...


def sanitize_communication(obj: object) -> object:
    if isinstance(obj, dict):
        return {str(k): sanitize_communication(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [sanitize_communication(v) for v in obj]
    if isinstance(obj, (tuple, GeneratorType)):
        return tuple(sanitize_communication(v) for v in obj)
    if isinstance(obj, set):
        return {sanitize_communication(v) for v in obj}
    if isinstance(obj, enum.Enum):
        return obj.name
    return False if obj is None else obj


_STATUS_REPLY = TypeAdapter(dict[str, object])
_QUEUE_STATUS_REPLY = TypeAdapter(list[dict[str, object]])
_JOB_STATUS_REPLY = TypeAdapter(list[_JobStatus])
_SCANNER_STATUS_REPLY = TypeAdapter(list[_ScannerStatus])
_POWER_MANAGER_INFO_REPLY = TypeAdapter(_PowerManagerInfo)
_FIXTURES_REPLY = TypeAdapter(list[str])
_CREATE_COMPILE_PROJECT_JOB_REPLY = TypeAdapter(str | Literal[False])


def get_client() -> "_ClientProxy":
    config = app_config.Config()
    port = config.rpc_server.port
    host = config.rpc_server.host
    user_id = config.rpc_server.admin
    assert isinstance(port, int), "RPC Server port not known"
    assert isinstance(host, str), "RPC Server host not known"
    assert isinstance(user_id, str), "RPC Client user id not known"
    return _ClientProxy(host, port, user_id)


class _ClientProxy:
    def __init__(self, host: str, port: int, user_id: str) -> None:

        self._logger = get_logger("Client Proxy")
        self._user_id = user_id
        self._admin_methods = (
            'get_power_manager_info',
            'communicate',
            'create_feature_extract_job',
            'create_compile_project_job',
            'create_analysis_job',
            'create_scanning_job',
            'restart',
            'shutdown',
            'request_scanner_opteration',
            'remove_from_queue',
            'flush_queue',
            'reestablish_process',
        )

        self._client = None
        self._host = None
        self._port = None

        self.host = host
        self.port = port

    def launch_local(self) -> None:
        if self.online is False and self.local:
            self._logger.info("Launching new local server")
            Popen(["scan-o-matic_server"])
        else:
            self._logger.warning(
                "Can't launch because server is {0}".format(
                    ['not local', 'online'][self.online],
                )
            )

    def get_status(self) -> dict[str, object]:
        return _STATUS_REPLY.validate_python(self.__getattr__("get_status")(), strict=True)

    def get_queue_status(self) -> list[dict[str, object]]:
        return _QUEUE_STATUS_REPLY.validate_python(self.__getattr__("get_queue_status")(), strict=True)

    def get_job_status(self) -> list[_JobStatus]:
        return _JOB_STATUS_REPLY.validate_python(self.__getattr__("get_job_status")(), strict=True)

    def get_scanner_status(self) -> list[_ScannerStatus]:
        return _SCANNER_STATUS_REPLY.validate_python(self.__getattr__("get_scanner_status")(), strict=True)

    def get_power_manager_info(self) -> _PowerManagerInfo:
        return _POWER_MANAGER_INFO_REPLY.validate_python(self.__getattr__("get_power_manager_info")(), strict=True)

    def get_fixtures(self) -> list[str]:
        return _FIXTURES_REPLY.validate_python(self.__getattr__("get_fixtures")(), strict=True)

    def create_compile_project_job(self, payload: dict[str, object]) -> str | Literal[False]:
        return _CREATE_COMPILE_PROJECT_JOB_REPLY.validate_python(self.__getattr__("create_compile_project_job")(payload), strict=True)

    def __getattr__(self, key: str) -> Callable[..., object]:
        if key in self._allowed_methods() and self._client is not None:
            m = self.user_id_decorator(getattr(self._client, key), key)
            m.__doc__ = (
                str(self._client.system.methodHelp(key)) +
                ["", "\n\nNOTE: user_id is already supplied"][
                    self._user_id is not None
                ]
            )
            return m
        raise AttributeError(f"Client doesn't support attribute {key}")

    def __dir__(self) -> list[str]:
        return list(self._allowed_methods())

    def _setupClient(self) -> None:
        if (self._host is None or self._port is None):
            self._client = None
            self._logger.info("No client active")
        else:
            address = "{0}:{1}/".format(self._host, self._port)
            self._logger.info("Communicates with '{0}'".format(address))
            self._client = xmlrpc.client.ServerProxy(address)

    def user_id_decorator(
        self, f: Callable[..., object], method_name: str
    ) -> Callable[..., object]:

        def _wrapped(*args: object, **kwargs: object) -> object:

            if self._user_id is not None:
                args = (self._user_id,) + args

            args = sanitize_communication(args)
            kwargs = sanitize_communication(kwargs)

            try:
                return f(*args, **kwargs)
            except xmlrpc.client.Fault:
                self._logger.critical(
                    "Failed to communicate with {}({}, **{})".format(
                        method_name,
                        args,
                        kwargs,
                    ),
                )
                raise

        return _wrapped

    def _allowed_methods(self) -> tuple[str, ...]:

        ret: tuple[str, ...] = tuple()

        if not (
            self._client is None
            or hasattr(self._client, "system") is False
        ):

            try:
                methods = self._client.system.listMethods()
                if not isinstance(methods, (tuple, list)):
                    raise ValueError("RPC system.listMethods must return an array")
                ret = tuple(
                    v for v in methods
                    if isinstance(v, str) and not v.startswith("system.")
                    and not (self._user_id is None and v in self._admin_methods)
                )
            except socket.error:
                self._logger.warning("Connection Refused for '{0}:{1}'".format(
                    self.host,
                    self.port,
                ))
                return ("launch_local",)

        return ret

    @property
    def working_on_job_or_has_queue(self) -> bool:
        return (
            self.online
            and bool(self.get_job_status() or self.get_queue_status())
        )

    @property
    def online(self) -> bool:
        if self._client is not None:
            try:
                return bool(dir(self._client.system.listMethods()))
            except (socket.error, CannotSendRequest, ResponseNotReady):
                return False
        return False

    @property
    def local(self) -> bool:
        if self.host is None:
            return False
        return "127.0.0.1" in self.host or "localhost" in self.host

    @property
    def host(self) -> Optional[str]:
        return self._host

    @host.setter
    def host(self, value: str) -> None:
        if not isinstance(value, str):
            value = str(value)

        value = "{0}{1}".format(
            ['', 'http://'][not value.startswith('http://')],
            value,
        )

        self._host = value
        self._setupClient()

    @property
    def port(self) -> int | None:
        return self._port

    @port.setter
    def port(self, value: int) -> None:
        self._port = value
        self._setupClient()
