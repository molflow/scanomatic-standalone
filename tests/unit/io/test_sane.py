import json
from pathlib import Path

import pytest

from scanomatic.io import sane


def test_scanner_profile_keeps_file_format_and_builds_command(monkeypatch: pytest.MonkeyPatch) -> None:
    path = Path(__file__).parents[3] / "data/config/scanners.sane.json"
    raw = json.loads(path.read_text())
    raw["EPSON V700"]["Vendor.Settings"] = {"mode": "enhanced"}
    profiles = sane.load_json_settings_repo(json.dumps(raw))
    encoded = sane.jsonify_settings(profiles)
    assert isinstance(encoded, str)
    assert json.loads(encoded) == raw

    monkeypatch.setattr(sane.SaneBase, "_SETTINGS_REPOSITORY", profiles)
    scanner = sane.SaneBase("GT-X900", "TPU16")
    instructions = scanner.get_scan_instructions_as_tuple()
    assert scanner.model == "EPSON V700"
    assert instructions[instructions.index("--depth") + 1] == "16"
