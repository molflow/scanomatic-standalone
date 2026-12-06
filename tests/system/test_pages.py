from http import HTTPStatus
from urllib.parse import urljoin

import pytest
import requests

from tests.system.http import HTTP_TIMEOUT


@pytest.mark.parametrize(('path', 'content'), [
    ('/', "src='images/scan-o-matic_3.png'"),
    ('/analysis', '<h1>Analysis</h1>'),
    ('/ccc', '<h1>Cell Count Calibration</h1>'),
    ('/compile', '<h1>Compile Project</h1>'),
    ('/experiment', '<h1 id="experiment-title">Start Experiment</h1>'),
    ('/feature_extract', '<h1>Feature extraction</h1>'),
    ('/fixtures', '<h1>Fixtures</h1>'),
    ('/help', '<h1><a id="installing">Something confusing or wrong?</a></h1>'),
    ('/maintain', '<h2>Power Manager</h2>'),
    ('/qc_norm', '<h1>Quality Control</h1>'),
    ('/status', '<h1>Status</h1>'),
    ('/settings', '<h1>Settings</h1>'),
    ('/logs/system/server', '<h1>Server</h1>'),
    ('/logs/system/ui_server', '<h1>Ui server</h1>'),
])
def test_page_is_served(scanomatic: str, path: str, content: str) -> None:
    response = requests.get(scanomatic + path, timeout=HTTP_TIMEOUT)
    assert response.status_code == HTTPStatus.OK, response.text
    assert content in response.text


@pytest.mark.parametrize(('path', 'location'), [
    ('/home', '/status'),
    ('/wiki', 'https://github.com/local-minimum/scanomatic/wiki'),
])
def test_redirect(scanomatic: str, path: str, location: str) -> None:
    response = requests.get(
        scanomatic + path, allow_redirects=False, timeout=HTTP_TIMEOUT
    )
    assert response.status_code == HTTPStatus.FOUND, response.text
    assert urljoin(response.url, response.headers['Location']) == urljoin(response.url, location)
