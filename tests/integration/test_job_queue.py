from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scanomatic.generics import decorators, singleton
from scanomatic.models.analysis_model import AnalysisModel
from scanomatic.models.factories.analysis_factories import AnalysisModelFactory
from scanomatic.models.factories.rpc_job_factory import RPC_Job_Model_Factory
from scanomatic.models.rpc_job_models import JOB_STATUS, JOB_TYPE
from scanomatic.server import queue
from scanomatic.server.jobs import Jobs


def test_pending_jobs_and_priorities_survive_queue_reinitialization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue_file = tmp_path / 'job_queue.cfg'
    monkeypatch.setattr(queue.paths, 'Paths', lambda: SimpleNamespace(rpc_queue=queue_file))
    monkeypatch.setattr(queue, 'ScannerPowerManager', Mock())
    monkeypatch.setattr(decorators, '_TYPE_LOCK', {})
    monkeypatch.setattr(singleton, '_INSTANCES', {})
    monkeypatch.setattr(singleton, '_INITED', {})
    jobs = Mock(spec=Jobs)
    pending = queue.Queue(jobs)

    for job_id in ('first', 'second'):
        job = RPC_Job_Model_Factory.create(
            id=job_id,
            type=JOB_TYPE.Analysis,
            content_model=AnalysisModelFactory.create(
                compilation=f'/somprojects/{job_id}/{job_id}.project.compilation',
            ),
        )
        assert pending.add(job)
    assert pending.set_priority('second', 0)

    monkeypatch.setattr(singleton, '_INSTANCES', {})
    recovered = queue.Queue(jobs)
    next_job = recovered.get_highest_priority()
    assert next_job is not None
    assert isinstance(next_job.content_model, AnalysisModel)
    assert next_job.id == 'second'
    assert next_job.status is JOB_STATUS.Queued
    assert next_job.content_model.compilation == '/somprojects/second/second.project.compilation'
    assert recovered.remove(next_job)

    monkeypatch.setattr(singleton, '_INSTANCES', {})
    reopened = queue.Queue(jobs)
    assert len(reopened) == 1
    remaining = reopened.get_highest_priority()
    assert remaining is not None and remaining.id == 'first'
