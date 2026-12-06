from xmlrpc.client import Fault

from flask import Flask, Response, jsonify, redirect
from werkzeug.wrappers import Response as WerkzeugResponse

from scanomatic import get_version
from scanomatic.io.mail import can_get_server_with_current_settings
from scanomatic.io.rpc_client import _ClientProxy
from scanomatic.io.source import get_source_information, parse_version

from .general import json_abort


def add_routes(app: Flask, rpc_client: _ClientProxy) -> None:

    @app.route("/api/app/version", methods=['get'])
    def _app_version() -> Response:
        return jsonify(
            version=get_version(),
            version_ints=parse_version(get_version()),
            source_information=get_source_information(test_info=True),
        )

    @app.route("/api/job/<job_id>/<job_command>")
    def _communicate_with_job(job_id: str = "", job_command: str = "") -> Response:
        if rpc_client.online:
            val = rpc_client.communicate(job_id, job_command)
            if val:
                return jsonify()
            else:
                return json_abort(
                    400,
                    reason=None if val else "Refused by server",
                )

        return json_abort(400, reason="Server offline")

    @app.route("/api/settings/mail/possible")
    def can_possibly_mail() -> Response:
        return jsonify(
            can_possibly_mail=can_get_server_with_current_settings(),
        )

    @app.route("/api/power_manager/status")
    def get_pm_status() -> Response:
        if rpc_client.online:
            try:
                val = rpc_client.get_power_manager_info()
            except Fault:
                return json_abort(
                    400,
                    reason="Unexpected error, try again in a bit.",
                )

            return jsonify(**val)

        else:
            return json_abort(400, reason="Server offline")

    @app.route("/api/power_manager/test")
    def redirect_to_pm() -> WerkzeugResponse:
        if rpc_client.online:
            val = rpc_client.get_power_manager_info()
            if 'host' in val and val['host']:
                uri = val['host']
                if not uri.startswith("http"):
                    uri = "http://" + uri
                return redirect(uri)
            else:
                return json_abort(
                    400,
                    reason="Power Manager not know/found by Scan-o-Matic. Check your settings.",  # noqa: E501
                )
        else:
            return json_abort(400, reason="Server offline")

            # END OF ADDING ROUTES
