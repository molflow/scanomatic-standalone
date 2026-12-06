from pathlib import Path
from shutil import copy
from typing import NamedTuple

import numpy
import pytest

from scanomatic.image_analysis import grayscale
from scanomatic.models.factories.analysis_factories import AnalysisModelFactory
from scanomatic.models.factories.rpc_job_factory import RPC_Job_Model_Factory
from scanomatic.models.rpc_job_models import RPCjobModel
from scanomatic.models.validators.validate import validate
from scanomatic.server.analysis_effector import AnalysisEffector


@pytest.fixture(scope='session')
def proj1(pytestconfig: pytest.Config) -> Path:
    return pytestconfig.rootpath.joinpath('tests/integration/fixtures/proj1')


@pytest.fixture
def grayscales(tmp_path: Path, pytestconfig: pytest.Config) -> None:
    source = pytestconfig.rootpath.joinpath('data/config/')
    target = tmp_path / 'config'
    target.mkdir()
    for fname in ['grayscales.cfg']:
        copy(source / fname, target)
    grayscale._GRAYSCALE_PATH = str(target.joinpath("grayscales.cfg"))
    grayscale._GRAYSCALE_CONFIGS.clear()
    grayscale._GRAYSCALE_CONFIGS.read(grayscale._GRAYSCALE_PATH)


class ProjInfo(NamedTuple):
    job: RPCjobModel
    workdir: Path


@pytest.fixture
def proj1_analysis(proj1: Path, tmp_path: Path, grayscales: None) -> ProjInfo:

    workdir = tmp_path / 'proj1'
    workdir.mkdir()
    files = [
        'fixture.config',
        'proj1.project.compilation',
        'proj1.project.compilation.instructions',
        'proj1.scan.instructions',
        'proj1_0215_258418.2895.tiff',
    ]
    for filename in files:
        copy(proj1 / filename, workdir)

    analysis_model = AnalysisModelFactory.create(
        compilation=str(workdir.joinpath('proj1.project.compilation')),
        compile_instructions=str(
            workdir.joinpath('proj1.project.compilation.instructions'),
        ),
        chain=False,
    )
    assert validate(analysis_model)
    job = RPC_Job_Model_Factory.create(id='135', content_model=analysis_model)
    assert validate(job)
    return ProjInfo(job, workdir)


def test_number_of_images(proj1_analysis: ProjInfo) -> None:
    analysis_effector = AnalysisEffector(proj1_analysis.job)
    analysis_effector.setup()
    assert analysis_effector.current_image_index == -1
    assert analysis_effector.total == -1
    assert analysis_effector.progress == 0
    assert analysis_effector.ready_to_start


def test_colony_sizes(proj1: Path, proj1_analysis: ProjInfo) -> None:
    analysis_effector = AnalysisEffector(proj1_analysis.job)
    analysis_effector.setup()
    for _ in analysis_effector:
        pass

    expected = numpy.load(str(proj1.joinpath('analysis/image_0_data.npy')))
    actual = numpy.load(
        str(proj1_analysis.workdir.joinpath('analysis/image_0_data.npy')))
    numpy.testing.assert_allclose(expected, actual, rtol=.01)


def test_grid_plate(proj1: Path, proj1_analysis: ProjInfo) -> None:
    analysis_effector = AnalysisEffector(proj1_analysis.job)
    analysis_effector.setup()
    for _ in analysis_effector:
        pass

    expected = numpy.load(str(proj1.joinpath('analysis/grid_plate___1.npy')))
    actual = numpy.load(
        str(proj1_analysis.workdir.joinpath('analysis/grid_plate___1.npy')),
    )
    numpy.testing.assert_allclose(expected, actual, atol=3)


def test_grid_size(proj1: Path, proj1_analysis: ProjInfo) -> None:
    analysis_effector = AnalysisEffector(proj1_analysis.job)
    analysis_effector.setup()
    for _ in analysis_effector:
        pass

    expected = numpy.load(str(proj1.joinpath('analysis/grid_size___1.npy')))
    actual = numpy.load(
        str(proj1_analysis.workdir.joinpath('analysis/grid_size___1.npy')),
    )
    assert (expected == actual).all()
