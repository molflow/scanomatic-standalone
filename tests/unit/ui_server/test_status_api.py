from http import HTTPStatus
from types import SimpleNamespace

import pytest
from flask import Flask

from scanomatic.ui_server import status_api


@pytest.mark.parametrize('resource', ['server', 'queue', 'jobs', 'scanners'])
def test_status_is_unavailable_when_backend_is_offline(
    monkeypatch: pytest.MonkeyPatch, resource: str
) -> None:
    app = Flask(__name__)
    app.register_blueprint(status_api.blueprint, url_prefix='/api/status')
    monkeypatch.setattr(status_api, 'get_client', lambda: SimpleNamespace(online=False))

    response = app.test_client().get(f'/api/status/{resource}')

    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    payload = response.get_json()
    assert isinstance(payload, dict)
    assert payload['reason'] == 'System not ready'


def test_free_scanners_accepts_absent_owner_from_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    app = Flask(__name__)
    app.register_blueprint(status_api.blueprint, url_prefix='/api/status')
    client = SimpleNamespace(online=True, get_scanner_status=lambda: [
        {'socket': 1, 'scanner_name': 'free'},
        {'socket': 2, 'scanner_name': 'available', 'owner': {'pid': 0}},
        {'socket': 3, 'scanner_name': 'busy', 'owner': {'pid': 42}},
    ])
    monkeypatch.setattr(status_api, 'get_client', lambda: client)
    response = app.test_client().get('/api/status/scanners/free')
    assert response.get_json() == {'scanners': {'1': 'free', '2': 'available'}}
