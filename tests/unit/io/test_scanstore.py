from datetime import timedelta
from io import BytesIO
from pathlib import Path

import pytest

from scanomatic.io.scanstore import ScanStore, UnknownProjectError
from scanomatic.models.scan import Scan


@pytest.fixture
def scan() -> Scan:
    return Scan(
        image=BytesIO(b'I am an image'),
        index=42,
        timedelta=timedelta(seconds=1234.56789),
    )


def test_add_scan(tmp_path: Path, scan: Scan) -> None:
    projectstore = ScanStore(str(tmp_path))
    projectdir = tmp_path / 'my' / 'pr0ject'
    projectdir.mkdir(parents=True)
    projectstore.add_scan('my/pr0ject', scan)
    imagepath = projectdir / 'pr0ject_0042_1234.5679.tiff'
    assert imagepath.is_file()
    assert imagepath.read_bytes() == b'I am an image'


def test_add_scan_unknown_project(tmp_path: Path, scan: Scan) -> None:
    projectstore = ScanStore(str(tmp_path))
    with pytest.raises(UnknownProjectError):
        projectstore.add_scan('unknown/pr0ject', scan)
