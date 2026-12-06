# From TIFFs to colony measurements

1. During compilation, [first_pass.analyse](first_pass.py) copies the fixture, identifies orientation markers, updates the plate areas and measures the grayscale strip. The [compile job](../server/compile_effector.py) stores these per-image results in the project compilation.
2. During analysis, [ProjectImage](analysis_image.py) uses the compiled geometry and the pinning matrix for each active plate. [GridArray](grid_array.py) locates the grid and [GridCell](grid_cell.py) measures its individual positions. The [analysis job](../server/analysis_effector.py) passes those features and each image timestamp to [ImageData](../io/image_data.py) for persistence.

## Tracing a measurement

- Plate rectangles use fixture `x` and `y` coordinates. `ProjectImage.get_im_section` bounds them, slices the NumPy image in row/column order and flips the short dimension. Follow that path when debugging mirrored or shifted grids. The [fixture samples](../../tests/integration/fixtures/samsung/fixtures/README.md) document the plate numbers used by different archive formats.
- If an expected frame is missing, check its compilation entry and grayscale section values first. The analysis job skips a frame when its grayscale measurements are absent. When one-time positioning or grayscale is enabled, inspect the reference image as well as the affected frame.
- For changes to image geometry or intensity calibration, use the [archived strip tests](../../tests/integration/test_archived_images.py) and [analysis job tests](../../tests/integration/test_analysis_effector.py). The latter compare generated grid coordinates, grid size and colony measurements to saved outputs. Follow the [numerical pipeline guide](../data_processing/AGENTS.md) for time-series assembly and downstream QC.
