from flask import Flask, Response, jsonify, request
from pydantic import BaseModel, Field, ValidationError, field_validator

from scanomatic.io.app_config import Config
from scanomatic.io.power_manager import POWER_MANAGER_TYPE
from scanomatic.models.validators.validate import get_invalid_names, validate

from .general import json_abort


class PowerManagerUpdate(BaseModel):
    sockets: int
    host: str
    mac: str | None
    name: str
    password: str
    type: POWER_MANAGER_TYPE | None = None

    @field_validator('type', mode='before')
    @classmethod
    def parse_type_name(cls, value: object) -> POWER_MANAGER_TYPE:
        if isinstance(value, str) and value in POWER_MANAGER_TYPE.__members__:
            return POWER_MANAGER_TYPE[value]
        raise ValueError("Unknown power manager type")


class MailUpdate(BaseModel):
    warn_scanning_done_minutes_before: float


class SettingsUpdate(BaseModel):
    number_of_scanners: int = Field(ge=0)
    power_manager: PowerManagerUpdate
    computer_human_name: str
    mail: MailUpdate


def add_routes(app: Flask) -> None:

    @app.route("/api/settings", methods=['post'])
    def _settings_api() -> Response:
        try:
            update = SettingsUpdate.model_validate(
                request.get_json(silent=True, force=True) or request.values
            )
        except ValidationError as error:
            fields = ['.'.join(map(str, item['loc'])) for item in error.errors()]
            return json_abort(400, reason=f"Bad data for {fields}")

        app_conf = Config()
        app_conf.number_of_scanners = update.number_of_scanners
        power = app_conf.power_manager
        power.number_of_sockets = update.power_manager.sockets
        power.host = update.power_manager.host
        power.mac = update.power_manager.mac
        power.name = update.power_manager.name
        power.password = update.power_manager.password
        if update.power_manager.type is not None:
            power.type = update.power_manager.type
        app_conf.computer_human_name = update.computer_human_name
        app_conf.mail.warn_scanning_done_minutes_before = update.mail.warn_scanning_done_minutes_before
        settings = app_conf.application_settings
        if validate(settings):
            app_conf.save_current_settings()
        else:
            bad_data = list(get_invalid_names(settings))
            return json_abort(400, reason="Bad data for {0}".format(bad_data))
        return jsonify()
