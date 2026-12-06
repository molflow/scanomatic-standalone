from importlib.metadata import version

import pytest

from scanomatic.models.factories.scanning_factory import ScanningModelFactory
from scanomatic.models.scanning_model import ScanningModel
from scanomatic.models.validators.validate import validate


@pytest.fixture(scope='function')
def scanning_model() -> ScanningModel:
    return ScanningModelFactory.create()


class TestCreatingScanningModel:
    def test_new_scan_records_installed_version(self, scanning_model: ScanningModel) -> None:
        assert scanning_model.version == version("scanomatic-standalone")

    def test_creating_valid_minimal_model(self) -> None:
        model = ScanningModelFactory.create(project_name='Test')
        assert validate(model)
        assert model.project_name == 'Test'

    def test_create_valid_minimal_model_with_deprecated_fields(self) -> None:
        model = ScanningModelFactory.create(
            project_name='Tests',
            scanner_tag='are',
            project_tag='annoying',
        )

        assert validate(model)
        assert not hasattr(model, "scanner_tag")
        assert not hasattr(model, "project_tag")

    def test_model_without_project_name_doesnt_validate(self) -> None:
        model = ScanningModelFactory.create()
        assert validate(model) is False

    def test_model_has_ccc_id(self, scanning_model: ScanningModel) -> None:
        assert hasattr(scanning_model, 'cell_count_calibration_id')

    def test_can_create_using_default_ccc(self, scanning_model: ScanningModel) -> None:
        assert scanning_model.cell_count_calibration_id == 'default'

    def test_can_create_using_ccc_id(self) -> None:
        model = ScanningModelFactory.create(cell_count_calibration_id='foo')
        assert model.cell_count_calibration_id == 'foo'
