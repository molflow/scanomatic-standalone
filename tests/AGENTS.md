# Testing Scan-o-Matic

## Choose a test by the behavior that could break

| Change | Where to test it |
| --- | --- |
| A calculation, model, validator or route response | Add a focused case under [unit/](unit/) in the matching package. Flask's test client can exercise a request and its JSON error response in process. See the [API tests](unit/ui_server/test_data_api.py). |
| Data crossing a file or module boundary | Use [integration/](integration/). The [analysis effector test](integration/test_analysis_effector.py) copies project inputs into `tmp_path` before writing results. The [queue test](integration/test_job_queue.py) reopens saved state and checks job order and priority. |
| A browser flow or a job crossing HTTP, the backend and project storage | Use [system/](system/). The [project workflow](system/test_project_workflow.py) uploads TIFFs, submits compilation once with chaining enabled, and checks timestamps, growth curves, yield and QC flags through the public API. |
| JavaScript API calls or component behavior | The Jasmine tests live under [js/tests](../scanomatic/ui_server_data/js/tests/). Run `npm test` from the repository root. [Karma configuration](../karma.conf.js) |

## Run focused checks

Run commands from the repository root after developer setup. A fresh `SCANOMATIC_DATA` isolates Python settings from a developer's installation. For example, the following runs the five-scan feature extraction regression.

```bash
SCANOMATIC_DATA="$(mktemp -d)" uv run --no-sync python -m pytest -q tests/integration/test_archived_analysis.py::test_five_archived_scans_produce_growth_yields_and_aligned_phases
```

For the complete scan-to-QC path, run `uv run --no-sync python -m pytest -q tests/system/test_project_workflow.py` on the Docker host. The session-scoped `scanomatic` fixture discovers the assigned loopback port and waits for backend status. Use its URL and `wait_for_json` when testing asynchronous jobs. The Compose override provides disposable volumes and read-only input fixtures. Browser cases using the `browser` fixture run in both Chrome and Firefox. Physical scanner capture and power control require hardware. [System fixtures](system/conftest.py) · [HTTP helpers](system/http.py) · [Compose override](system/docker-compose.override.yml) · [Full suite and prerequisites](../README.md#system-tests)

## Work with the archive

The [fixture inventory](integration/fixtures/samsung/README.md) identifies which files are historical inputs, converted configurations and saved measurements. The five-scan regression reads historical curves directly. The seven-scan Compose test reprocesses pixels and compares both the current numerical baseline and the normalized historical curve shapes. When updating an expected value, record its source and the reason it changed alongside the fixture. The [growth-series notes](integration/fixtures/samsung/growth-series/README.md) document coordinates, timing, transformations and tolerances.
