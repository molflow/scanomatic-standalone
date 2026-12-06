from http import HTTPStatus

import pytest
import requests

from tests.system.http import HTTP_TIMEOUT


@pytest.mark.parametrize(('path', 'media_type'), [
    ('/js/somlib/ccc.js', 'javascript'),
    ('/js/somlib/som.js', 'javascript'),
    ('/images/favicon.ico', 'image/'),
    ('/images/stop.png', 'image/'),
    ('/images/menu.png', 'image/'),
    ('/images/yeastOK.png', 'image/'),
    ('/images/yeastNOK.png', 'image/'),
    ('/images/scan-o-matic_3.png', 'image/'),
    ('/style/analysis.css', 'text/css'),
    ('/style/ccc.css', 'text/css'),
    ('/style/compilation.css', 'text/css'),
    ('/style/experiment.css', 'text/css'),
    ('/style/fixtures.css', 'text/css'),
    ('/style/logs.css', 'text/css'),
    ('/style/main.css', 'text/css'),
    ('/style/qc_norm.css', 'text/css'),
    ('/style/status.css', 'text/css'),
])
def test_asset_is_served(scanomatic: str, path: str, media_type: str) -> None:
    response = requests.get(scanomatic + path, timeout=HTTP_TIMEOUT)
    assert response.status_code == HTTPStatus.OK
    assert media_type in response.headers['Content-Type']
    assert response.content
