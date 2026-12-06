#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export SCANOMATIC_DATA="$PWD/.scanomatic-dev/settings"

case "${1:-setup}" in
  setup)
    uv sync --locked --all-extras
    npm ci
    npm run build
    uv run --no-sync python - <<'PY'
import os
from pathlib import Path

from scanomatic.io.jsonizer import dumps
from scanomatic.io.power_manager import POWER_MANAGER_TYPE
from scanomatic.models.factories.settings_factories import ApplicationSettingsFactory


def write_default(destination: Path, contents: bytes) -> None:
    try:
        with destination.open("xb") as stream:
            stream.write(contents)
    except FileExistsError:
        pass


settings_dir = Path(os.environ["SCANOMATIC_DATA"])
config_dir = settings_dir / "config"
config_dir.mkdir(parents=True, exist_ok=True)
projects_dir = settings_dir.parent / "projects"
projects_dir.mkdir(exist_ok=True)

defaults_dir = Path("data/config")
for name in (
    "calibration.data",
    "calibration.polynomials",
    "grayscales.cfg",
    "rpc.config",
    "scanners.sane.json",
):
    write_default(config_dir / name, (defaults_dir / name).read_bytes())

settings = ApplicationSettingsFactory.create()
settings.paths.projects_root = str(projects_dir)
settings.number_of_scanners = 0
settings.scanner_names = []
settings.power_manager.type = POWER_MANAGER_TYPE.notInstalled
write_default(config_dir / "main.config", dumps(settings).encode("utf-8"))
PY
    printf '\nDevelopment setup is ready. Start Scan-o-Matic with bash tools/dev.sh run.\n'
    ;;
  run)
    shift
    if [[ ! -f "$SCANOMATIC_DATA/config/main.config" ]]; then
      printf 'Run bash tools/dev.sh setup first to initialize developer settings.\n' >&2
      exit 1
    fi
    exec uv run --no-sync scan-o-matic --no-browser --host 127.0.0.1 "$@"
    ;;
  *)
    printf 'Usage: bash tools/dev.sh [setup | run [scan-o-matic options]]\n' >&2
    exit 2
    ;;
esac
