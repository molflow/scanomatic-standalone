# From analysis frames to QC results

The [feature extraction job](../server/phenotype_effector.py) loads measurements from the analysis directory or resumes a saved state. It drives `Phenotyper.iterate_extraction()` and writes the results back to that directory. To trace a value shown in QC, follow the [QC route](../ui_server/qc_api.py) through `Phenotyper.LoadFromState` to the [state accessors](pheno/state.py).

## Numerical contracts

- [ImageData](../io/image_data.py) matches each available `image_<index>_data.npy` to its indexed entry in `time_data.npy`. Times are elapsed hours. Each present plate has shape `(row, column, time)`. A missing frame file omits that time point. A plate missing from one available frame gets NaNs at that time, and an entirely absent plate retains its slot as `None`.
- [Phenotyper](phenotyper.py) handles smoothing and extraction. Look in [growth_phenotypes.py](growth_phenotypes.py) for scalar measurements, [phase segmentation](phases/segmentation.py) for per-scan classifications, and [phase analysis](phases/analysis.py) for per-phase measurements. Keep derivatives, masks and phase assignments aligned to the original scan times. With a single fitted slope, curvature is unavailable.
- QC flags and numerical values are separate. A colony can have a finite growth yield and a `NoGrowth` flag. For changes to stored results, check [state writing](pheno/save.py) together with the reader and the QC routes so existing projects can be reopened.
- For a normalization discrepancy, start at `Phenotyper.normalize_phenotypes` and follow the control positions and plate data into `get_normalized_data`. The same raw phenotype can have different normalized values depending on the selected reference positions. [Normalization routines](norm.py) · [Normalization tests](../../tests/unit/data_processing/test_norm.py)

## Focused checks

From the repository root, run `SCANOMATIC_DATA="$(mktemp -d)" uv run --no-sync python -m pytest -q tests/unit/data_processing tests/integration/test_archived_analysis.py`. The [archived growth series](../../tests/integration/fixtures/samsung/growth-series/README.md) explains the five-scan extraction case and the independent historical and current references used by the seven-scan Compose test.
