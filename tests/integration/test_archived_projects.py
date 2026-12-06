from configparser import ConfigParser
from pathlib import Path

import pytest

from scanomatic.io.first_pass_results import CompilationResults
from scanomatic.io.jsonizer import load_first_model
from scanomatic.models.analysis_model import AnalysisModel
from scanomatic.models.scanning_model import ScanningModel


@pytest.fixture(params=["v1.4", "v1.5.7"])
def project(request: pytest.FixtureRequest) -> Path:
    return Path(__file__).parent / "fixtures" / "samsung" / "projects" / request.param


def read_native_fields(project: Path, filename: str) -> ConfigParser:
    fields = ConfigParser(allow_no_value=True, interpolation=None)
    with (project / "native" / filename).open(encoding="utf-8") as source:
        fields.read_file(source)
    return fields


def test_archived_acquisition_settings(project: Path) -> None:
    name = "archive.scan.instructions"
    native = read_native_fields(project, name)
    acquisition = native["archived-project"]
    scan = load_first_model(project / "current" / name, ScanningModel)
    assert scan is not None
    assert scan.version == acquisition["version"] == project.name
    assert scan.scanner == acquisition.getint("scanner")
    assert scan.scanner_hardware == acquisition["scanner_hardware"]
    assert scan.mode == acquisition["mode"]
    assert scan.number_of_scans == acquisition.getint("number_of_scans")
    assert scan.time_between_scans == acquisition.getfloat("time_between_scans")
    assert scan.scanning_program == acquisition.get("scanning_program", "")
    assert scan.scanning_program_version == acquisition.get("scanning_program_version", "")
    auxiliary = native["Auxillary Information"]
    assert scan.auxillary_info.plate_storage.name == auxiliary["plate_storage"]
    assert scan.auxillary_info.culture_source.name == auxiliary["culture_source"]
    assert [plate.index for plate in scan.plate_descriptions] == [
        native.getint(section, "index") for section in native.sections() if section.startswith("Plate ")
    ]


def test_archived_compile_instructions(project: Path) -> None:
    name = "archive.project.compilation.instructions"
    native = read_native_fields(project, name)
    archive = project / "current"
    results = CompilationResults(
        compile_instructions_path=str(archive / name),
        scanner_instructions_path=str(archive / "archive.scan.instructions"),
    )
    job = results.compile_instructions
    assert job is not None
    options = native["archived-project"]
    assert job.compile_action.name == options["compile_action"]
    assert job.fixture_type.name == options["fixture_type"]
    assert job.start_time == options.getfloat("start_time")
    assert ("overwrite_pinning_matrices" in options) == (project.name == "v1.5.7")
    assert options.get("overwrite_pinning_matrices") is None
    assert job.overwrite_pinning_matrices is None
    assert [(image.index, image.path, image.time_stamp) for image in job.images] == [
        (native.getint(section, "index"), native[section]["path"], native.getfloat(section, "time_stamp"))
        for section in native.sections() if section.isdigit()
    ]


def test_archived_analysis_settings(project: Path) -> None:
    name = "analysis.model"
    native = read_native_fields(project, name)
    general = native["GENERAL"]
    analysis = load_first_model(project / "current" / name, AnalysisModel)
    assert analysis is not None
    assert analysis.output_directory == general["output_directory"]
    assert analysis.stop_at_image == general.getint("stop_at_image")
    assert analysis.chain == general.getboolean("chain")
    assert analysis.use_local_fixture == general.getboolean("use_local_fixture")
    assert analysis.one_time_positioning == general.getboolean("one_time_positioning")
    assert analysis.one_time_grayscale == general.getboolean("one_time_grayscale")
    assert analysis.image_data_output_item.name == general["image_data_output_item"]
    assert analysis.image_data_output_measure.name == general["image_data_output_measure"]
    assert ("plate_image_inclusion" in general) == (project.name == "v1.5.7")
    assert general.get("plate_image_inclusion") is None
    assert analysis.plate_image_inclusion is None
    grid = native["GRIDDING"]
    assert analysis.grid_model.use_utso == grid.getboolean("use_utso")
    assert analysis.grid_model.manual_threshold == grid.getfloat("manual_threshold")
    assert analysis.grid_model.median_coefficient == grid.getfloat("median_coefficient")
