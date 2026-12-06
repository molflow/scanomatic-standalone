from http import HTTPStatus

import pytest
import requests

from tests.system.http import HTTP_TIMEOUT


@pytest.mark.parametrize('resource', ['queue', 'jobs', 'scanners'])
def test_backend_status_returns_a_collection(scanomatic: str, resource: str) -> None:
    response = requests.get(
        f'{scanomatic}/api/status/{resource}', timeout=HTTP_TIMEOUT
    )
    assert response.status_code == HTTPStatus.OK, response.text
    assert isinstance(response.json()[resource], list)
