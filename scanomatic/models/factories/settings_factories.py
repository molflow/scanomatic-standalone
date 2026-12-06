import scanomatic.models.settings_models as settings_models
from scanomatic.generics.abstract_model_factory import (
    AbstractModelFactory,
    SubFactoryDict,
)
from scanomatic.io.power_manager import POWER_MANAGER_TYPE, POWER_MODES


class PowerManagerFactory(AbstractModelFactory[settings_models.PowerManagerModel]):
    MODEL = settings_models.PowerManagerModel
    STORE_SECTION_SERIALIZERS = {
        "type": POWER_MANAGER_TYPE,
        "number_of_sockets": int,
        "host": str,
        "password": str,
        "name": str,
        "verify_name": bool,
        "mac": str,
        "power_mode": POWER_MODES
    }


class RPCServerFactory(AbstractModelFactory[settings_models.RPCServerModel]):
    MODEL = settings_models.RPCServerModel
    STORE_SECTION_SERIALIZERS = {
        "port": int,
        "host": str,
        "admin": bool,
    }


class UIServerFactory(AbstractModelFactory[settings_models.UIServerModel]):
    MODEL = settings_models.UIServerModel
    STORE_SECTION_SERIALIZERS = {
        "port": int,
        "host": str,
        "master_key": str,
    }


class HardwareResourceLimitsFactory(
    AbstractModelFactory[settings_models.HardwareResourceLimitsModel],
):
    MODEL = settings_models.HardwareResourceLimitsModel
    STORE_SECTION_SERIALIZERS = {
        "memory_minimum_percent": float,
        "cpu_total_percent_free": float,
        "cpu_single_free": float,
        "cpu_free_count": int,
        "checks_pass_needed": int
    }


class MailFactory(AbstractModelFactory[settings_models.MailModel]):
    MODEL = settings_models.MailModel
    STORE_SECTION_SERIALIZERS = {
        "server": str,
        "user": str,
        "port": int,
        "password": str,
        "warn_scanning_done_minutes_before": float
    }


class PathsFactory(AbstractModelFactory[settings_models.PathsModel]):
    MODEL = settings_models.PathsModel
    STORE_SECTION_SERIALIZERS = {
        "projects_root": str,
    }



ScannerModels = str | list[str] | tuple[str, ...] | dict[str, str]


def _scanner_model_serializer(
    enforce: ScannerModels | None = None,
    serialize: ScannerModels | None = None,
) -> ScannerModels | None:
    return (
        (
            [serialize[name] for name in sorted(serialize.keys())]
            if isinstance(serialize, dict) else None
        )
        if serialize is not None else
        (
            enforce if not isinstance(enforce, tuple) else list(enforce)
        )
    )


class ApplicationSettingsFactory(AbstractModelFactory[settings_models.ApplicationSettingsModel]):
    MODEL = settings_models.ApplicationSettingsModel
    _SUB_FACTORIES: SubFactoryDict = {
        settings_models.PathsModel: PathsFactory,
        settings_models.HardwareResourceLimitsModel:
            HardwareResourceLimitsFactory,
        settings_models.PowerManagerModel: PowerManagerFactory,
        settings_models.RPCServerModel: RPCServerFactory,
        settings_models.UIServerModel: UIServerFactory,
        settings_models.MailModel: MailFactory,
    }

    STORE_SECTION_SERIALIZERS = {
        "power_manager": settings_models.PowerManagerModel,
        "rpc_server": settings_models.RPCServerModel,
        "ui_server": settings_models.UIServerModel,
        "hardware_resource_limits":
            settings_models.HardwareResourceLimitsModel,
        "mail": settings_models.MailModel,
        "paths": settings_models.PathsModel,
        "number_of_scanners": int,
        "scanner_name_pattern": str,
        "scan_program": str,
        "scan_program_version_flag": str,
        "computer_human_name": str,
        "scanner_models": _scanner_model_serializer
    }

    @classmethod
    def create(cls, **settings: object) -> settings_models.ApplicationSettingsModel:
        if 'versions' in settings:
            del settings['versions']
        return super().create(**settings)
