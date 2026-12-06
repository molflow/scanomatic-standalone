from collections.abc import Iterator
from pathlib import Path

import pytest
from pytest_docker.plugin import Services
from selenium import webdriver
from selenium.webdriver.remote.webdriver import WebDriver

from tests.system.http import wait_for_json


@pytest.fixture(scope='session')
def docker_compose_file(pytestconfig: pytest.Config) -> list[str]:
    return [
        str(pytestconfig.rootpath.joinpath('docker-compose.yml')),
        str(Path(__file__).parent / 'docker-compose.override.yml'),
    ]


@pytest.fixture(scope='session')
def scanomatic(docker_services: Services) -> str:
    url = f'http://127.0.0.1:{docker_services.port_for("scanomatic", 5000)}'
    wait_for_json(
        url + '/api/status/server',
        lambda status: 'QueueLength' in status
        and status.get('ServerUpTime') not in (None, '', 'Not Running'),
        timeout=45,
    )
    return url


@pytest.fixture(
    scope='function',
    ids=['chrome', 'firefox'],
    params=[webdriver.Chrome, webdriver.Firefox],
)
def browser(request: pytest.FixtureRequest) -> Iterator[WebDriver]:
    driver = request.param()
    yield driver
    driver.quit()
