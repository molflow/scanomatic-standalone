from selenium.webdriver.remote.webdriver import WebDriver


def test_title(scanomatic: str, browser: WebDriver) -> None:
    browser.get(scanomatic)
    assert "Scan-o-Matic" in browser.title
