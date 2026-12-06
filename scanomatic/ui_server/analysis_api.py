import os
from glob import glob
from itertools import chain

from flask import Flask, Response, jsonify, request
from pydantic import ValidationError

from scanomatic.image_analysis.grid_array import GridArray
from scanomatic.io.jsonizer import load_first_model
from scanomatic.io.paths import Paths
from scanomatic.models.analysis_model import AnalysisModel, DefaultPinningFormats
from scanomatic.models.factories.analysis_factories import AnalysisModelFactory
from scanomatic.ui_server.general import (
    convert_path_to_url,
    convert_url_to_path,
    get_search_results,
    json_response,
)

from .general import (
    GridParameters,
    get_image_data_as_array,
    grid_cell_corners,
    json_abort,
)


def add_routes(app: Flask) -> None:
    """

    :param app: The flask webb app
     :type app: Flask
    :return:
    """

    @app.route("/api/analysis/pinning/formats")
    def get_supported_pinning_formats() -> Response:

        return jsonify(
            success=True,
            is_endpoint=True,
            pinning_formats=[
                {
                    "name": pinning.human_readable(),
                    "value": pinning.value,
                }
                for pinning in DefaultPinningFormats
            ]
        )

    @app.route("/api/analysis/image/grid", methods=['POST'])
    def get_gridding_image() -> Response | tuple[Response, int]:

        image = request.files.get('image')
        if image is None:
            return jsonify(success=False, reason="Missing image", is_endpoint=True), 400
        try:
            parameters = GridParameters.model_validate({
                "pinning_format": request.values.getlist("pinning_format"),
                "gridding_correction": request.values.getlist("gridding_correction") or None,
            })
        except ValidationError:
            return json_abort(400, reason="Invalid pinning format or gridding correction")
        im = get_image_data_as_array(image)

        analysis_model = AnalysisModelFactory.create()
        analysis_model.output_directory = ""
        ga = GridArray((None, None), parameters.pinning_format, analysis_model)

        if not ga.detect_grid(im, grid_correction=parameters.gridding_correction):
            return jsonify(
                success=False,
                reason="Grid detection failed",
                is_endpoint=True,
            )

        grid = ga.grid
        xy1, xy2 = grid_cell_corners(ga)

        return jsonify(
            success=True,
            is_endpoint=True,
            xy1=xy1,
            xy2=xy2,
            grid=grid
        )

    @app.route("/api/analysis/instructions", defaults={'project': ''})
    @app.route("/api/analysis/instructions/", defaults={'project': ''})
    @app.route("/api/analysis/instructions/<path:project>")
    def get_analysis_instructions(project: str | None = None) -> Response:

        base_url = "/api/analysis/instructions"

        path = convert_url_to_path(project)

        analysis_file = os.path.join(path, Paths().analysis_model_file)
        model = load_first_model(analysis_file, AnalysisModel)

        analysis_logs = tuple(
            chain(((
                convert_path_to_url("/api/tools/logs/0/0", c),
                convert_path_to_url(
                    "/api/tools/logs/WARNING_ERROR_CRITICAL/0/0", c
                )
            ) for c in glob(os.path.join(path, Paths().analysis_run_log))))
        )

        if model is None:

            return jsonify(**json_response(
                ["urls", "analysis_logs"],
                dict(
                    analysis_logs=analysis_logs,
                    **get_search_results(path, base_url)
                ),
            ))

        def onetime_or_dynamic(value: bool) -> str:
            return 'one-time' if value else 'dynamic'

        return jsonify(**json_response(
            ["urls", "compile_instructions", "analysis_logs"],
            dict(
                instructions={
                    'grayscale': onetime_or_dynamic(model.one_time_grayscale),
                    'positioning':
                        onetime_or_dynamic(model.one_time_positioning),
                    'ccc': model.cell_count_calibration_id,
                    'compilation': model.compilation,
                    'compile_instructions': model.compile_instructions,
                    'email': model.email,
                    'pinning_matrices': model.pinning_matrices,
                    'grid_model': {
                        'gridding_offsets': model.grid_model.gridding_offsets,
                        'reference_grid_folder':
                            model.grid_model.reference_grid_folder,
                    },
                },
                analysis_logs=analysis_logs,
                compile_instructions=[
                    convert_path_to_url(
                        "/api/compile/instructions",
                        model.compile_instructions)],
                **get_search_results(path, base_url),
            ),
        ))
