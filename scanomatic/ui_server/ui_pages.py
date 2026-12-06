import os

from flask import Flask, Response, abort, redirect, render_template, send_from_directory
from werkzeug.wrappers import Response as WerkzeugResponse

from scanomatic.data_processing.project import path_has_saved_project_state
from scanomatic.io.app_config import Config
from scanomatic.io.paths import Paths

from .general import (
    convert_url_to_path,
    serve_log_as_html,
)


def add_routes(app: Flask) -> None:

    @app.route("/")
    def _root() -> str:
        return render_template(Paths().ui_root_file, debug=app.debug)

    @app.route("/home")
    def _show_homescreen() -> WerkzeugResponse:
        return redirect("/status")

    @app.route("/ccc")
    def _ccc() -> Response:
        return send_from_directory(Paths().ui_root, Paths().ui_ccc_file)

    @app.route("/maintain")
    def _maintain() -> Response:
        return send_from_directory(Paths().ui_root, Paths().ui_maintain_file)

    @app.route("/settings")
    def _settings() -> str:

        app_conf = Config()

        return render_template(
            Paths().ui_settings_template, **app_conf.model_copy(),
        )

    @app.route("/fixtures")
    def _fixtures() -> Response:
        return send_from_directory(Paths().ui_root, Paths().ui_fixture_file)

    @app.route("/status")
    def _status() -> Response:
        return send_from_directory(Paths().ui_root, Paths().ui_status_file)

    @app.route("/qc_norm")
    def _qc_norm() -> Response:
        return send_from_directory(Paths().ui_root, Paths().ui_qc_norm_file)

    @app.route("/help")
    def _help() -> Response:
        return send_from_directory(Paths().ui_root, Paths().ui_help_file)

    @app.route("/wiki")
    def _wiki() -> WerkzeugResponse:
        return redirect("https://github.com/local-minimum/scanomatic/wiki")

    @app.route("/feature_extract", methods=['get'])
    def _feature_extract() -> Response:
        return send_from_directory(
            Paths().ui_root, Paths().ui_feature_extract_file,
        )

    @app.route("/analysis", methods=['get'])
    def _analysis() -> Response:
        return send_from_directory(Paths().ui_root, Paths().ui_analysis_file)

    @app.route("/experiment", methods=['get'])
    def _experiment() -> Response:
        return send_from_directory(
            Paths().ui_root, Paths().ui_experiment_file,
        )

    @app.route("/compile", methods=['get'])
    def _compile() -> Response:
        return send_from_directory(Paths().ui_root, Paths().ui_compile_file)

    @app.route("/logs/system/<log>")
    def _logs(log: str) -> str:
        """
        Args:
            log: The log-type to be returned {'server' or 'ui_server'}.

        Returns: html-document (or json on invalid log-parameter).

        """
        if log == 'server':
            log_path = Paths().log_server
        elif log == "ui_server":
            log_path = Paths().log_ui_server
        else:
            abort(404)

        return serve_log_as_html(log_path, log.replace("_", " ").capitalize())

    @app.route("/logs/project/<path:project>")
    def _project_logs(project: str) -> str:

        path = convert_url_to_path(project)

        if not os.path.isfile(path):
            abort(404)

        is_project_analysis = path_has_saved_project_state(path)
        include_levels = 3 if is_project_analysis else 2

        return serve_log_as_html(
            path,
            os.sep.join(path.split(os.path.sep)[-include_levels:]),
        )
