# Working on Scan-o-Matic Standalone

Scan-o-Matic turns a time series of scanner TIFFs into per-colony growth curves, phenotypes and quality-control (QC) results. This repository builds one Python package and its browser assets. Production Compose currently runs one service, `scanomatic`. Inside it, Flask serves HTTP and a separate XML-RPC process owns the job queue. The `scan-o-matic` launcher starts the UI, which can launch a local backend. The backend entry point is `scan-o-matic_server`. [Launchers](scanomatic/cli.py) · [Compose](docker-compose.yml)

## Find the code for a change

Each guide below covers the code in its directory and links to the callers and tests that cross that boundary.

| If you are changing… | Start here |
| --- | --- |
| HTTP routes, upload handling, job submission or QC responses | [Flask API guide](scanomatic/ui_server/AGENTS.md) |
| Pages, JavaScript, calibration UI or generated bundles | [Browser guide](scanomatic/ui_server_data/AGENTS.md) |
| RPC methods, queue order, scanner ownership or job execution | [Backend guide](scanomatic/server/AGENTS.md) |
| Project files, settings, model serialization or legacy formats | [Storage guide](scanomatic/io/AGENTS.md) · [Model factories](scanomatic/models/factories/) |
| Scan registration, plate gridding and colony measurements | [Image analysis guide](scanomatic/image_analysis/AGENTS.md) |
| Growth curves, phenotypes, phase segmentation or normalization | [Data processing guide](scanomatic/data_processing/AGENTS.md) |
| Test selection, archived fixtures or Compose coverage | [Test guide](tests/AGENTS.md) |

To trace a missing result, follow one TIFF into the project's `.project.compilation` file, then look for `image_<index>_data.npy` and `time_data.npy` in the analysis directory. Feature extraction reads those measurements and saves the state served by the QC API. The UI and workers both access project files. A service split needs to preserve the HTTP routes, CLI commands, on-disk formats and paths referenced by queued jobs. [Scan-to-QC system test](tests/system/test_project_workflow.py)

## Run and verify changes

Run commands from the repository root. Native development uses Python 3.13, Node.js 22 and uv. Run `bash tools/dev.sh setup` and then `bash tools/dev.sh run`. In VS Code, choose **Dev Containers: Reopen in Container**. It runs the same setup. The launcher keeps developer settings and projects in `.scanomatic-dev/` and new developer settings disable scanner hardware. [Developer quick start](README.md#quick-start)

- **Python.** Run `uv run --no-sync ruff check` and `uv run --no-sync ty check`. All ty rules are errors. Give factories and loaders concrete return types and validate structured input at its boundary. Run `SCANOMATIC_DATA="$(mktemp -d)" uv run --no-sync python -m pytest tests/unit tests/integration` to isolate test settings. [Checker configuration](pyproject.toml)
- **Browser.** Run `npm run build`, `npm run lint` and `npm test` from the root. Use `npm run dev` to rebuild assets while editing. [Package scripts](package.json)
- **Across processes or deployment.** Run `uvx --with tox-uv tox -e system` on the Docker host. Prefix it with `xvfb-run -a` on headless Linux. When changing services, ports, mounts or image targets, check the test override and publishing workflow together. [Compose override](tests/system/docker-compose.override.yml) · [Image publishing](.github/workflows/docker-publish.yml) · [Hardware and existing-installation checks](README.md#system-tests)

In deployed Compose, the settings mount is `/root/.scan-o-matic` and the project mount is `/somprojects`. The latter must match the saved `paths.projects_root`. The container entrypoint copies missing defaults from [data/config](data/config/) into the settings mount. For a failing job, start with `logs/server.log` under settings and the project's compilation, analysis or extraction log. [Entrypoint](docker-entrypoint.sh) · [Settings and project data](README.md#settings-and-project-data) · [Log locations](README.md#reporting-issues)
