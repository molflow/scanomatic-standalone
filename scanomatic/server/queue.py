from collections.abc import Iterable, Iterator
from typing import cast

import scanomatic.generics.decorators as decorators
import scanomatic.io.paths as paths
import scanomatic.models.rpc_job_models as rpc_job_models
from scanomatic.generics.singleton import SingeltonOneInit
from scanomatic.io.jsonizer import dump, load_models, purge
from scanomatic.io.logger import get_logger
from scanomatic.io.scanner_manager import ScannerPowerManager
from scanomatic.models.compile_project_model import CompileInstructionsModel
from scanomatic.models.factories.rpc_job_factory import RPC_Job_Model_Factory
from scanomatic.server.jobs import Jobs

#
# CLASSES
#


class Queue(SingeltonOneInit):

    def __one_init__(self, jobs: Jobs) -> None:
        self._paths = paths.Paths()
        self._logger = get_logger("Job Queue")
        self._next_priority = rpc_job_models.JOB_TYPE.Scan
        self._queue = load_models(self._paths.rpc_queue, rpc_job_models.RPCjobModel)
        self._scanner_manager = ScannerPowerManager()
        self._jobs = jobs
        decorators.register_type_lock(self)

    @decorators.type_lock
    def __len__(self) -> int:
        return len(self._queue)

    @decorators.type_lock
    def __nonzero__(self) -> bool:
        return len(self._queue) != 0

    @decorators.type_lock
    def __contains__(self, job_id: str | None) -> bool:
        return any(job.id == job_id for job in self._queue)

    @decorators.type_lock
    def __getitem__(self, job_id: str | None) -> rpc_job_models.RPCjobModel | None:
        if job_id in self:
            return [job for job in self._queue if job.id == job_id][0]
        return None

    @property
    @decorators.type_lock
    def status(self) -> list[dict[str, object]]:
        return [RPC_Job_Model_Factory.to_dict(m) for m in self._queue]

    @decorators.type_lock
    def set_priority(self, job_id: str | None, priority: int) -> bool:
        job = self[job_id]
        if job:
            job.priority = priority
            dump(
                self._queue,
                self._paths.rpc_queue,
            )
            return True
        return False

    @decorators.type_lock
    def remove(self, job: rpc_job_models.RPCjobModel) -> bool:
        if job.id in self:
            self._logger.info("Removing job {0} from queue".format(job.id))
            self._queue.remove(job)
            return purge(
                job,
                self._paths.rpc_queue,
                RPC_Job_Model_Factory.is_same_job,
            )

        self._logger.warning(f"No known job {job.id} in queue, can't remove")
        return False

    @decorators.type_lock
    def remove_and_free_potential_scanner_claim(
        self,
        job: rpc_job_models.RPCjobModel,
    ) -> bool:
        if self.remove(job):
            if job.type is rpc_job_models.JOB_TYPE.Scan:
                return self._scanner_manager.release_scanner(job.id)
            return True
        return False

    @decorators.type_lock
    def reinstate(self, job: rpc_job_models.RPCjobModel) -> bool:
        if self[job.id] is None:
            job.status = rpc_job_models.JOB_STATUS.Queued
            self._queue.append(job)
            dump(
                self._queue,
                self._paths.rpc_queue,
            )
            return True

        return False

    @decorators.type_lock
    def get_highest_priority(self) -> rpc_job_models.RPCjobModel | None:
        job_type = self.__next_priority_job_type
        if self._has_job_of_type(job_type):
            jobs = list(self._get_job_by_type(job_type))
            if job_type is rpc_job_models.JOB_TYPE.Compile:
                jobs = self._get_allowed_compile_project_jobs(jobs)

            ordered_jobs = sorted(jobs, key=lambda job: job.priority)
            self._logger.info(
                "The available jobs of type {0} are queued as {1}".format(
                    job_type,
                    [(job, job.id) for job in ordered_jobs],
                ),
            )
            if ordered_jobs:
                return ordered_jobs[0]
        else:
            self._logger.info("No {0} jobs".format(job_type))
        return None

    def _get_allowed_compile_project_jobs(
        self, queued_jobs: Iterable[rpc_job_models.RPCjobModel]
    ) -> list[rpc_job_models.RPCjobModel]:

        def _start_condition_met(this_job: rpc_job_models.RPCjobModel) -> bool:
            instructions = this_job.content_model
            if not isinstance(instructions, CompileInstructionsModel):
                return False
            if instructions.start_condition in self:
                return False

            for active_job in self._jobs.active_compile_project_jobs:

                if active_job.id == instructions.start_condition:

                    self._logger.info(
                        "Can't launch job {0} becase of job {1}".format(
                            (this_job, this_job.id),
                            (active_job, active_job.id),
                        )
                    )
                    return False

            return True

        return [job for job in queued_jobs if _start_condition_met(job)]

    @property
    def __next_priority_job_type(self) -> rpc_job_models.JOB_TYPE:

        attempts = 0
        while (
            not self._has_job_of_type(self._next_priority)
            and attempts < len(rpc_job_models.JOB_TYPE)
        ):
            self._next_priority = cast(
                rpc_job_models.JOB_TYPE,
                self._next_priority.cycle,
            )
            attempts += 1

        return self._next_priority

    def _has_job_of_type(self, job_type: rpc_job_models.JOB_TYPE) -> bool:
        return any(self._get_job_by_type(job_type))

    def _get_job_by_type(
        self, job_type: rpc_job_models.JOB_TYPE
    ) -> Iterator[rpc_job_models.RPCjobModel]:
        return (job for job in self._queue if job.type == job_type)

    def add(self, job: rpc_job_models.RPCjobModel) -> bool:

        if job.priority < 0:

            if self._has_job_of_type(job.type):
                job.priority = sorted(
                    self._get_job_by_type(job.type),
                    key=lambda job_in_queue: job_in_queue.priority,
                )[-1].priority + 1
            else:
                job.priority = 1

        return self.reinstate(job)
