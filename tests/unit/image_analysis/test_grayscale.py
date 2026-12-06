from pathlib import Path

import pytest

from scanomatic.image_analysis import grayscale


def test_get_grayscale_names_uses_fallback_when_user_config_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fallback_path = tmp_path / "grayscales.cfg"
    fallback_path.write_text("[Kodak]\nsections = 23\n")

    monkeypatch.setattr(grayscale, "_GRAYSCALE_PATH", str(tmp_path / "missing.cfg"))
    monkeypatch.setattr(grayscale, "_GRAYSCALE_FALLBACK_PATH", str(fallback_path))
    monkeypatch.setattr(grayscale, "_GRAYSCALE_CONFIGS", grayscale.configparser.ConfigParser())

    assert grayscale.get_grayscale_names() == ["Kodak"]


def test_bundled_grayscales_parse_default_flag_and_numeric_targets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = grayscale.configparser.ConfigParser()
    config.read(grayscale._GRAYSCALE_FALLBACK_PATH)
    monkeypatch.setattr(grayscale, "_GRAYSCALE_CONFIGS", config)
    assert grayscale.get_grayscale("Kodak").default is True
    silver_fast = grayscale.get_grayscale("SilverFast")
    assert silver_fast.default is False
    assert len(silver_fast.targets) == silver_fast.sections
    assert all(isinstance(value, float) for value in silver_fast.targets)
