# Backend jobs

## Follow a job

1. Flask obtains an XML-RPC client at startup. If the configured backend is local and offline, the client launches `scan-o-matic_server`. That CLI starts `InterfaceBuilder`, which exposes its `_server_*` methods under names with the prefix removed. Trace a submission from the Flask caller through the matching client method and RPC handler. [UI startup](../ui_server/ui_server.py) · [RPC client](../io/rpc_client.py) · [CLI](../cli.py) · [RPC handlers](interface_builder.py)
2. The create-job handler builds and validates the instruction model. `Server.enqueue` wraps it in an `RPCjobModel` and returns the job ID on acceptance. Scan jobs also require a scanner claim. When changing submission or cancellation, check the refusal result and scanner ownership as well as successful enqueueing. [Server](server.py) · [Scanner claims](../../tests/unit/server/test_scanner_claims.py)
3. `Queue.get_highest_priority` selects a job type, then the lowest numerical priority within that type. A compile job can wait for its `start_condition` job ID to clear. The server loop checks resources and hands an eligible job to `Jobs.add`. [Queue](queue.py) · [Server loop](server.py)
4. `Jobs._get_job_effector` maps each job type to its worker. `RpcJob` runs the worker in a child process and uses a pipe for commands and status. For a stalled chained project, trace the compile worker's analysis submission and then the analysis worker's feature-extraction submission. [Dispatch](jobs.py) · [Child process](rpcjob.py) · [Compile worker](compile_effector.py) · [Analysis worker](analysis_effector.py)

## State and checks

Pending jobs and their priorities live in `job_queue.cfg` under the settings root. Running-job records live separately in `jobs.cfg`. The queue integration test constructs a fresh queue from disk and checks priority and removal. For changes to the handoff between workers, the Compose test submits a project and verifies its QC results through HTTP. [Queue recovery test](../../tests/integration/test_job_queue.py) · [Project workflow test](../../tests/system/test_project_workflow.py)
