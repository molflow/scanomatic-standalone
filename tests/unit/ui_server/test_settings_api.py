from unittest.mock import Mock

import pytest
from flask import Flask

from scanomatic.io.power_manager import POWER_MANAGER_TYPE
from scanomatic.models.factories.settings_factories import ApplicationSettingsFactory
from scanomatic.ui_server import settings_api


def test_settings_form_numbers_are_typed_and_invalid_updates_are_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = ApplicationSettingsFactory.create()
    config = Mock(
        application_settings=settings,
        power_manager=settings.power_manager,
        mail=settings.mail,
    )
    monkeypatch.setattr(settings_api, 'Config', lambda: config)
    app = Flask(__name__)
    settings_api.add_routes(app)
    client = app.test_client()
    power = dict(sockets="4", host="", mac="", name="", password="", type="notInstalled")
    payload = dict(
        number_of_scanners="0",
        computer_human_name="Development",
        power_manager=power,
        mail=dict(warn_scanning_done_minutes_before="30"),
    )

    assert client.post('/api/settings', json=payload).status_code == 200
    assert config.number_of_scanners == 0
    assert config.power_manager.number_of_sockets == 4
    assert config.power_manager.type is POWER_MANAGER_TYPE.notInstalled
    assert config.mail.warn_scanning_done_minutes_before == 30
    config.save_current_settings.assert_called_once()

    power.update(type="unknown", sockets="2")
    response = client.post('/api/settings', json=payload)
    assert response.status_code == 400
    assert "power_manager.type" in response.get_data(as_text=True)
    assert config.power_manager.number_of_sockets == 4
    config.save_current_settings.assert_called_once()
