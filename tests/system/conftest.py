from pathlib import Path

import pytest
from selenium import webdriver

from tests.system.http import wait_for_json


@pytest.fixture(scope='session')
def docker_compose_file(pytestconfig):
    return [
        str(pytestconfig.rootdir.join('docker-compose.yml')),
        str(Path(__file__).parent / 'docker-compose.override.yml'),
    ]


@pytest.fixture(scope='session')
def scanomatic(docker_services):
    url = f'http://127.0.0.1:{docker_services.port_for("scanomatic", 5000)}'
    wait_for_json(
        url + '/api/status/server',
        lambda status: 'QueueLength' in status
        and status.get('ServerUpTime') not in (None, '', 'Not Running'),
        timeout=45,
    )
    return url


@pytest.fixture(scope='session')
def archived_scan(pytestconfig):
    return (
        pytestconfig.rootpath / 'tests' / 'integration' / 'fixtures' / 'proj1'
        / 'proj1_0215_258418.2895.tiff'
    )


@pytest.fixture(
    scope='function',
    ids=['chrome', 'firefox'],
    params=[webdriver.Chrome, webdriver.Firefox],
)
def browser(request):
    driver = request.param()
    yield driver
    driver.quit()
