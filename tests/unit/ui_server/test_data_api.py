from http import HTTPStatus
from unittest.mock import Mock

import pytest
from flask import Flask

from scanomatic.ui_server.data_api import add_routes


@pytest.mark.parametrize("markers", [[], ["one", "two"], ["bad"] * 6])
def test_fixture_calculation_rejects_malformed_markers(markers: list[str]) -> None:
    app = Flask(__name__)
    add_routes(app, rpc_client=Mock(), is_debug_mode=False)
    response = app.test_client().post("/api/data/fixture/calculate/test", data={"markers": markers})
    payload = response.get_json()
    assert response.status_code == HTTPStatus.OK
    assert isinstance(payload, dict) and payload["success"] is False
    assert payload["reason"].startswith("Markers should be a 2D array")


@pytest.mark.parametrize('compartment', ['total', 'blob', 'background'])
def test_measure_compartment_uses_supplied_image_and_filter(compartment: str) -> None:
    app = Flask(__name__)
    add_routes(app, rpc_client=Mock(), is_debug_mode=False)

    response = app.test_client().get(
        f'/api/data/image/analyse/compartment/{compartment}',
        json={
            'shape': [3, 3],
            'image': list(range(9)),
            'filter': [0, 0, 0, 0, 0, 1, 1, 1, 1],
        },
    )

    assert response.status_code == HTTPStatus.OK
    payload = response.get_json()
    assert isinstance(payload, dict) and payload['success'] is True
    assert payload['features']['index'] == compartment.capitalize()
    assert payload['features']['data']['Count'] == 4
    assert payload['features']['data']['Sum'] == 26


def test_scanner_capabilities_have_json_responses() -> None:
    from scanomatic.ui_server import scan_api

    app = Flask(__name__)
    scan_api.add_routes(app)
    client = app.test_client()
    models = client.get('/api/scan/sane/models').get_json()
    assert isinstance(models, dict) and 'EPSON V700' in models['models']
    modes = client.get('/api/scan/sane/modes/EPSON V700').get_json()
    assert isinstance(modes, dict) and 'TPU' in modes['mode_values']
    unknown = client.get('/api/scan/sane/modes/unknown').get_json()
    assert isinstance(unknown, dict) and unknown['success'] is False


def test_gridding_rejects_malformed_dimensions_before_analysis() -> None:
    from io import BytesIO

    from scanomatic.ui_server import analysis_api

    app = Flask(__name__)
    analysis_api.add_routes(app)
    response = app.test_client().post('/api/analysis/image/grid', data={
        'image': (BytesIO(b'unused'), 'scan.tiff'),
        'pinning_format': ['32', 'invalid'],
    })
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.get_json() == {
        'success': False, 'is_endpoint': True,
        'reason': 'Invalid pinning format or gridding correction',
    }
