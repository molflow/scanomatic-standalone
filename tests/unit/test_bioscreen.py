from pathlib import Path

import numpy as np

from scanomatic.util.bioscreen import parse


def test_reads_bioscreen_csv_with_metadata_and_non_ascii_header(tmp_path: Path) -> None:
    path = tmp_path / 'scan.csv'
    rows = ['Instrument metadata', 'time;réplicat', '0;0.1', '36000;0.2']
    path.write_bytes('\r\n'.join(rows).encode('latin-1'))
    parsed, metadata = parse(path)
    assert parsed is not None
    headers, time, values = parsed
    assert headers == ['replicat']
    np.testing.assert_allclose(time, [0, 1])
    np.testing.assert_allclose(values[:, 0], [0.1, 0.2])
    assert metadata[0] == ['Instrument metadata']
