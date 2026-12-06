import re
from collections.abc import Sequence
from enum import Enum, auto
from typing import Generic, TypeVar

import scanomatic.generics.model as model
from scanomatic.models import PinningFormats


class DefaultPinningFormats(Enum):
    Format_96__8x12 = (8, 12)
    Format_384__16x24 = (16, 24)
    Format_1536__32x48 = (32, 48)
    Format_6144__64x96 = (64, 96)

    def human_readable(self) -> str:
        return re.sub(
            r'Format_(\d+)__(\d+)x(\d+)',
            r'\2 x \3 (\1)',
            self.name
        )


class IMAGE_ROTATIONS(Enum):
    Landscape = 0
    Portrait = 1
    Unknown = 2


class COMPARTMENTS(Enum):
    Total = 0
    Background = 1
    Blob = 2


class MEASURES(Enum):
    Count = 0
    Sum = 1
    Mean = 2
    Median = 3
    Perimeter = 4
    IQR = 5
    IQR_Mean = 6
    Centroid = 7


class VALUES(Enum):
    Pixels = 0
    Grayscale_Targets = 1
    Cell_Estimates = 2


class AnalysisModelFields(Enum):
    cell_count_calibration = auto()
    cell_count_calibration_id = auto()
    compilation = auto()
    compile_instructions = auto()
    pinning_matrices = auto()
    use_local_fixture = auto()
    email = auto()
    stop_at_image = auto()
    output_directory = auto()
    focus_position = auto()
    suppress_non_focal = auto()
    animate_focal = auto()
    one_time_positioning = auto()
    one_time_grayscale = auto()
    grid_images = auto()
    grid_model = auto()
    image_data_output_item = auto()
    image_data_output_measure = auto()
    chain = auto()
    plate_image_inclusion = auto()


class AnalysisModel(model.Model):
    def __init__(
        self,
        *,
        compilation: str = "",
        compile_instructions: str = "",
        pinning_matrices: PinningFormats = ((32, 48), (32, 48), (32, 48), (32, 48)),
        use_local_fixture: bool = False,
        email: str = "",
        stop_at_image: int = -1,
        output_directory: str = "analysis",
        focus_position: tuple[int, int, int] | None = None,
        suppress_non_focal: bool = False,
        animate_focal: bool = False,
        one_time_positioning: bool = True,
        one_time_grayscale: bool = False,
        grid_images: Sequence[int] | None = None,
        grid_model: "GridModel",
        image_data_output_item: COMPARTMENTS = COMPARTMENTS.Blob,
        image_data_output_measure: MEASURES = MEASURES.Sum,
        chain: bool = True,
        plate_image_inclusion: Sequence[str | None] | None = None,
        cell_count_calibration: tuple[float, ...] | None = None,
        cell_count_calibration_id: str | None = None,
    ) -> None:
        self.cell_count_calibration = cell_count_calibration
        self.cell_count_calibration_id = cell_count_calibration_id
        self.compilation: str = compilation
        self.compile_instructions: str = compile_instructions
        self.pinning_matrices: PinningFormats = pinning_matrices
        self.use_local_fixture: bool = use_local_fixture
        self.email: str = email
        self.stop_at_image: int = stop_at_image
        self.output_directory: str = output_directory
        self.focus_position = focus_position
        self.suppress_non_focal: bool = suppress_non_focal
        self.animate_focal: bool = animate_focal
        self.one_time_positioning: bool = one_time_positioning
        self.one_time_grayscale: bool = one_time_grayscale
        self.grid_images = grid_images
        self.grid_model: GridModel = grid_model
        self.image_data_output_item = image_data_output_item
        self.image_data_output_measure = image_data_output_measure
        self.chain = chain
        self.plate_image_inclusion = plate_image_inclusion
        super().__init__()


class GridModelFields(Enum):
    use_utso = auto()
    median_coefficient = auto()
    manual_threshold = auto()
    grid = auto()
    gridding_offsets = auto()
    reference_grid_folder = auto()


class GridModel(model.Model):
    def __init__(
        self,
        use_utso: bool = True,
        median_coefficient: float = 0.99,
        manual_threshold: float = 0.05,
        grid: tuple[tuple[float, ...], ...] | None = None,
        gridding_offsets: Sequence[Sequence[int] | None] | None = None,
        reference_grid_folder: str | None = None,
    ) -> None:
        self.use_utso: bool = use_utso
        self.median_coefficient: float = median_coefficient
        self.manual_threshold: float = manual_threshold
        self.grid = grid
        self.gridding_offsets = gridding_offsets
        self.reference_grid_folder = reference_grid_folder
        super().__init__()

    def __hash__(self) -> int:
        return id(self)


class AnalysisFeaturesFields(Enum):
    data = auto()
    shape = auto()
    index = auto()


FeatureData = TypeVar("FeatureData")


class AnalysisFeatures(model.Model, Generic[FeatureData]):
    def __init__(
        self,
        index: int | tuple[int, int] | COMPARTMENTS = -1,
        data: FeatureData | None = None,
        shape: tuple[int, ...] = (),
    ) -> None:
        self.data = data
        self.shape = shape
        self.index = index
        super().__init__()

    @property
    def populated_data(self) -> FeatureData:
        if self.data is None:
            raise ValueError("This analysis feature has no data")
        return self.data

    def __hash__(self) -> int:
        return id(self)
