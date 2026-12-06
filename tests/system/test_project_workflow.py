from http import HTTPStatus
from math import isfinite

import pytest
import requests

from tests.system.http import HTTP_TIMEOUT, post_scan, wait_for_json


def test_uploaded_scan_reaches_analysis_results(scanomatic, archived_scan):
    project = 'pipeline'
    compilation = f'{project}.project.compilation'
    output = 'analysis'
    scan_times = (300, 600, 900)
    image = archived_scan.read_bytes()

    for index, seconds in enumerate(scan_times, start=1):
        response = post_scan(scanomatic, project, image, index=index, seconds=seconds)
        assert response.status_code == HTTPStatus.CREATED, response.text

    response = requests.get(
        f'{scanomatic}/api/compile/image_list/root/{project}', timeout=HTTP_TIMEOUT
    )
    assert response.status_code == HTTPStatus.OK, response.text
    assert response.json()['images'] == [
        {'index': index, 'file': f'pipeline_{index + 1:04d}_{seconds:.4f}.tiff'}
        for index, seconds in enumerate(scan_times)
    ]

    response = requests.post(
        scanomatic + '/api/project/compile',
        json={
            'path': f'root/{project}',
            'local': True,
            'chain': True,
            'pinning_matrices': [[32, 48]],
        },
        timeout=HTTP_TIMEOUT,
    )
    assert response.status_code == HTTPStatus.OK, response.text

    wait_for_json(
        f'{scanomatic}/api/tools/path/root/{project}/{output}/image_2_data.npy',
        lambda payload: payload.get('exists') is True,
        params={'isDirectory': 0},
        timeout=120,
    )
    instructions = wait_for_json(
        f'{scanomatic}/api/analysis/instructions/{project}/{output}',
        lambda payload: bool(payload.get('instructions')),
    )['instructions']
    assert instructions['compilation'].endswith(f'/{project}/{compilation}')
    assert instructions['pinning_matrices'] == [[32, 48]]

    results = wait_for_json(
        f'{scanomatic}/api/results/browse/{project}/{output}',
        lambda payload: payload.get('is_project') is True,
        timeout=90,
    )
    assert results['analysis_instructions'].endswith(f'/{project}/{output}')
    response = requests.get(
        f'{scanomatic}/api/results/curves/0/0/0/{project}/{output}', timeout=HTTP_TIMEOUT
    )
    assert response.status_code == HTTPStatus.OK, response.text
    curve = response.json()
    assert curve['success'] is True, curve
    assert curve['time_data'] == pytest.approx([seconds / 3600 for seconds in scan_times])
    assert len(curve['raw_data']) == len(scan_times)
    assert all(value is not None and isfinite(value) for value in curve['raw_data'])
