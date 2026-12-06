import os
from collections.abc import Callable
from io import FileIO
from typing import Literal, overload
from weakref import proxy


@overload
def safe_load(
    path: str | os.PathLike[str], return_string: Literal[False] = False
) -> "SafeProxyFileObject": ...


@overload
def safe_load(path: str | os.PathLike[str], return_string: Literal[True]) -> str: ...


def safe_load(
    path: str | os.PathLike[str], return_string: bool = False
) -> "SafeProxyFileObject | str":
    version_compatibility = _RefactoringPhases()
    fh = SafeProxyFileObject(path, version_compatibility)
    version_compatibility.io = proxy(fh)
    if return_string:
        with fh:
            return b"".join(fh.readlines()).decode("latin-1")
    return fh


class _RefactoringPhases:
    """Rewrite references to phase classes from older protocol-zero pickles."""

    def __init__(self) -> None:
        self.io: SafeProxyFileObject | None = None

    def __call__(self, line: bytes) -> bytes:
        module = b"scanomatic.data_processing.curve_phase_phenotypes"
        if not line.endswith(module) or self.io is None:
            return line
        position = self.io.tell()
        next_line = self.io.readline()
        self.io.seek(position)
        replacements = {
            b"VectorPhenotypes": b"features",
            b"CurvePhasePhenotypes": b"analysis",
            b"CurvePhases": b"segmentation",
            b"CurvePhaseMetaPhenotypes": b"features",
        }
        for name, location in replacements.items():
            if next_line.startswith(name):
                return line[:-len(module)] + b"scanomatic.data_processing.phases." + location
        return line


class SafeProxyFileObject(FileIO):
    def __init__(
        self, name: str | os.PathLike[str], *validation_functions: Callable[[bytes], bytes]
    ) -> None:
        super().__init__(name, "rb")
        self._validation_functions = validation_functions

    def readline(self, size: int | None = -1, /) -> bytes:
        raw = super().readline(-1 if size is None else size)
        line = raw.rstrip(b"\r\n")
        for validate in self._validation_functions:
            line = validate(line)
        return line + raw[len(raw.rstrip(b"\r\n")):]
