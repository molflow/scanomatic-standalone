import http.client as HTTPStatus
import json
import os
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from types import MethodType

import pytest
from flask import Flask, url_for
from unittest.mock import MagicMock, patch

from scanomatic.io.app_config import Config
from scanomatic.io.paths import Paths
from scanomatic.io.scanstore import ScanStore, UnknownProjectError
from scanomatic.ui_server import experiment_api


@pytest.fixture
def scanstore():
    return MagicMock(ScanStore)


@pytest.fixture
def rpc_client():
    return MagicMock()


@pytest.fixture
def app(scanstore, rpc_client):
    app = Flask(__name__, template_folder=Paths().ui_templates)
    app.config['scanstore'] = scanstore
    experiment_api.add_routes(app, rpc_client)
    return app


@pytest.fixture(scope="function")
def test_app(app, rpc_client):
    def _post_json(self, uri, data, **kwargs):
        return self.post(
            uri,
            data=json.dumps(data),
            content_type='application/json',
            **kwargs,
        )
    test_app = app.test_client()
    test_app.post_json = MethodType(_post_json, test_app)
    test_app.rpc_client = rpc_client
    return test_app


@pytest.mark.parametrize(('job_id', 'status'), [
    ('queued-scan', HTTPStatus.OK),
    (False, HTTPStatus.BAD_REQUEST),
])
def test_experiment_forwards_scanner_assignment(test_app, tmp_path, monkeypatch, job_id, status):
    config = Config()
    monkeypatch.setattr(config.paths, 'projects_root', str(tmp_path))
    monkeypatch.setattr(config, 'get_scanner_name', lambda scanner: 'Scanner 1')
    test_app.rpc_client.create_scanning_job.return_value = job_id

    response = test_app.post_json('/api/project/experiment', {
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
    job = test_app.rpc_client.create_scanning_job.call_args.args[0]
    assert job['directory_containing_project'] == str(tmp_path)
    assert job['project_name'] == 'new_experiment'
    assert job['scanner'] == 1
    assert job['number_of_scans'] == 3
    assert job['pinning_formats'] == ((8, 12),)
    if job_id:
        assert response.get_json() == {'name': 'new_experiment'}
    else:
        assert 'Job refused' in response.get_json()['reason']


class TestFeatureExtractEndpoint:
    route = '/api/project/feature_extract'

    @staticmethod
    def jailed_path(path):
        return os.path.abspath(
            path.replace('root', Config().paths.projects_root, 1),
        )

    def test_no_action(self, test_app):
        response = test_app.post(
            self.route,
            data={},
            follow_redirects=True
        )
        assert response.status_code != 200

    @patch(
        'scanomatic.models.validators.features_model.validate_analysis_directory',  # noqa: E501
        return_value=True,
    )
    def test_keep_previous_qc(self, validator_mock, test_app):
        test_app.rpc_client.create_feature_extract_job.return_value = 'Hi'
        response = test_app.post_json(
            self.route,
            {
                'analysis_directory': 'root/test',
                'keep_qc': 1,
            },
            follow_redirects=True,
        )

        assert test_app.rpc_client.create_feature_extract_job.called
        payload = test_app.rpc_client.create_feature_extract_job.call_args.args[0]
        assert payload['try_keep_qc'] is True
        assert payload['analysis_directory'] == self.jailed_path('root/test/')
        assert response.status_code == 200

    @patch(
        'scanomatic.models.validators.features_model.validate_analysis_directory',  # noqa: E501
        return_value=True,
    )
    def test_dont_keep_previous_qc(self, validator_mock, test_app):
        test_app.rpc_client.create_feature_extract_job.return_value = 'Hi'
        response = test_app.post_json(
            self.route,
            {
                'analysis_directory': 'root/test',
                'keep_qc': 0,
            },
            follow_redirects=True
        )

        assert test_app.rpc_client.create_feature_extract_job.called
        payload = test_app.rpc_client.create_feature_extract_job.call_args.args[0]
        assert payload['try_keep_qc'] is False
        assert payload['analysis_directory'] == self.jailed_path('root/test/')
        assert response.status_code == 200


class TestPostScan:
    @pytest.fixture
    def data(self):
        return {
            'project': 'my/project',
            'scan_index': 3,
            'timedelta': 60,
            'image': (BytesIO(b'I am an image'), 'image.tiff'),
            'digest': sha256(b'I am an image').hexdigest(),
        }

    @pytest.fixture
    def url(self):
        return url_for('scans')

    def test_post_scan(self, client, url, data, scanstore):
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
    def test_invalid_data(self, client, url, data, key, value):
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
    def test_missing_data(self, client, url, data, key):
        del data[key]
        res = client.post(url, data=data)
        assert res.status_code == HTTPStatus.BAD_REQUEST

    def test_unknown_project(self, client, url, data, scanstore):
        scanstore.add_scan.side_effect = UnknownProjectError()
        res = client.post(url, data=data)
        assert res.status_code == HTTPStatus.BAD_REQUEST
