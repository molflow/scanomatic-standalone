# Working on Scan-o-Matic Standalone

The root `docker-compose.yml` runs the Flask UI and XML-RPC backend together as the `scanomatic` service. When changing how they are deployed, preserve the public HTTP routes, CLI entry points and on-disk project formats that existing installations use. The project directory inside the container is `/somprojects`.

## Where to make changes

- `scanomatic/ui_server/` contains the Flask routes. `scanomatic/server/` contains the RPC server, job queue and job execution code.
- `scanomatic/ui_server_data/` contains the frontend source. Webpack generates `js/somlib/` within that directory. Edit the source and use `npm run dev` to rebuild while working.
- For native or VS Code setup, follow the [developer quick start](README.md#quick-start). The developer launcher keeps settings and projects in `.scanomatic-dev/` so changes can be exercised independently of a scanner installation.

## Choosing checks

- For Python changes, run `uv run --no-sync ruff check` after setup. Run unit and integration tests with `SCANOMATIC_DATA="$(mktemp -d)" uv run --no-sync python -m pytest tests/unit tests/integration`. The temporary directory isolates the test settings.
- Run `uv run --no-sync ty check` for the same strict rules and source directories as CI. Keep the concrete types at the factory or loader that produces the value. Validate incoming JSON at the HTTP boundary and preserve the serialized model names and fields in existing projects.
- For frontend changes, run `npm run lint` and `npm test`. Browser prerequisites are in the [test guide](README.md#tests-and-quality-assurance).
- For changes spanning the UI, backend, storage or Compose, run `uvx --with tox-uv tox -e system` from the Docker host. On headless Linux prefix the command with `xvfb-run -a`. The [project workflow test](tests/system/test_project_workflow.py) follows archived TIFF uploads through compilation, analysis and feature extraction, then reads the resulting QC curve over HTTP.
- If service names, ports or image targets change, check the [system test fixture](tests/system/conftest.py), [Compose test override](tests/system/docker-compose.override.yml) and [image publishing workflow](.github/workflows/docker-publish.yml) together. The [system test guide](README.md#system-tests) lists the separate checks for physical scanners and existing installations.
