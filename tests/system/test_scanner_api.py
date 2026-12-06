from http import HTTPStatus

import pytest
import requests

from tests.system.http import HTTP_TIMEOUT, post_scan


def project_images(scanomatic: str, project: str) -> list[str]:
    response = requests.get(
        f'{scanomatic}/api/compile/image_list/root/{project}',
        timeout=HTTP_TIMEOUT,
    )
    assert response.status_code == HTTPStatus.OK, response.text
    return [image['file'] for image in response.json()['images']]


def test_upload_image(scanomatic: str) -> None:
    project = 'my/project'
    response = post_scan(scanomatic, project, b'test image', index=5, seconds=789)
    assert response.status_code == HTTPStatus.CREATED, response.text
    assert 'project_0005_789.0000.tiff' in project_images(scanomatic, project)


def test_upload_image_unknown_project(scanomatic: str) -> None:
    project = 'unknown/project'
    response = post_scan(scanomatic, project, b'test image', index=5, seconds=789)
    assert response.status_code == HTTPStatus.BAD_REQUEST, response.text
    assert project_images(scanomatic, project) == []


@pytest.mark.parametrize(('field', 'overrides'), [
    ('digest', {'digest': '0' * 64}),
    ('image', {'content_type': 'image/png'}),
])
def test_rejected_upload_leaves_no_image(
    scanomatic: str, field: str, overrides: dict[str, str]
) -> None:
    project = 'my/project'
    response = post_scan(
        scanomatic, project, b'test image', index=6, seconds=790, **overrides
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST, response.text
    assert field in response.json()['message']
    assert 'project_0006_790.0000.tiff' not in project_images(scanomatic, project)
