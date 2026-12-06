import http.client as HTTPStatus
import os
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from flask import Flask, url_for
from flask.testing import FlaskClient

from scanomatic.io.app_config import Config
from scanomatic.io.paths import Paths
from scanomatic.io.scanstore import ScanStore, UnknownProjectError
from scanomatic.ui_server import experiment_api


@pytest.fixture
def scanstore() -> MagicMock:
    return MagicMock(ScanStore)


@pytest.fixture
def rpc_client() -> MagicMock:
    return MagicMock()


@pytest.fixture
def app(scanstore: MagicMock, rpc_client: MagicMock) -> Flask:
    app = Flask(__name__, template_folder=Paths().ui_templates)
    app.config['scanstore'] = scanstore
    experiment_api.add_routes(app, rpc_client)
    return app


@pytest.mark.parametrize(('job_id', 'status'), [
    ('queued-scan', HTTPStatus.OK),
    (False, HTTPStatus.BAD_REQUEST),
])
def test_experiment_forwards_scanner_assignment(
    client: FlaskClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    rpc_client: MagicMock,
    job_id: str | bool,
    status: int,
) -> None:
    config = Config()
    monkeypatch.setattr(config.paths, 'projects_root', str(tmp_path))
    monkeypatch.setattr(config, 'get_scanner_name', lambda scanner: 'Scanner 1')
    rpc_client.create_scanning_job.return_value = job_id

    response = client.post('/api/project/experiment', json={
        'project_path': 'root/new_experiment',
        'number_of_scans': 3,
        'time_between_scans': 15,
        'description': 'Test project',
        'plate_descriptions': ['Test plate'],
        'pinning_formats': [[8, 12]],
        'scanner': 1,
        'cell_count_calibration_id': 'default',
    })

    assert response.status_code == status, response.get_json()
    job = rpc_client.create_scanning_job.call_args.args[0]
    assert job['directory_containing_project'] == str(tmp_path)
    assert job['project_name'] == 'new_experiment'
    assert job['scanner'] == 1
    assert job['number_of_scans'] == 3
    assert job['pinning_formats'] == ((8, 12),)
    if job_id:
        assert response.get_json() == {'name': 'new_experiment'}
    else:
        payload = response.get_json()
        assert isinstance(payload, dict) and 'Job refused' in payload['reason']


@pytest.mark.parametrize("requested_file,expected_status", [
    ("project_0002_600.0.tiff", HTTPStatus.OK),
    ("missing.tiff", HTTPStatus.BAD_REQUEST),
])
def test_compile_selected_images(
    client: FlaskClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    rpc_client: MagicMock,
    requested_file: str,
    expected_status: int,
) -> None:
    monkeypatch.setattr(Config().paths, "projects_root", str(tmp_path))
    project = tmp_path / "project"
    project.mkdir()
    for filename in ("project_0001_300.0.tiff", "project_0002_600.0.tiff"):
        (project / filename).touch()

    response = client.post("/api/project/compile", json={
        "path": "root/project",
        "local": True,
        "images": [requested_file],
    })

    assert response.status_code == expected_status, response.get_json()
    if expected_status == HTTPStatus.OK:
        rpc_client.create_compile_project_job.assert_called_once()
        job = rpc_client.create_compile_project_job.call_args.args[0]
        assert list(job["images"]) == [
            {"path": str(project / requested_file), "index": 1, "time_stamp": 600.0},
        ]
    else:
        rpc_client.create_compile_project_job.assert_not_called()


class TestFeatureExtractEndpoint:
    route = '/api/project/feature_extract'

    @staticmethod
    def jailed_path(path: str) -> str:
        return os.path.abspath(
            path.replace('root', Config().paths.projects_root, 1),
        )

    def test_no_action(self, client: FlaskClient) -> None:
        response = client.post(
            self.route,
            data={},
            follow_redirects=True
        )
        assert response.status_code != 200

    @patch(
        'scanomatic.models.validators.features_model.validate_analysis_directory',  # noqa: E501
        return_value=True,
    )
    def test_keep_previous_qc(
        self, validator_mock: MagicMock, client: FlaskClient, rpc_client: MagicMock
    ) -> None:
        rpc_client.create_feature_extract_job.return_value = 'Hi'
        response = client.post(
            self.route,
            json={
                'analysis_directory': 'root/test',
                'keep_qc': 1,
            },
            follow_redirects=True,
        )

        assert rpc_client.create_feature_extract_job.called
        payload = rpc_client.create_feature_extract_job.call_args.args[0]
        assert payload['try_keep_qc'] is True
        assert payload['analysis_directory'] == self.jailed_path('root/test/')
        assert response.status_code == 200

    @patch(
        'scanomatic.models.validators.features_model.validate_analysis_directory',  # noqa: E501
        return_value=True,
    )
    def test_dont_keep_previous_qc(
        self, validator_mock: MagicMock, client: FlaskClient, rpc_client: MagicMock
    ) -> None:
        rpc_client.create_feature_extract_job.return_value = 'Hi'
        response = client.post(
            self.route,
            json={
                'analysis_directory': 'root/test',
                'keep_qc': 0,
            },
            follow_redirects=True
        )

        assert rpc_client.create_feature_extract_job.called
        payload = rpc_client.create_feature_extract_job.call_args.args[0]
        assert payload['try_keep_qc'] is False
        assert payload['analysis_directory'] == self.jailed_path('root/test/')
        assert response.status_code == 200


class TestPostScan:
    @pytest.fixture
    def data(self) -> dict[str, object]:
        return {
            'project': 'my/project',
            'scan_index': 3,
            'timedelta': 60,
            'image': (BytesIO(b'I am an image'), 'image.tiff'),
            'digest': sha256(b'I am an image').hexdigest(),
        }

    @pytest.fixture
    def url(self) -> str:
        return url_for('scans')

    def test_post_scan(
        self, client: FlaskClient, url: str, data: dict[str, object], scanstore: MagicMock
    ) -> None:
        res = client.post(url, data=data)
        assert res.status_code == HTTPStatus.CREATED, res.data
        scanstore.add_scan.assert_called()
        project, scan = scanstore.add_scan.call_args[0]
        assert project == 'my/project'
        assert scan.index == 3
        assert scan.timedelta == timedelta(seconds=60)
        assert scan.image.read() == b'I am an image'

    @pytest.mark.parametrize('key, value', [
        ('project', ''),
        ('project', '..'),
        ('project', 'foo/'),
        ('project', '/foo'),
        ('scan_index', 'xxx'),
        ('scan_index', -1),
        ('timedelta', 'xxx'),
        ('timedelta', -1),
        ('image', 'zzz'),
        ('digest', 1234),
        ('digest', 'zzzz'),
        ('image', (BytesIO(b'I am an image'), 'image.xls')),
    ])
    def test_invalid_data(
        self,
        client: FlaskClient,
        url: str,
        data: dict[str, object],
        key: str,
        value: str | int | tuple[BytesIO, str],
    ) -> None:
        data[key] = value
        res = client.post(url, data=data)
        assert res.status_code == HTTPStatus.BAD_REQUEST

    @pytest.mark.parametrize('key', [
        'project',
        'scan_index',
        'timedelta',
        'image',
        'digest',
    ])
    def test_missing_data(
        self, client: FlaskClient, url: str, data: dict[str, object], key: str
    ) -> None:
        del data[key]
        res = client.post(url, data=data)
        assert res.status_code == HTTPStatus.BAD_REQUEST

    def test_unknown_project(
        self, client: FlaskClient, url: str, data: dict[str, object], scanstore: MagicMock
    ) -> None:
        scanstore.add_scan.side_effect = UnknownProjectError()
        res = client.post(url, data=data)
        assert res.status_code == HTTPStatus.BAD_REQUEST
