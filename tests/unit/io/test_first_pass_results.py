from pathlib import Path

from scanomatic.io.first_pass_results import FIRST_PASS_SORTING, CompilationResults
from scanomatic.io.jsonizer import copy, load_first_model, load_models
from scanomatic.models.compile_project_model import (
    CompileImageAnalysisModel,
    CompileInstructionsModel,
)
from scanomatic.models.factories.scanning_factory import ScanningModelFactory


def test_compilation_round_trip_preserves_images_and_plate_numbers(tmp_path: Path) -> None:
    fixtures = Path(__file__).parents[2] / "integration" / "fixtures" / "proj1"
    path = fixtures / "proj1.project.compilation"
    instructions = fixtures / "proj1.project.compilation.instructions"
    image = load_models(path, CompileImageAnalysisModel)[0]
    image.image.path = str(fixtures / "proj1_0215_258418.2895.tiff")
    # CompilationResults uses zero-based plate numbers in memory.
    for plate in image.fixture.plates:
        plate.index -= 1
    second_image = copy(image)
    second_image.image.index = image.image.index + 1
    second_image.image.time_stamp = image.image.time_stamp + 600
    job = load_first_model(instructions, CompileInstructionsModel)
    assert job is not None
    results = CompilationResults.create_from_data(
        str(path), job, [second_image, image],
    )
    directory = tmp_path / "archived"
    results.dump(directory)

    saved = directory / "archived.project.compilation"
    saved_instructions = directory / "archived.project.compilation.instructions"
    images = load_models(saved, CompileImageAnalysisModel)
    assert [entry.image.index for entry in images] == [image.image.index, second_image.image.index]
    assert images[0].fixture.plates[0].index == image.fixture.plates[0].index + 1
    assert results.total_number_of_images == len(results.keys()) == 2
    restored = CompilationResults(str(saved), str(saved_instructions), sort_mode=FIRST_PASS_SORTING.Index)
    earliest = restored[0]
    assert earliest is not None
    assert earliest.image.index == 0
    assert earliest.image.time_stamp == image.image.time_stamp
    first = restored.get_next_image_model()
    assert first is not None
    assert first.fixture.plates[0].index == image.fixture.plates[0].index
    assert restored.compile_instructions == results.compile_instructions


def test_join_keeps_consumed_images_and_time_offsets_across_multiple_joins() -> None:
    fixtures = Path(__file__).parents[2] / "integration" / "fixtures" / "proj1"
    path = fixtures / "proj1.project.compilation"
    template = load_models(path, CompileImageAnalysisModel)[0]

    def compilation(start: float, indices: list[int]) -> CompilationResults:
        entries = []
        for n, index in enumerate(indices):
            entry = copy(template)
            entry.image.index = index
            entry.image.time_stamp = n * 10.0
            entries.append(entry)
        return CompilationResults.create_from_data(
            str(path), None, entries, scan_instructions=ScanningModelFactory.create(start_time=start),
        )

    left = compilation(100.0, [0, 3])
    right = compilation(200.0, [0, 1])
    third = compilation(300.0, [0])
    left.get_next_image_model()
    right.get_next_image_model()

    joined = left + right + third
    assert len(joined) == joined.total_number_of_images == 5

    def consume(results: CompilationResults) -> list[tuple[int, float]]:
        images = []
        while (model := results.get_next_image_model()) is not None:
            images.append((model.image.index, model.image.time_stamp))
        return images

    assert consume(joined) == [(6, 200.0), (4, 100.0), (0, 0.0)]
    joined.recycle()
    assert consume(joined) == [(6, 200.0), (5, 110.0), (4, 100.0), (3, 10.0), (0, 0.0)]
    assert consume(left) == [(0, 0.0)]
    assert consume(right) == [(0, 0.0)]
