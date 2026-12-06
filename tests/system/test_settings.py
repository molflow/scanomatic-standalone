from http import HTTPStatus

import requests

from tests.system.http import HTTP_TIMEOUT


def test_saved_settings_are_rendered_by_the_ui(scanomatic: str) -> None:
    computer_name = 'Scan-o-Matic system test'
    response = requests.post(
        scanomatic + '/api/settings',
        json={
            'number_of_scanners': 0,
            'power_manager': {
                'sockets': 4,
                'host': '',
                'mac': '',
                'name': '',
                'password': '',
                'type': 'notInstalled',
            },
            'computer_human_name': computer_name,
            'mail': {'warn_scanning_done_minutes_before': 30},
        },
        timeout=HTTP_TIMEOUT,
    )
    assert response.status_code == HTTPStatus.OK, response.text

    response = requests.get(scanomatic + '/settings', timeout=HTTP_TIMEOUT)
    assert response.status_code == HTTPStatus.OK, response.text
    assert f'value="{computer_name}"' in response.text
