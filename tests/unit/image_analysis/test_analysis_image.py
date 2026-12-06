from unittest.mock import Mock

from scanomatic.image_analysis.analysis_image import ProjectImage
from scanomatic.io.first_pass_results import CompilationResults
from scanomatic.models.factories.analysis_factories import AnalysisModelFactory


def test_blank_and_omitted_plate_selections_include_all_images() -> None:
    # The experiment API represents the trailing blank in "0-4;" as None.
    model = AnalysisModelFactory.create(
        pinning_matrices=((8, 12),) * 3,
        plate_image_inclusion=('0-4', None),
    )
    compilation = Mock(spec=CompilationResults)
    compilation.keys.return_value = range(7)

    project = ProjectImage(model, compilation)

    assert project.image_inclusions == {
        0: set(range(5)),
        1: set(range(7)),
        2: set(range(7)),
    }
