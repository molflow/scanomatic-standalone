from http import HTTPStatus
from pathlib import Path

import pytest
import requests
from pydantic import TypeAdapter
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver

from tests.system.http import HTTP_TIMEOUT


def test_new_fixture_name(scanomatic: str, browser: WebDriver) -> None:
    """ Regression test for issue #173 """
    browser.get(scanomatic + '/fixtures')
    browser.find_element(By.ID, 'add-fixture').click()
    element = browser.find_element(By.ID, 'new-fixture-name')
    element.send_keys('Exterminate')
    assert element.get_attribute('value') == "Exterminate"


def test_archived_fixture_grayscale_measurements(scanomatic: str) -> None:
    measurements = (
        Path(__file__).parents[1] / "integration/fixtures/samsung/images/silverfast-2017-values.json"
    )
    expected = TypeAdapter(list[float]).validate_json(measurements.read_bytes())
    response = requests.get(
        f'{scanomatic}/api/data/grayscale/fixture/archived-strip',
        params={'grayscale_name': 'SilverFast', 'x1': 0, 'y1': 0, 'x2': 110, 'y2': 690},
        timeout=HTTP_TIMEOUT,
    )
    assert response.status_code == HTTPStatus.OK, response.text
    result = response.json()
    assert result['success'] is True and result['grayscale'] is True, result
    assert result['source_values'] == pytest.approx(expected, rel=0, abs=0.02)
