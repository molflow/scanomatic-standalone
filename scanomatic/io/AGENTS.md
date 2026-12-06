# Settings and project files

`Paths` reads `SCANOMATIC_DATA` when its singleton is first initialized and defaults to `~/.scan-o-matic`. It owns settings filenames and project filename patterns. `Config().paths.projects_root` selects the project directory used by the UI and scan store. Set the test settings root before starting Python. [Path definitions](paths.py) · [Configuration](app_config.py) · [Scan store](scanstore.py)

## Persisted models

Project instructions, compilation records and queued jobs use tagged JSON. The decoder resolves saved model and enum names through explicit registries. When editing a persisted field, follow its model through the factory and validator and check decoding of an existing file. Use `load_first_model(path, model_type)` for a standalone record or the first record in a list, and `load_models(path, model_type)` when the caller expects a list. [JSON encoding and typed loaders](jsonizer.py) · [Factories](../models/factories/) · [Validators](../models/validators/) · [Archived settings tests](../../tests/integration/test_archived_projects.py)

## Analysis data

- `CompilationResults` loads compilation instructions and per-image fixture information. Compilations store one-based plate numbers for the round trip, while analysis uses zero-based positions in memory. Keep the conversion at this boundary. [Compilation reader and writer](first_pass_results.py) · [Round-trip test](../../tests/unit/io/test_first_pass_results.py)
- `ImageData` writes `image_<index>_data.npy` and stores elapsed hours in `time_data.npy`. Its reader pairs available image indices with their times and returns per-plate arrays in row, column, time order. Preserve missing plate slots and time alignment when handling heterogeneous plate shapes or sparse projects. [Image data](image_data.py) · [Array layout tests](../../tests/unit/io/test_image_data.py) · [Archived analysis tests](../../tests/integration/test_archived_analysis.py)
