# Flask routes and the backend boundary

`launch_server` builds the Flask app, installs its JSON encoder and scan store, attaches RPC-backed routes, and registers the status and calibration blueprints. HTML page routing lives in `ui_pages.py`. When a route changes, trace both its registration and the caller that consumes its response. [App wiring](ui_server.py) · [Page routes](ui_pages.py) · [Browser guide](../ui_server_data/AGENTS.md)

| Request | Where to follow it |
| --- | --- |
| `POST /api/scans` | `ScanCollection` checks the multipart TIFF, SHA-256 digest, index and elapsed seconds. It hands the upload to the configured `ScanStore`. [Resource](resources.py) · [Scan storage](../io/scanstore.py) |
| `POST /api/project/compile` | `experiment_api.py` selects scans, builds the job payload with `CompileProjectFactory`, then calls `create_compile_project_job` on the RPC client. The companion image-list and compile-instruction routes live in `compilation_api.py`. [Submission](experiment_api.py) · [Discovery](compilation_api.py) · [Backend guide](../server/AGENTS.md) |
| `GET /api/results/…` | `qc_api.py` serves saved project results, including the phenotype matrix, separate QC flags, and raw and smoothed curves. Keep their shapes and keys compatible with the browser and the system test. [Results API](qc_api.py) · [Scan-to-QC assertions](../../tests/system/test_project_workflow.py) |

A successful compile submission means the job was accepted. To verify the workflow, wait for the results to become readable. For a route-level change, use Flask's test client and substitute the RPC client to exercise acceptance and refusal. [Submission tests](../../tests/unit/ui_server/test_experiment_api.py) · [System-test wait helper](../../tests/system/http.py)

Preserve the project path convention of the route you are changing. For example, compile submission accepts `root/<project>`, while the results URLs take a project-relative path. Numerical responses use JSON `null` for non-finite values. Keep conversion at the HTTP boundary so stored numerical data retain their meaning. [Path and response helpers](general.py) · [JSON encoder](json_safety.py)
