import pickle
from pathlib import Path

from scanomatic.data_processing.phases.features import VectorPhenotypes
from scanomatic.io.pickler import safe_load


def test_reads_legacy_class_reference_and_preserves_line_boundaries(tmp_path: Path) -> None:
    path = tmp_path / "legacy.pickle"
    path.write_bytes(b"cscanomatic.data_processing.curve_phase_phenotypes\nVectorPhenotypes\nlast")
    with safe_load(path) as reader:
        assert reader.readline() == b"cscanomatic.data_processing.phases.features\n"
        assert reader.readline() == b"VectorPhenotypes\n"
        assert reader.readline() == b"last"
        assert reader.readline() == b""
    assert safe_load(path, return_string=True).endswith("VectorPhenotypes\nlast")


def test_pickle_reader_resolves_archived_phase_reference(tmp_path: Path) -> None:
    path = tmp_path / "phase.pickle"
    path.write_bytes(b"cscanomatic.data_processing.curve_phase_phenotypes\nVectorPhenotypes\n.")
    with safe_load(path) as reader:
        assert pickle.load(reader) is VectorPhenotypes
