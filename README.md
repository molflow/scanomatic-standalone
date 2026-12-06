# Scan-o-matic (program) and scanomatic (python module)

This project contains the code for the massive microbial phenotyping platform Scan-o-matic.

Scan-o-matic was published in [G3 in September 2016](https://doi.org/10.1534/g3.116.032342).

See the [upstream Scan-o-Matic wiki](https://github.com/Scan-o-Matic/scanomatic/wiki) for background and usage. Follow the setup instructions below for this repository.

## Setting up and running

The scanner deployment runs the web UI and local backend in one Compose container on a Linux host with scanner access through `/dev/bus/usb`. For development with archived data, see the [developer quick start](#quick-start) or [system tests](#system-tests).

### Build from this checkout

```bash
git clone https://github.com/molflow/scanomatic-standalone.git
cd scanomatic-standalone
docker compose up --build -d
```

Open `http://localhost:5000` on the Docker host. Omit `-d` to run in the foreground.

### Settings and project data

Both Compose setups bind `./.scan-o-matic` for settings and `./somprojects` for project data by default. To use persistent directories elsewhere on the host, set `SOM_SETTINGS` and `SOM_PROJECTS_ROOT` in a [Compose `.env` file](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/) alongside the Compose file, or export them before starting Compose. For example, on a host where these directories are available, use the following values.

```dotenv
SOM_SETTINGS=/srv/scanomatic/settings
SOM_PROJECTS_ROOT=/srv/scanomatic/projects
```

Compose mounts the project directory at `/somprojects` inside the container. When reusing an existing settings directory, its saved `paths.projects_root` must also be `/somprojects`. Keep native developer settings in their dedicated `.scanomatic-dev` directory.

### Run a published image

On the scanner host, save this example as `compose.yml`. The fixed image tag selects a specific release.

```yaml
services:
  scanomatic:
    image: ghcr.io/molflow/scanomatic-standalone:3.1.2
    privileged: true
    ports:
      - "5000:5000"
    environment:
      - LOGGING_LEVEL=20
    volumes:
      - ${SOM_SETTINGS:-./.scan-o-matic}:/root/.scan-o-matic
      - ${SOM_PROJECTS_ROOT:-./somprojects}:/somprojects
      - /dev/bus/usb:/dev/bus/usb
```

Run `docker compose up -d` from the directory containing `compose.yml` and open `http://localhost:5000` on the Docker host.

### Reporting issues

Open an issue with the application version and relevant logs. The backend and UI logs are `logs/server.log` and `logs/ui_server.log` under the settings directory. For Compose, that directory is `SOM_SETTINGS` or `./.scan-o-matic` by default. For the developer launcher, it is `.scanomatic-dev/settings`.

For project-specific issues, include the project logs and relevant instructions or compilation files, such as `.scan.instructions`, `.project.compilation.instructions`, or `.project.compilation`. Redact credentials and sensitive project details before attaching files.

## Developers

### Quick start

For native development on Linux or WSL, install Python 3.13, Node.js 22, and uv, then run these commands from the checkout.

```bash
bash tools/dev.sh setup
bash tools/dev.sh run
```

For VS Code on Linux, macOS, or WSL, open a regular clone or linked Git worktree and choose **Dev Containers: Reopen in Container**. Choose **Dev Containers: Rebuild Container** to update an existing Dev Container. The host Docker Compose plugin starts the editor container and VS Code runs the same setup command during creation. Run `bash tools/dev.sh run` in the container terminal. VS Code forwards port 5000.

Open `http://localhost:5000`. In a second terminal, `npm run dev` rebuilds the frontend after edits. Refresh the browser to see the new assets. Rerun `bash tools/dev.sh setup` when the dependency lockfiles change.

Developer settings and projects live in `.scanomatic-dev/settings` and `.scanomatic-dev/projects`. Setup fills in missing defaults and preserves existing settings. New developer settings start with scanner hardware disabled. For concurrent native sessions, choose different web ports with `bash tools/dev.sh run --port 5001` and different RPC ports in each checkout's `.scanomatic-dev/settings/config/rpc.config`.

### Tests and quality assurance

After running the developer setup, use the locked Python tools for local checks.

```bash
uv run --no-sync ruff check
SCANOMATIC_DATA="$(mktemp -d)" uv run --no-sync python -m pytest tests/unit tests/integration
```

Run the frontend checks with `npm run lint` and `npm test`. The Dev Container provides Chromium. For native development, install Chrome or Chromium and set `CHROME_BIN` to its executable if Karma cannot find it.

#### Type checking

After developer setup, run `uv run --no-sync ty check` and `uv run --no-sync ruff check`. Local runs, tox and CI read the same settings from `pyproject.toml`. ty checks Python files from the repository root, including the application, tests, tools and new service directories. Every ty rule is enabled as an error. Ruff requires argument and return annotations and flags explicit `Any` in function signatures.

#### System tests

The [Samsung archive samples](tests/integration/fixtures/samsung/) cover historical project settings, instrument fixture geometry, real scan strips and saved numerical results. The Compose suite uploads seven [portrait scans of one plate](tests/integration/fixtures/samsung/growth-series/README.md), compiles the project and checks the growth curves, growth yield and QC flags for two colonies over HTTP. A separate test checks a fixture image's grayscale measurements against the original scan's recorded values.

Run the system suite from the checkout on the Docker host. It requires Python 3.13, uv, Docker Compose 2.24.4 or newer, Firefox and geckodriver, and Chrome and ChromeDriver. Run `uvx --with tox-uv tox -e system` on a desktop or `xvfb-run -a uvx --with tox-uv tox -e system` on a headless Linux host with Xvfb. GitHub Actions also runs the suite on pull requests.

The system test override uses disposable settings and project volumes and a dynamically assigned loopback port. The suite also exercises browser navigation and analysis submission, scanner upload validation, backend status and settings updates. Integration tests check numerical outputs against fixtures and confirm that queued jobs and priorities reload from disk. Unit tests cover model and API contracts, including the response when the backend is offline.

For a service split, run these same system tests against the candidate Compose stack. Also validate recovery after an independent backend restart, upgrade and rollback using a copied installation, and scanner detection, power control, and capture on a Linux host with the intended hardware.
