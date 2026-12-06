from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions
from selenium.webdriver.support.ui import Select, WebDriverWait

from tests.system.http import AnalysisInstructions, wait_for_json


def test_post_analysis_job_request(scanomatic: str, browser: WebDriver) -> None:
    browser.get(scanomatic + '/analysis')
    wait = WebDriverWait(browser, 10)
    compilation = 'proj1/proj1.project.compilation'
    output = 'test_ccc_' + browser.capabilities['browserName'].replace(' ', '_')

    field = wait.until(expected_conditions.element_to_be_clickable((By.ID, 'compilation')))
    field.click()
    wait.until(lambda _: field.get_attribute('value') == 'root/')
    field.send_keys(compilation)

    calibration = Select(browser.find_element(By.ID, 'ccc-selection'))
    wait.until(lambda _: any(
        option.get_attribute('value') == 'TESTUMz' for option in calibration.options
    ))
    calibration.select_by_value('TESTUMz')

    browser.find_element(By.ID, 'analysis-directory').send_keys(output)
    browser.find_element(By.CSS_SELECTOR, 'label[for=chain-analysis-request]').click()
    browser.find_element(By.ID, 'submit-button').click()

    payload = wait_for_json(
        f'{scanomatic}/api/analysis/instructions/proj1/{output}',
        lambda payload: bool(payload.get('instructions')),
        timeout=45,
    )
    instructions = AnalysisInstructions.model_validate(payload["instructions"])
    assert instructions.compilation.endswith('/' + compilation)
    assert instructions.ccc == 'TESTUMz'

    wait_for_json(
        f'{scanomatic}/api/tools/path/root/proj1/{output}/image_0_data.npy',
        lambda payload: payload.get('exists') is True,
        params={'isDirectory': 0},
        timeout=120,
    )
