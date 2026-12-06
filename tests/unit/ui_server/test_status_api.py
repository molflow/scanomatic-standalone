from http import HTTPStatus
from types import SimpleNamespace

import pytest
from flask import Flask

from scanomatic.ui_server import status_api


@pytest.mark.parametrize('resource', ['server', 'queue', 'jobs', 'scanners'])
def test_status_is_unavailable_when_backend_is_offline(monkeypatch, resource):
    app = Flask(__name__)
    app.register_blueprint(status_api.blueprint, url_prefix='/api/status')
    monkeypatch.setattr(status_api, 'get_client', lambda: SimpleNamespace(online=False))

    response = app.test_client().get(f'/api/status/{resource}')

    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    payload = response.get_json()
    assert isinstance(payload, dict)
    assert payload['reason'] == 'System not ready'
