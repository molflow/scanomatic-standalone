from os import getpid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scanomatic.generics import decorators, singleton
from scanomatic.io import scanner_manager
from scanomatic.io.jsonizer import copy
from scanomatic.io.power_manager import PowerManagerNull
from scanomatic.io.scanner_manager import ScannerPowerManager
from scanomatic.models.factories.scanning_factory import ScanningModelFactory
from scanomatic.models.rpc_job_models import RPCjobModel
from scanomatic.models.scanning_model import ScannerOwnerModel
from scanomatic.server.jobs import Jobs
from scanomatic.server.scanning_effector import JOBS_CALL_SET_USB


@pytest.fixture
def manager(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ScannerPowerManager:
    config = SimpleNamespace(
        number_of_scanners=1, get_scanner_name=lambda _: 'Test scanner', get_pm=PowerManagerNull,
    )
    monkeypatch.setattr(singleton, '_INSTANCES', {})
    monkeypatch.setattr(singleton, '_INITED', {})
    monkeypatch.setattr(decorators, '_TYPE_LOCK', {})
    monkeypatch.setattr(scanner_manager.app_config, 'Config', lambda: config)
    monkeypatch.setattr(scanner_manager.paths, 'Paths', lambda: SimpleNamespace(
        config_scanners=tmp_path / 'scanners.config',
    ))
    monkeypatch.setattr(scanner_manager.fixtures, 'Fixtures', Mock())
    monkeypatch.setattr(scanner_manager, 'Thread', Mock())
    return scanner_manager.ScannerPowerManager()


def test_power_status_before_and_after_loading(manager: ScannerPowerManager) -> None:
    assert manager.power_manager is None
    assert not manager.connected_to_scanners
    assert manager.power_statuses == {}
    assert manager.pm_types == {}
    assert manager.status == []

    manager._load_pm()
    assert manager.connected_to_scanners
    assert manager.power_statuses == {1: False}
    assert manager[1] is manager['Test scanner']
    assert 'Test scanner' in manager


def test_claim_preserves_live_pid_and_reloads_owner_id(manager: ScannerPowerManager) -> None:
    job = RPCjobModel(id='first', content_model=ScanningModelFactory.create())
    other_job = RPCjobModel(id='second', content_model=ScanningModelFactory.create())
    assert manager.request_claim(job)
    assert not manager.request_claim(other_job)

    job.pid = getpid()
    assert manager[1].owner is job
    restored = copy(manager[1])
    assert restored.owner is not None
    assert restored.owner.id == 'first'
    assert restored.owner.pid == getpid()
    assert not manager.request_claim(other_job)

    assert manager.release_scanner('first')
    assert manager.request_claim(other_job)


def test_restored_scanner_reports_to_the_job_with_the_same_id(
    manager: ScannerPowerManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager._load_pm()
    scanner = manager[1]
    scanner.usb = 'test-device'
    scanner.model = 'test-model'
    scanner.owner = ScannerOwnerModel(id='active', pid=getpid())
    monkeypatch.setattr(manager, 'update', lambda: None)
    jobs = object.__new__(Jobs)
    jobs._scanner_manager = manager
    jobs._logger = Mock()
    process = Mock()
    jobs._jobs = {RPCjobModel(id='active'): process}

    jobs.handle_scanners()
    process.pipe.send.assert_called_once_with(JOBS_CALL_SET_USB, scanner.usb, scanner.model)
    assert scanner.reported
