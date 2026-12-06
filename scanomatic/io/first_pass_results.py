import os
from collections.abc import Sequence
from copy import deepcopy
from enum import Enum
from glob import glob
from itertools import chain
from typing import Optional, Self

from scanomatic.io.jsonizer import dump, load_first_model, load_models
from scanomatic.io.logger import get_logger
from scanomatic.io.paths import Paths
from scanomatic.models.compile_project_model import (
    CompileImageAnalysisModel,
    CompileInstructionsModel,
)
from scanomatic.models.fixture_models import FixturePlateModel
from scanomatic.models.scanning_model import ScanningModel
from scanomatic.models.validators.validate import validate


class FIRST_PASS_SORTING(Enum):
    Index = 1
    Time = 2


class CompilationResults:
    def __init__(
        self,
        compilation_path: str | None = None,
        compile_instructions_path: str | None = None,
        scanner_instructions_path: str | None = None,
        sort_mode: FIRST_PASS_SORTING = FIRST_PASS_SORTING.Time,
    ) -> None:
        self._logger = get_logger("Compilation results")
        self._compilation_path = compilation_path
        self._compile_instructions: Optional[CompileInstructionsModel] = None
        self._scanner_instructions: Optional[ScanningModel] = None
        self.load_scanner_instructions(scanner_instructions_path)
        self._plates = None
        self._plate_position_keys = None
        self._image_models: list[CompileImageAnalysisModel] = []
        self._used_models: list[CompileImageAnalysisModel] = []
        self._current_model: Optional[CompileImageAnalysisModel] = None
        if compile_instructions_path:
            self._load_compile_instructions(compile_instructions_path)
        if compilation_path:
            self._load_compilation(compilation_path, sort_mode=sort_mode)

    @classmethod
    def create_from_data(
        cls,
        path: str | None,
        compile_instructions: CompileInstructionsModel | None,
        image_models: Sequence[CompileImageAnalysisModel],
        used_models: Sequence[CompileImageAnalysisModel] | None = None,
        scan_instructions: ScanningModel | None = None,
    ) -> Self:
        if used_models is None:
            used_models = []

        new = cls()
        new._compilation_path = path
        new._compile_instructions = deepcopy(compile_instructions)
        new._image_models = deepcopy(list(image_models))
        new._used_models = deepcopy(list(used_models))
        new._scanner_instructions = scan_instructions
        return new

    def load_scanner_instructions(self, path: Optional[str] = None) -> None:
        if path is None:
            if self._compilation_path is None:
                return
            try:
                path = glob(os.path.join(
                    os.path.dirname(self._compilation_path),
                    Paths().scan_project_file_pattern.format('*'),
                ))[0]
            except IndexError:
                self._logger.warning(
                    "No information of start time of project, can't safely be joined with others",  # noqa: E501
                )
                return

        self._scanner_instructions = load_first_model(path, ScanningModel)

    def _load_compile_instructions(self, path: str) -> None:
        self._compile_instructions = load_first_model(path, CompileInstructionsModel)
        if self._compile_instructions is None:
            self._logger.error(f"Could not load path {path}")

    def _load_compilation(
        self, path: str, sort_mode: FIRST_PASS_SORTING = FIRST_PASS_SORTING.Time
    ) -> None:
        images = load_models(path, CompileImageAnalysisModel)
        if not images:
            self._logger.error(f"Could not load any images from {path}")
            images = []
        else:
            self._logger.info(f"Loaded {len(images)} compiled images")

        self._reindex_plates(images)

        models = deepcopy(images)
        if sort_mode is FIRST_PASS_SORTING.Time:
            for (index, m) in enumerate(sorted(
                models,
                key=lambda x: x.image.time_stamp,
            )):
                m.image.index = index
            self._image_models = models
        else:
            inject_time = 0.
            previous_time = 0.
            for (index, m) in enumerate(models):
                m.image.index = index
                if m.image.time_stamp < previous_time:
                    inject_time += previous_time - m.image.time_stamp
                m.image.time_stamp += inject_time
            self._image_models = models

    @staticmethod
    def _reindex_plates(images: Sequence[CompileImageAnalysisModel]) -> None:
        for image in images:
            if image and image.fixture and image.fixture.plates:
                for plate in image.fixture.plates:
                    plate.index -= 1

    def __len__(self) -> int:
        return self.total_number_of_images

    def __getitem__(self, item: int) -> Optional[CompileImageAnalysisModel]:
        if not self._image_models:
            return None

        if item < 0:
            item %= len(self._image_models)

        try:
            return sorted(
                self._image_models,
                key=lambda x: x.image.time_stamp
            )[item]
        except (ValueError, IndexError):
            return None

    def keys(self) -> Sequence[int]:
        if self._image_models is None:
            return []
        return list(range(len(self._image_models)))

    def __add__(self, other: "CompilationResults") -> "CompilationResults":
        start_time_difference = other.start_time - self.start_time

        other_start_index = 1 + max(
            (entry.image.index for entry in chain(self._image_models, self._used_models)),
            default=-1,
        )
        other_directory = os.path.dirname(other._compilation_path or "")
        joined = CompilationResults.create_from_data(
            self._compilation_path,
            self._compile_instructions,
            self._image_models,
            self._used_models,
            self._scanner_instructions,
        )

        for source, target in (
            (other._image_models, joined._image_models),
            (other._used_models, joined._used_models),
        ):
            shifted = deepcopy(source)
            for entry in shifted:
                entry.image.time_stamp += start_time_difference
                entry.image.index += other_start_index
                self._update_image_path_if_needed(entry, other_directory)
            target[:0] = shifted

        joined._image_models.sort(key=lambda entry: entry.image.time_stamp)
        return joined

    def _update_image_path_if_needed(
        self, model: CompileImageAnalysisModel, directory: str
    ) -> None:
        if os.path.isfile(model.image.path):
            return
        candidate = os.path.join(directory, os.path.basename(model.image.path))
        if os.path.isfile(candidate):
            model.image.path = candidate
        else:
            self._logger.warning(f"Couldn't locate the file {model.image.path}")

    @property
    def start_time(self) -> float:
        if self._scanner_instructions:
            return self._scanner_instructions.start_time
        self._logger.warning(
            "No scanner instructions have been loaded, start time unknown",
        )
        return 0.

    @property
    def compile_instructions(self) -> CompileInstructionsModel | None:
        return self._compile_instructions

    @property
    def plates(self) -> Sequence[FixturePlateModel] | None:
        res = self[-1]
        if res:
            return res.fixture.plates
        return None

    @property
    def last_index(self) -> int:
        return len(self._image_models) - 1

    @property
    def total_number_of_images(self) -> int:
        return len(self._image_models) + len(self._used_models)

    @property
    def current_image(self) -> CompileImageAnalysisModel | None:
        return self._current_model

    @property
    def current_absolute_time(self) -> float:
        image = self.current_image
        instructions = self.compile_instructions
        if image is None or instructions is None:
            raise ValueError("A current image and compile instructions are required")
        return image.image.time_stamp + instructions.start_time

    def recycle(self) -> None:
        self._image_models += self._used_models
        self._used_models = []
        self._current_model = None

    def get_next_image_model(self) -> Optional[CompileImageAnalysisModel]:
        model = self[-1]
        self._current_model = model
        if model:
            self._image_models.remove(model)
            self._used_models.append(model)
        return model

    def dump(
        self,
        directory: str | os.PathLike[str],
        new_name: str | None = None,
        force_dump_scan_instructions: bool = False,
    ) -> None:
        self._logger.warning(
            """This functionality has not fully been tested,
            if you test it and it works fine let Martin know.
            If it doesn't work, let him know too.""",
        )
        directory = os.path.abspath(directory)
        os.makedirs(directory)
        if new_name is None:
            new_name = os.path.basename(directory)

        images = []
        for image in sorted(self._image_models, key=lambda entry: entry.image.index):
            model = deepcopy(image)
            self._update_image_path_if_needed(model, directory)
            if validate(model):
                # The compilation format numbers plates from one.
                for plate in model.fixture.plates:
                    plate.index += 1
                images.append(model)
        compilation = os.path.join(directory, Paths().project_compilation_pattern.format(new_name))
        if not dump(images, compilation):
            return

        compile_instructions = os.path.join(
            directory,
            Paths().project_compilation_instructions_pattern.format(new_name),
        )
        dump(
            self._compile_instructions,
            compile_instructions,
        )

        if (
            not glob(os.path.join(
                directory,
                Paths().scan_project_file_pattern.format('*'),
            ))
            or force_dump_scan_instructions
        ):

            scan_instructions = os.path.join(
                directory,
                Paths().scan_project_file_pattern.format(new_name),
            )
            dump(
                self._scanner_instructions,
                scan_instructions,
            )
