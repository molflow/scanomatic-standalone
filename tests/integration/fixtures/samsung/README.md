# Samsung archive samples

These samples came from Scan-o-Matic projects on a Samsung G3 Station drive. The tests read the copies in this directory and run offline.

From the repository root, run `SCANOMATIC_DATA="$(mktemp -d)" uv run --no-sync python -m pytest -q tests/integration/test_archived_*.py` to check the archive samples. The system suite also reads the 2017 TIFF through the running service's fixture grayscale endpoint.

| Sample | What it exercises |
| --- | --- |
| [Project settings](projects/) | Scan, compilation and analysis settings from two application versions. Native excerpts accompany projections into the current tagged JSON format. |
| [Fixture definitions](fixtures/) | Plate numbering, coordinates, orientation markers and calibration profiles across successive fixture layouts. |
| [TIFF strips](images/) | Grayscale detection against measurements saved with the original scan, and the detector's response to a strip with insufficient signal. |
| [Analysis frames](analysis-2016/) | Native numerical output from a 2016 four-plate project with gaps between usable scans. |
| [Seven-frame growth series](growth-series/) | The Compose system test uploads scans from one plate, runs the chained jobs and checks two colonies' growth curves, yields and QC flags against saved references. |

The three NumPy files in `analysis-2016/` are byte-for-byte copies from the first scanner in the October 2016 three-scanner series. Its completed analysis contained 73 usable frames across 214 scan indices. The samples retain the first and last usable frames, numbers 3 and 213, and the full elapsed-time array. All three are numeric `float64` arrays. Expected times in the test come from the archive's separate `phenotype_times.npy`, and the four reference curves come from its `curves_raw.npy`.
