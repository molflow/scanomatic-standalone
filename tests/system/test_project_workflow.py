from http import HTTPStatus
from statistics import mean
from typing import Literal

import pytest
import requests
from pydantic import BaseModel, FiniteFloat, TypeAdapter

from tests.integration.archived_growth import GROWTH_SERIES, load_growth_series
from tests.system.http import (
    HTTP_TIMEOUT,
    AnalysisInstructions,
    post_scan,
    wait_for_json,
)


class MeasuredCurve(BaseModel):
    success: Literal[True]
    time_data: list[FiniteFloat]
    raw_data: list[FiniteFloat]
    smooth_data: list[FiniteFloat]


def growth_progress(values: list[float]) -> list[float]:
    increase = values[-1] - values[0]
    assert increase > 0, values
    return [(value - values[0]) / increase for value in values]


def test_uploaded_scan_reaches_analysis_results(scanomatic: str) -> None:
    reference = load_growth_series()
    project = 'pipeline'
    compilation = f'{project}.project.compilation'
    output = 'analysis'
    for frame in reference.frames:
        response = post_scan(
            scanomatic, project, (GROWTH_SERIES / frame.file).read_bytes(),
            index=frame.index, seconds=frame.seconds,
        )
        assert response.status_code == HTTPStatus.CREATED, response.text

    response = requests.get(
        f'{scanomatic}/api/compile/image_list/root/{project}', timeout=HTTP_TIMEOUT
    )
    assert response.status_code == HTTPStatus.OK, response.text
    assert response.json()['images'] == [
        {'index': index, 'file': f'pipeline_{frame.index:04d}_{frame.seconds:.4f}.tiff'}
        for index, frame in enumerate(reference.frames)
    ]

    response = requests.post(
        scanomatic + '/api/project/compile',
        json={
            'path': f'root/{project}',
            'local': True,
            'chain': True,
            'pinning_matrices': [[32, 48]],
        },
        timeout=HTTP_TIMEOUT,
    )
    assert response.status_code == HTTPStatus.OK, response.text

    last_frame = len(reference.frames) - 1
    wait_for_json(
        f'{scanomatic}/api/tools/path/root/{project}/{output}/image_{last_frame}_data.npy',
        lambda payload: payload.get('exists') is True,
        params={'isDirectory': 0},
        timeout=60 + 30 * len(reference.frames),
    )
    payload = wait_for_json(
        f'{scanomatic}/api/analysis/instructions/{project}/{output}',
        lambda payload: bool(payload.get('instructions')),
    )
    instructions = AnalysisInstructions.model_validate(payload["instructions"])
    assert instructions.compilation.endswith(f'/{project}/{compilation}')
    assert instructions.pinning_matrices == [[32, 48]]

    results = wait_for_json(
        f'{scanomatic}/api/results/browse/{project}/{output}',
        lambda payload: payload.get('is_project') is True,
        timeout=120 + 20 * len(reference.frames),
    )
    analysis_path = results['analysis_instructions']
    assert isinstance(analysis_path, str) and analysis_path.endswith(f'/{project}/{output}')
    response = requests.get(
        f'{scanomatic}/api/results/phenotype/ExperimentGrowthYield/0/{project}/{output}',
        timeout=HTTP_TIMEOUT,
    )
    assert response.status_code == HTTPStatus.OK, response.text
    phenotype = response.json()
    assert phenotype['success'] is True and phenotype['phenotype'] == 'ExperimentGrowthYield', phenotype
    yields = TypeAdapter(list[list[float | None]]).validate_python(phenotype['data'])
    marked: set[tuple[int, int]] = set()
    for label in ('NoGrowth', 'BadData', 'Empty', 'UndecidedProblem'):
        rows, columns = TypeAdapter(tuple[list[int], list[int]]).validate_python(phenotype[label])
        marked.update(zip(rows, columns, strict=True))

    hours = [frame.seconds / 3600 for frame in reference.frames]
    assert len(reference.wells) >= 2
    for well in reference.wells:
        response = requests.get(
            f'{scanomatic}/api/results/curves/0/{well.row}/{well.column}/{project}/{output}',
            timeout=HTTP_TIMEOUT,
        )
        assert response.status_code == HTTPStatus.OK, response.text
        curve = MeasuredCurve.model_validate_json(response.content)
        assert curve.time_data == pytest.approx(hours)
        assert len(curve.raw_data) == len(curve.smooth_data) == len(hours)
        assert curve.raw_data == pytest.approx(well.raw, rel=reference.relative_tolerance)
        assert growth_progress(curve.raw_data) == pytest.approx(
            growth_progress(well.archived_raw), rel=0, abs=0.05,
        )
        assert (well.row, well.column) not in marked
        value = yields[well.row][well.column]
        assert value == pytest.approx(well.growth_yield, rel=reference.relative_tolerance)
        assert value == pytest.approx(mean(curve.smooth_data[-3:]) - mean(curve.smooth_data[:3]))
