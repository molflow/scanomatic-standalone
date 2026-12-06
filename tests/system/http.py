from collections.abc import Callable
from hashlib import sha256
from http import HTTPStatus
from time import monotonic, sleep

import requests
from pydantic import BaseModel, ConfigDict

HTTP_TIMEOUT = 5


class AnalysisInstructions(BaseModel):
    model_config = ConfigDict(strict=True)

    compilation: str
    ccc: str | None
    pinning_matrices: list[list[int] | None]


def post_scan(
    base_url: str,
    project: str,
    image: bytes,
    *,
    index: int,
    seconds: int,
    digest: str | None = None,
    content_type: str = 'image/tiff',
) -> requests.Response:
    return requests.post(
        base_url + '/api/scans',
        data={
            'project': project,
            'scan_index': index,
            'timedelta': seconds,
            'digest': sha256(image).hexdigest() if digest is None else digest,
        },
        files={'image': ('scan.tiff', image, content_type)},
        timeout=30,
    )


def wait_for_json(
    url: str,
    ready: Callable[[dict[str, object]], bool],
    *,
    timeout: float = 60,
    params: dict[str, int | str] | None = None,
) -> dict[str, object]:
    deadline = monotonic() + timeout
    last_response = 'No response received'
    while monotonic() < deadline:
        try:
            response = requests.get(url, params=params, timeout=HTTP_TIMEOUT)
        except (requests.ConnectionError, requests.Timeout) as error:
            last_response = str(error)
        else:
            last_response = f'HTTP {response.status_code}: {response.text[:500]}'
            if response.status_code == HTTPStatus.OK:
                payload = response.json()
                if not isinstance(payload, dict):
                    raise AssertionError(f"Expected a JSON object from {url}, got {payload!r}")
                if ready(payload):
                    return payload
            elif response.status_code != HTTPStatus.SERVICE_UNAVAILABLE:
                raise AssertionError(f'Unexpected response from {url}: {last_response}')
        sleep(0.25)

    raise AssertionError(f'Timed out waiting for {url}. Last response: {last_response}')
