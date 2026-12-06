import json
import os
import re
import time
from enum import Enum
from itertools import chain
from logging import Logger
from subprocess import PIPE, Popen
from typing import Optional, Sequence

from pydantic import TypeAdapter

from scanomatic.io.logger import get_logger
from scanomatic.io.paths import Paths

_logger = get_logger("SANE module")


def get_alive_scanners() -> list[tuple[str, str]]:

    p = Popen(
        ["scanimage", SCAN_FLAGS.ListScanners.value],
        shell=False,
        stdout=PIPE,
        stderr=PIPE,
    )
    stdout, _ = p.communicate()
    return re.findall(
        r'device[^\`]*.(.*libusb[^\`\']*)\' is a (.*) scanner',
        stdout.decode(),
    )


def get_scanner_models() -> list[str]:
    return [k for k in SETTINGS_REPOSITORY]


def get_scanning_modes(scanner_model: str) -> list["SCAN_MODES"]:
    if scanner_model in SETTINGS_REPOSITORY:
        return [
            mode for mode in SCAN_MODES
            if mode in SETTINGS_REPOSITORY[scanner_model]
        ]
    else:
        return []


class SCAN_MODES(Enum):
    TPU = 0
    COLOR = 1
    TPU16 = 2

    def is_tpu(self) -> bool:
        return self.value == 0 or self.value == 2


class SCANNER_DATA(Enum):
    SANEBackend = 0
    Aliases = 1
    DefaultTransparencyWord = 2
    WaitBeforeScan = 3


class SCAN_FLAGS(Enum):
    Source = "--source"
    Format = "--format"
    Resolution = "--resolution"
    Mode = "--mode"
    Left = "-l"
    Top = "-t"
    Width = "-x"
    Height = "-y"
    Depth = "--depth"
    Device = "-d"
    Help = '--help'
    ListScanners = '-L'
    ProgramVersion = '-V'


"""These are default settings that will be overwritten from file.
They will be deprecated in a futre version.
"""
_ScannerSettings = dict[SCANNER_DATA | SCAN_MODES | str, object]
_SCAN_OPTIONS = TypeAdapter(dict[SCAN_FLAGS, str])
_SETTING_ALIASES = TypeAdapter(tuple[str, ...])
SETTINGS_REPOSITORY: dict[str, _ScannerSettings] = {
    "EPSON V700": {
        SCANNER_DATA.WaitBeforeScan: 0,
        SCANNER_DATA.SANEBackend: 'epson2',
        SCANNER_DATA.Aliases: ('GT-X900', 'V700'),
        SCANNER_DATA.DefaultTransparencyWord: 'TPU8x10',
        SCAN_MODES.TPU: {
            SCAN_FLAGS.Source: "Transparency",
            SCAN_FLAGS.Format: "tiff",
            SCAN_FLAGS.Resolution: "600",
            SCAN_FLAGS.Mode: "Gray",
            SCAN_FLAGS.Left: "0",
            SCAN_FLAGS.Top: "0",
            SCAN_FLAGS.Width: "203.2",
            SCAN_FLAGS.Height: "254",
            SCAN_FLAGS.Depth: "8",
        },
        SCAN_MODES.COLOR: {
            SCAN_FLAGS.Source: "Flatbed",
            SCAN_FLAGS.Format: "tiff",
            SCAN_FLAGS.Resolution: "300",
            SCAN_FLAGS.Mode: "Color",
            SCAN_FLAGS.Left: "0",
            SCAN_FLAGS.Top: "0",
            SCAN_FLAGS.Width: "215.9",
            SCAN_FLAGS.Height: "297.18",
            SCAN_FLAGS.Depth: "8",
        },
    },
    "EPSON V800": {
        SCANNER_DATA.WaitBeforeScan: 5,
        SCANNER_DATA.SANEBackend: 'epson2',
        SCANNER_DATA.Aliases: ('GT-X980', 'V800'),
        SCANNER_DATA.DefaultTransparencyWord: 'TPU8x10',
        SCAN_MODES.TPU: {
            SCAN_FLAGS.Source: "Transparency",
            SCAN_FLAGS.Format: "tiff",
            SCAN_FLAGS.Resolution: "600",
            SCAN_FLAGS.Mode: "Gray",
            SCAN_FLAGS.Left: "0",
            SCAN_FLAGS.Top: "0",
            SCAN_FLAGS.Width: "203.2",
            SCAN_FLAGS.Height: "254",
            SCAN_FLAGS.Depth: "8",
        },
        SCAN_MODES.COLOR: {
            SCAN_FLAGS.Source: "Flatbed",
            SCAN_FLAGS.Format: "tiff",
            SCAN_FLAGS.Resolution: "300",
            SCAN_FLAGS.Mode: "Color",
            SCAN_FLAGS.Left: "0",
            SCAN_FLAGS.Top: "0",
            SCAN_FLAGS.Width: "215.9",
            SCAN_FLAGS.Height: "297.18",
            SCAN_FLAGS.Depth: "8",
        },
    },
}


def jsonify_settings(settings: object = None, base: bool = True) -> object:
    if settings is None:
        settings = SETTINGS_REPOSITORY

    if isinstance(settings, dict):
        ret = {}
        for k, v in settings.items():
            if isinstance(k, SCANNER_DATA):
                k = "SCANNER_DATA." + k.name
            elif isinstance(k, SCAN_MODES):
                k = "SCAN_MODES." + k.name
            elif isinstance(k, SCAN_FLAGS):
                k = "SCAN_FLAGS." + k.name

            if isinstance(v, dict):
                v = jsonify_settings(v, False)

            ret[k] = v
    else:
        ret = settings

    if base:
        return json.dumps(
            ret,
            sort_keys=True,
            indent=4,
            separators=(',', ': '),
        )
    else:
        return ret


_SETTINGS_FILE = TypeAdapter(dict[str, dict[str, object]])
_OPTION_VALUES = TypeAdapter(dict[str, str])
_SCANNER_KEYS = {
    f"{setting.__class__.__name__}.{setting.name}": setting
    for setting in (*SCANNER_DATA, *SCAN_MODES)
}
_FLAG_KEYS = {f"SCAN_FLAGS.{flag.name}": flag for flag in SCAN_FLAGS}


def load_json_settings_repo(text: str) -> dict[str, _ScannerSettings]:
    profiles = _SETTINGS_FILE.validate_json(text, strict=True)
    repository = {}
    for name, fields in profiles.items():
        settings: _ScannerSettings = {}
        for field, value in fields.items():
            key = _SCANNER_KEYS.get(field, field)
            if isinstance(key, SCAN_MODES):
                options = _OPTION_VALUES.validate_python(value, strict=True)
                value = {_FLAG_KEYS.get(flag, flag): arg for flag, arg in options.items()}
            settings[key] = value
        repository[name] = settings
    return repository


try:
    with open(Paths().config_sane, 'r') as fp:
        SETTINGS_REPOSITORY = load_json_settings_repo(fp.read())
except IOError:
    _logger.warning(
        "Deprecation warning, no local sane settings present at {0}. Should have been installed!".format(  # noqa: E501
            Paths().config_sane
        ),
    )


class SaneBase:

    _TRANSPARENCY_WORDS = {"TPU", "Transparency"}
    _SETTINGS_ORDER = (
        SCAN_FLAGS.Source,
        SCAN_FLAGS.Format,
        SCAN_FLAGS.Resolution,
        SCAN_FLAGS.Mode,
        SCAN_FLAGS.Left,
        SCAN_FLAGS.Top,
        SCAN_FLAGS.Width,
        SCAN_FLAGS.Height,
        SCAN_FLAGS.Depth,
    )
    _SETTINGS_REPOSITORY = SETTINGS_REPOSITORY
    _PROGRAM = "scanimage"
    _SOURCE_SEPARATOR = "|"
    _SOURCE_PATTERN = re.compile(r'--source ([^\n[]+)')

    @staticmethod
    def get_scan_program() -> str:
        return SaneBase._PROGRAM

    @staticmethod
    def get_program_version() -> bytes:
        p = Popen(
            ['scanimage', SCAN_FLAGS.ProgramVersion.value],
            shell=False,
            stdout=PIPE,
            stderr=PIPE,
        )
        stdout, _ = p.communicate()
        return stdout.strip()

    def __init__(self, model: str | None, scan_mode: SCAN_MODES | str | None) -> None:
        self._logger = get_logger("SANE")
        self.next_file_name = None
        self._model = SaneBase._get_model(model, self._logger)
        self._scan_mode = SaneBase._get_mode(
            scan_mode,
            self._model,
            self._logger,
        )
        self._verified_settings = False
        self._name_for_transparency_mode = None
        self._scan_settings = self._get_copy_of_settings()

    @property
    def model(self) -> str | None:
        return self._model

    @model.setter
    def model(self, model_name: str | None) -> None:

        model = SaneBase._get_model(model_name, self._logger)

        if not model:
            self._logger.error(
                "'{0}' is not a recognized scanner model".format(model_name)
            )

        elif model != self._model:
            self._model = model
            self._name_for_transparency_mode = None
            self._scan_settings = self._get_copy_of_settings()
            self._logger.info("Updated scanner model to {0}".format(model))

    @classmethod
    def _get_model(cls, model: str | None, logger: Logger) -> Optional[str]:
        if model is None:
            return None
        model = model.upper()

        if model not in SaneBase._SETTINGS_REPOSITORY:

            for m, settings in SaneBase._SETTINGS_REPOSITORY.items():
                if any(
                    alias.upper() in model for alias in
                    _SETTING_ALIASES.validate_python(settings.get(SCANNER_DATA.Aliases, ()))
                ):
                    return m

            logger.critical(
                "Model {0} unknown, only have settings for {1}".format(
                    model,
                    list(SaneBase._SETTINGS_REPOSITORY.keys()),
                ),
            )
            return None
        return model

    @classmethod
    def _get_mode(
        cls, scan_mode: SCAN_MODES | str | None, model: str | None, logger: Logger
    ) -> Optional[SCAN_MODES]:
        if not model:
            return None

        if isinstance(scan_mode, str):
            scan_mode = scan_mode.upper()
            if scan_mode == "COLOUR":
                scan_mode = "COLOR"

            try:
                scan_mode = SCAN_MODES[scan_mode]
            except KeyError:
                pass

        if scan_mode not in SaneBase._SETTINGS_REPOSITORY[model]:
            logger.critical(
                "Unknown scan-mode \"{0}\" for {1}, only knows {2}".format(
                    scan_mode,
                    model,
                    list(SaneBase._SETTINGS_REPOSITORY[model].keys()),
                ),
            )

        return scan_mode if isinstance(scan_mode, SCAN_MODES) else None

    def _verify_mode_source(self, device: str) -> bool:
        def _transparency_word(word: str) -> bool:
            return any(
                True for tpu in SaneBase._TRANSPARENCY_WORDS
                if word.upper().startswith(tpu.upper())
            )

        def _select_preferred(words: Sequence[str]) -> str:
            default_word = self._model_settings.get(SCANNER_DATA.DefaultTransparencyWord)
            if (
                self._scan_settings and isinstance(default_word, str)
                and default_word.upper() in (w.upper() for w in words)
            ):
                return tuple(
                    w for w in words if w.upper() == default_word.upper()
                )[0]

            return words[-1]

        proc = Popen(
            [
                SaneBase._PROGRAM,
                SCAN_FLAGS.Device.value,
                device,
                SCAN_FLAGS.Help.value,
            ],
            stdout=PIPE,
            stderr=PIPE,
            shell=False,
        )
        stdout, _ = proc.communicate()
        try:
            sources: Sequence[str] = SaneBase._SOURCE_PATTERN.findall(
                stdout.decode(),
            )
            self._logger.info(
                "Sources matches are {0} for device {1}".format(
                    sources,
                    device,
                ),
            )
            sources = sources[0].split(SaneBase._SOURCE_SEPARATOR)
            sources = tuple(source.strip() for source in sources)
            self._logger.info(
                "Possible modes reported for scanner {0} are {1}".format(
                    device,
                    sources,
                ),
            )
            tpu_sources = tuple(
                source for source in sources if _transparency_word(source)
            )
            self._name_for_transparency_mode = _select_preferred(tpu_sources)
            return True

        except (TypeError, IndexError):
            self._logger.critical(
                "Can't get information about the scanner {0} ({1}, {2})".format(  # noqa: E501
                    device,
                    self._model,
                    self._scan_mode,
                ),
            )
            return False

    @property
    def _model_settings(self) -> _ScannerSettings:
        return self._SETTINGS_REPOSITORY.get(self._model, {}) if self._model else {}

    def _update_mode_source(self) -> None:
        default_word = self._model_settings.get(SCANNER_DATA.DefaultTransparencyWord)
        if (
            self._scan_mode is not None
            and self._scan_mode.is_tpu()
            and not self._verified_settings
            and self._scan_settings is not None
        ):
            source = self._name_for_transparency_mode or default_word
            if isinstance(source, str):
                self._scan_settings[SCAN_FLAGS.Source] = source

    def _get_copy_of_settings(self) -> dict[SCAN_FLAGS, str] | None:

        if (
            self._name_for_transparency_mode is None
            and self._scan_mode is not SCAN_MODES.COLOR
        ):
            self._logger.info(
                "Will verify correct transparency setting for first scan",
            )

        if self._scan_mode is not None and self._scan_mode in self._model_settings:
            return _SCAN_OPTIONS.validate_python(self._model_settings[self._scan_mode], strict=True)
        self._logger.critical("Without known settings, no scanning possible")
        return None

    def get_scan_instructions_as_tuple(
        self, prepend: dict[SCAN_FLAGS, str] | None = None
    ) -> tuple[str, ...]:

        def _dict_to_tuple(
            d: dict[SCAN_FLAGS, str], key_order: Sequence[SCAN_FLAGS] | None = None
        ) -> tuple[str, ...]:

            if key_order is None:
                key_order = list(d.keys())
            else:
                key_order = tuple(key for key in key_order if key in d)
                key_order += tuple(set(d.keys()).difference(key_order))

            return tuple(chain(*((key.value, d[key]) for key in key_order)))

        if prepend:
            prepend_settings = _dict_to_tuple(prepend)
        else:
            prepend_settings = tuple()

        settings = _dict_to_tuple(
            self._scan_settings or {},
            key_order=SaneBase._SETTINGS_ORDER,
        )

        return prepend_settings + settings

    def get_complete_scan_instructions_as_tuple(
        self, prepend: dict[SCAN_FLAGS, str] | None = None
    ) -> tuple[str, ...]:

        return (
            (SaneBase._PROGRAM,)
            + self.get_scan_instructions_as_tuple(prepend=prepend)
        )

    def OpenScanner(
        self,
        mainWindow: object = None,
        ProductName: str | None = None,
        UseCallback: bool = False,
    ) -> None:
        pass

    def Terminate(self) -> None:
        pass

    def AcquireNatively(
        self,
        scanner: str | None = None,
        filename: str | None = None,
        **kwargs: object,
    ) -> bool:
        return self.AcquireByFile(scanner=None, filename=filename, **kwargs)

    def _setup_settings(self, scanner: str | None, max_wait: int = 10) -> bool:
        start_time = time.time()

        while time.time() - start_time < max_wait:
            success = scanner is not None and self._verify_mode_source(scanner)
            if success:
                self._update_mode_source()
                self._verified_settings = True
                return True
            elif self._scan_mode is not None and self._scan_mode.is_tpu():
                time.sleep(0.5)
            else:
                self._verified_settings = True
                return True

        return False

    def AcquireByFile(
        self, scanner: str | None = None, filename: str | None = None, **kwargs: object
    ) -> bool:

        if self._scan_settings is None:
            self._logger.critical("Without settings no scan possible.")
            return False

        elif self._verified_settings is False:
            self._setup_settings(scanner)

        if filename is not None:
            self.next_file_name = filename
        else:
            filename = self.next_file_name

        if filename:

            self._logger.info("Scanning {0}".format(filename))
            attempts = 0
            max_attempts = 5

            while True:

                attempts += 1
                returncode = 0
                stderr = b""

                try:
                    with open(filename, 'wb') as im_fh:
                        if scanner:
                            preprend_settings: Optional[
                                dict[SCAN_FLAGS, str]
                            ] = {SCAN_FLAGS.Device: scanner}
                        else:
                            preprend_settings = None

                        scan_query = self.get_complete_scan_instructions_as_tuple(  # noqa: E501
                            prepend=preprend_settings,
                        )
                        self._logger.info(
                            "Scan-query is:\n{0}".format(
                                " ".join(scan_query),
                            ),
                        )

                        wait = self._model_settings.get(SCANNER_DATA.WaitBeforeScan)
                        if isinstance(wait, (int, float)) and wait:
                            time.sleep(wait)
                        elif attempts > 1:
                            time.sleep(1)

                        scan_proc = Popen(
                            scan_query,
                            stdout=im_fh,
                            stderr=PIPE,
                            shell=False,
                        )
                        _, stderr = scan_proc.communicate()

                        returncode = scan_proc.returncode

                except IOError:
                    self._logger.error(
                        "Could not write to file: {0}".format(filename),
                    )
                    returncode = -1

                else:

                    if returncode:
                        self._logger.critical(
                            "scanimage produced return-code {0}, attempt {1}/{2}".format(  # noqa: E501
                                returncode,
                                attempts,
                                max_attempts,
                            ),
                        )
                        self._logger.critical(
                            "Standard error from scanimage:\n\n{0}\n\n".format(  # noqa: E501
                                stderr.decode(),
                            ),
                        )
                        os.remove(filename)

                if returncode <= 0 or attempts > max_attempts:
                    break

            return returncode == 0

        else:
            return False
