import os
import time
from threading import Thread
from typing import Optional, cast

from scanomatic.io import paths, rpc_client, sane, scanner_manager
from scanomatic.io.app_config import Config as AppConfig
from scanomatic.io.jsonizer import dump, loads_model
from scanomatic.models.compile_project_model import COMPILE_ACTION, FIXTURE
from scanomatic.models.factories import compile_project_factory
from scanomatic.models.rpc_job_models import JOB_TYPE, RPCjobModel
from scanomatic.models.scanning_model import (
    COMPILE_STATE,
    SCAN_CYCLE,
    SCAN_STEP,
    ScanningModel,
    ScanningModelEffectorData,
)

from . import proc_effector

JOBS_CALL_SET_USB = "set_usb"
SECONDS_PER_MINUTE = 60.0
MINUTES_PER_HOUR = 60.0

FILE_SIZE_DEVIATION_ALLOWANCE = 0.2
TOO_SMALL_SIZE = 1024 * 1024
DISKSPACE_MARGIN_FACTOR = 5
SOM_MAIL_BODY_TERMINATE = (
    """This is an automated email, please don't reply!

The project '{project_name}' on scanner {scanner} on """
    + AppConfig().computer_human_name +
    """ has been requested to be terminated by user and is therefore
shutting down.

All the best,

Scan-o-Matic"""
)
SOM_MAIL_BODY_POWER_CTRL = (
    """This is an automated email, please don't reply!

The project '{project_name}' on scanner {scanner} on """
    + AppConfig().computer_human_name +
    """ now manages to power up the scanner again.

All the best,

Scan-o-Matic"""

)
SOM_MAIL_BODY_SCAN_AGAIN = (
    """This is an automated email, please don't reply!

The project '{project_name}' on scanner {scanner} on """
    + AppConfig().computer_human_name +
    """ now managed to successfully scan an image again.

All the best,

Scan-o-Matic"""
)
SOM_MAIL_BODY_SCAN_ERROR = (
    """This is an automated email, please don't reply!

The project '{project_name}' on '"""
    + AppConfig().computer_human_name +
    """' reports an error while scanning.
Please hurry to correct this so that the project won't be spoiled.

The scanning project will attempt a new scan in {time_between_scans} minutes,
but note that you won't be warned again if the error persists.

Instead you will be notified when/if error is resolved.

All the best,

Scan-o-Matic"""
)
SOM_MAIL_BODY_POWER_UP_FAIL = (
    """This is an automated email, please don't reply!

The project '{project_name}' on ''"""
    + AppConfig().computer_human_name +
    """' could not get scanner {scanner} powered up.
Please hurry to correct this so that the project won't be spoiled.

The scanning project will attempt a new scan in {time_between_scans} minutes,
but note that you won't be warned again if the error persists.

Instead you will be notified when/if error is resolved.

All the best,

Scan-o-Matic"""
)
SOM_MAIL_BODY_IMAGE_SIZE_RESTORED = (
    """This is an automated email, please don't reply!

The project '{project_name}' on ''"""
    + AppConfig().computer_human_name +
    """' got an image of expected size again! Yay.

All the best,

Scan-o-Matic"""
)


def som_mail_body_scan_fail(current_image: int) -> str:
    return (
        """This is an automated email, please don't reply!

The project '{project_name}' on scanner {scanner} on """
        + AppConfig().computer_human_name
        + f" failed to scan image {current_image} "
        """ for '{project_name}'.

All the best,

Scan-o-Matic"""
    )


def som_mail_body_scan_image_small(path: str, size: int) -> str:
    return (
        """This is an automated email, please don't reply!

The project '{project_name}' on ''"""
        + AppConfig().computer_human_name +
        """' got an image of very small size.

"""
        f"{path}:\t{size} bytes\n"
        """

Several reasons are probable:

   1) The hard drive is full
   2) The scanner lost power or crashed while acquiring the image

All the best,

Scan-o-Matic"""
    )


def som_mail_body_image_suspicious(
    path: str,
    size: int,
    previous_size: int,
) -> str:
    return (
        """This is an automated email, please don't reply!

The project '{project_name}' on ''"""
        + AppConfig().computer_human_name +
        """' got an image of unexpected size.

"""
        f"{path}:\t{size} bytes\n\n"
        f"Previously, the largest size was {previous_size}, such deviations aren't expected."  # noqa: E501
        """
Several reasons are probable:

   1) The hard drive is full
   2) The scanner lost power or crashed while acquiring the image

All the best,

Scan-o-Matic"""
    )


def som_mail_body_disk_space(current_image: int) -> str:
    return (
        """This is an automated email, please don't reply!

The project '{project_name}' on ''"""
        + AppConfig().computer_human_name +
        """' is reporting that the remaining space the
drive it is saving its data to may not be enough for the remainder of the
project to complete.

Note that this is an estimate, as the project is unaware of other projects
running at the same time, but please verify remaining space.

"""
        f"Report triggered after acquiring image index {current_image}"
        """ of {number_of_scans}.

No further warnings about disc space will be sent for this project.

All the best,

Scan-o-Matic"""
    )


def som_mail_body_scanning_soon_done(seconds_left: float) -> str:
    return (
        """This is an automated email, please don't reply!

The project '{project_name} on ''"""
        + AppConfig().computer_human_name +
        """' is reporting that it will soon stop using scanner {scanner} and
launch the automatic analysis.

"""
        + f"Scanning estimated to end in {0:0.0f} minutes".format(
            seconds_left / 60.,
        )
        + """

It's a great time to start preparing the next experiment.

All the best,

Scan-o-Matic"""
    )


class ScannerEffector(proc_effector.ProcessEffector):

    TYPE = JOB_TYPE.Scan
    WAIT_FOR_USB_TOLERANCE_FACTOR = 0.33
    WAIT_FOR_SCAN_TOLERANCE_FACTOR = 0.5
    WAIT_FOR_NEXT_SCAN = 1.0

    def __init__(self, job: RPCjobModel) -> None:
        if not isinstance(job.content_model, ScanningModel):
            raise TypeError("Scanner jobs require a scanning model")
        self._scanning_job = job.content_model
        logging_target = os.path.join(
            self._project_directory,
            paths.Paths().scan_log_file_pattern.format(
                self._scanning_job.project_name,
            ),
        )
        super(ScannerEffector, self).__init__(
            job,
            logger_name="Scanner Effector",
            logging_target=logging_target,
        )

        self._specific_statuses['total'] = 'total_images'
        self._specific_statuses['currentImage'] = 'current_image'
        self._allowed_calls[JOBS_CALL_SET_USB] = self._set_usb_port

        self._scanning_effector_data = ScanningModelEffectorData(
            compile_project_model=None
        )
        self._rpc_client = rpc_client.get_client()
        self._scanner = None

        self._scan_cycle = {
            SCAN_CYCLE.Wait: self._do_wait,
            SCAN_CYCLE.RequestScanner: self._do_request_scanner_on,
            SCAN_CYCLE.RequestScannerOff: self._do_request_scanner_off,
            SCAN_CYCLE.RequestProjectCompilation:
                self._do_request_project_compilation,
            SCAN_CYCLE.Scan: self._do_scan,
            SCAN_CYCLE.ReportNotObtainedUSB:
                self._do_report_error_obtaining_scanner,
            SCAN_CYCLE.ReportScanError: self._do_report_error_scanning,
            SCAN_CYCLE.WaitForScanComplete: self._do_wait_for_scan,
            SCAN_CYCLE.WaitForUSB: self._do_wait_for_usb,
            SCAN_CYCLE.VerifyImageSize: self._do_verify_image_size,
            SCAN_CYCLE.VerifyDiskspace: self._do_verify_discspace,
        }

    @property
    def label(self) -> str:
        time_left = self.seconds_left / SECONDS_PER_MINUTE
        if time_left > 90:
            time_left = "{0:0.1f} h".format((time_left / MINUTES_PER_HOUR))
        else:
            time_left = "{0:0.0f} min".format(time_left)

        return "'{0}' on scanner {1} (ETA: {2})".format(
            self._scanning_job.project_name,
            self._scanning_job.scanner,
            time_left)

    def setup(self, job: str) -> None:
        job_model = loads_model(job, RPCjobModel)
        paths_object = paths.Paths()
        self._scanning_job.id = job_model.id or ""
        self._scanning_job.computer = AppConfig().computer_human_name
        self._setup_directory()

        self._logger.info("Doing setup")

        self._scanning_effector_data.current_image_path_pattern = os.path.join(
            self._project_directory,
            paths_object.experiment_scan_image_pattern,
        )

        self._scanner = sane.SaneBase(
            scan_mode=self._scanning_job.mode,
            model=self._scanning_job.scanner_hardware,
        )

        self._scanning_effector_data.compile_project_model = (
            compile_project_factory.CompileProjectFactory.create(
                compile_action=(
                    COMPILE_ACTION.Initiate
                    if self._scanning_job.number_of_scans > 1
                    else COMPILE_ACTION.InitiateAndSpawnAnalysis
                ),
                path=paths_object.get_original_compilation_path_from_scan_model(  # noqa: E501
                    self._scanning_job,
                ),
                fixture_type=FIXTURE.Global,
                fixture_name=self._scanning_job.fixture,
                overwrite_pinning_matrices=self._scanning_job.pinning_formats,
                cell_count_calibration_id=(
                    self._scanning_job.cell_count_calibration_id
                ),
            )
        )

        self._scanning_effector_data.compile_project_model.images = []

        scan_project_file_path = os.path.join(
            self._project_directory,
            paths_object.scan_project_file_pattern.format(
                self._scanning_job.project_name,
            ),
        )

        self._scanning_job.scanning_program = sane.SaneBase.get_scan_program()
        scan_program_version = sane.SaneBase.get_program_version()
        if isinstance(scan_program_version, bytes):
            scan_program_version = scan_program_version.decode("utf-8")
        self._scanning_job.scanning_program_version = scan_program_version

        # NOTE: In actual scanning the scanner USB setting is prepended to the
        # settings
        self._scanning_job.scanning_program_params = (
            self._scanner.get_scan_instructions_as_tuple()
        )

        if dump(
            self._scanning_job,
            scan_project_file_path,
        ):
            self._logger.info(
                f"Saved project settings to '{scan_project_file_path}'",
            )
        else:
            self._logger.error(
                f"Could not save project settings to '{scan_project_file_path}'",  # noqa: E501
            )
        self._allow_start = True

    @property
    def progress(self) -> float:
        global SECONDS_PER_MINUTE
        run_time = self.run_time
        if run_time <= 0 or not self._allow_start:
            return 0.
        else:
            # Actual duration is expected to be one less than the number of
            # scans plus duration of first and last scan so adding 30
            # seconds to expected runtime

            return run_time / (
                (self._scanning_job.number_of_scans - 1)
                * self._scanning_job.time_between_scans
                * SECONDS_PER_MINUTE - 30
            )

    @property
    def seconds_left(self) -> float:
        """Calculates the remaining time

        Note that the -1 is because it is the interval that should be
        calculated rather than the actual time. Max is used to guarantee
        not running into negative times on the last image

        :return: time left
        """
        global SECONDS_PER_MINUTE

        if self._scanning_effector_data.current_image is None:
            return 0

        progress = self.progress
        if not progress:
            return 0

        run_time = self.run_time

        return max(
            run_time / progress - progress - self.time_since_last_scan,
            0,
        )

    @property
    def total_images(self) -> int:

        return self._scanning_job.number_of_scans

    @property
    def current_image(self) -> Optional[int]:

        return self._scanning_effector_data.current_image

    def __next__(self) -> bool:
        if self.waiting:
            return super().__next__()
        elif not self._stopping:
            try:
                step_action = self._scan_cycle[
                    self._scanning_effector_data.current_cycle_step
                ]()
            except KeyError:
                self._logger.warning(
                    "Error performing step {0}, no known method for that step".format(  # noqa: E501
                        self._scanning_effector_data.current_cycle_step,
                    ),
                )
                step_action = self._get_step_to_next_scan_cycle_step()

            self._update_scan_cycle_step(step_action)
        else:
            self._logger.info("Interrupted progress {0} at {1} ({2})".format(
                self._scanning_job,
                self._scanning_effector_data.current_cycle_step,
                self._scanning_effector_data.previous_scan_cycle_start,
            ))
            if not self._scanning_effector_data.warned_terminated:
                self._mail(
                    "Scan-o-Matic: Terminated project '{project_name}' by user",  # noqa: E501
                    SOM_MAIL_BODY_TERMINATE,
                    self._scanning_job,
                )
                self._scanning_effector_data.warned_terminated = True

            if (
                self._scanning_effector_data.current_cycle_step in (
                    SCAN_CYCLE.RequestScanner,
                    SCAN_CYCLE.RequestScannerOff,
                    SCAN_CYCLE.ReportNotObtainedUSB,
                    SCAN_CYCLE.ReportScanError,
                    SCAN_CYCLE.Scan,
                    SCAN_CYCLE.WaitForUSB
                )
            ):
                self._do_request_scanner_off()
                self._scanning_effector_data.current_cycle_step = (
                    SCAN_CYCLE.Wait
                )
            elif (
                self._scanning_effector_data.current_cycle_step
                == SCAN_CYCLE.WaitForScanComplete
            ):
                if self._do_wait_for_scan() == SCAN_STEP.NextMajor:
                    self._do_request_scanner_off()
                    self._scanning_effector_data.current_cycle_step = (
                        SCAN_CYCLE.Wait
                    )

            if self.current_image == 0:
                self._scanning_effector_data.current_image = None
            else:
                self._scanning_effector_data.current_image = (
                    self._scanning_job.number_of_scans
                )

            self._scanning_effector_data.current_cycle_step == SCAN_CYCLE.Wait

        if (
            not self._scanning_effector_data.informed_close_to_end
            and self.seconds_left
            / 60.0 < AppConfig().mail.warn_scanning_done_minutes_before
        ):
            self._do_report_scanning_soon_done()

        if (
            self._job_completed
            and self._scanning_effector_data.current_cycle_step
            == SCAN_CYCLE.Wait
        ):
            self._stopping = True
            compile_model = self._scanning_effector_data.compile_project_model
            if (
                self._scanning_effector_data.compilation_state
                is not COMPILE_STATE.Finalized
                and compile_model is not None
            ):
                compile_model.compile_action = (
                    COMPILE_ACTION.AppendAndSpawnAnalysis
                    if self._scanning_effector_data.compilation_state is
                    COMPILE_STATE.Initialized
                    else COMPILE_ACTION.InitiateAndSpawnAnalysis
                )

                self._do_request_project_compilation()

            raise StopIteration
        else:
            return True

    @property
    def _job_completed(self) -> bool:
        return (
            self.current_image is None
            or self.current_image >= self._scanning_job.number_of_scans
        )

    def _get_step_to_next_scan_cycle_step(self) -> SCAN_STEP:
        if (
            self._scanning_effector_data.current_cycle_step.next_minor
            is self._scanning_effector_data.current_cycle_step
        ):
            return SCAN_STEP.NextMajor
        else:
            return SCAN_STEP.NextMinor

    def _update_scan_cycle_step(self, step_action: SCAN_STEP) -> None:
        if step_action is SCAN_STEP.NextMajor:
            self._scanning_effector_data.current_cycle_step = (
                cast(
                    SCAN_CYCLE,
                    self._scanning_effector_data.current_cycle_step.next_major,
                )
            )
            self._logger.info(
                "Entering step {0}".format(
                    self._scanning_effector_data.current_cycle_step,
                )
            )

        elif step_action is SCAN_STEP.NextMinor:
            self._scanning_effector_data.current_cycle_step = (
                cast(
                    SCAN_CYCLE,
                    self._scanning_effector_data.current_cycle_step.next_minor,
                )
            )

        elif step_action is SCAN_STEP.TruncateIteration:
            self._logger.warning(
                "Entering wait mode due to scan cycle truncation. This is a bad sign",  # noqa: E501
            )
            self._scanning_effector_data.current_cycle_step = SCAN_CYCLE.Wait

        if step_action is None:
            self._logger.error(
                "Scan step {0} failed to return a valid step action".format(
                    self._scanning_effector_data.current_cycle_step,
                ),
            )

        elif step_action is not SCAN_STEP.Wait:
            self._scanning_effector_data.current_step_start_time = time.time()

    def _do_wait(self) -> SCAN_STEP:
        if self.current_image is None or self.current_image < 0:
            self._start_time = time.time()
            self._scanning_effector_data.previous_scan_cycle_start = (
                self.run_time
            )
            self._scanning_effector_data.current_image = 0
            self._logger.info("Making initial scan")
            return SCAN_STEP.NextMajor

        elif not self._should_continue_waiting(
            self.WAIT_FOR_NEXT_SCAN,
            delta_time=self.time_since_last_scan,
        ):
            self._logger.info(
                "Scan cycle {0} initiated {1}s after previous scan (sought interval {2} min)".format(  # noqa: E501
                    self.current_image,
                    self.time_since_last_scan,
                    self._scanning_job.time_between_scans
                ),
            )
            self._scanning_effector_data.previous_scan_cycle_start = (
                self.run_time
            )
            return SCAN_STEP.NextMajor
        else:
            return SCAN_STEP.Wait

    def _do_wait_for_usb(self) -> SCAN_STEP:
        if self._scanning_effector_data.usb_port:
            self._logger.info(f"Job {self._scanning_job.id} knows its USB")
            if self._scanning_effector_data.warned_scanner_usb:
                self._scanning_effector_data.warned_scanner_usb = False
                self._mail(
                    "Scan-o-Matic: Resolved project '{project_name}' could not acquire its Scanner",  # noqa: E501
                    SOM_MAIL_BODY_POWER_CTRL,
                    self._scanning_job,
                )
            return SCAN_STEP.NextMajor
        elif self._should_continue_waiting(
            self.WAIT_FOR_USB_TOLERANCE_FACTOR,
        ):
            return SCAN_STEP.Wait
        else:
            self._logger.info(
                "Job {0} gave up waiting usb after {1:.2f} min".format(
                    self._scanning_job.id,
                    self.scan_cycle_step_duration / 60.0,
                ),
            )
            return SCAN_STEP.NextMinor

    def _do_wait_for_scan(self) -> SCAN_STEP:

        if self._scan_completed:
            if self._scanning_effector_data.scan_success and self.current_image is not None:
                self._logger.info(
                    "Completed scanning image {0} located {1}".format(
                        self.current_image,
                        self._scanning_effector_data.current_image_path
                    ),
                )
                self._add_scanned_image(
                    self.current_image,
                    self._scanning_effector_data.current_scan_time,
                    self._scanning_effector_data.current_image_path,
                )

                if self._scanning_effector_data.warned_scanner_error:
                    self._scanning_effector_data.warned_scanner_error = False
                    self._mail(
                        "Scan-o-Matic: Resolved project '{project_name}' error while scanning",  # noqa: E501
                        SOM_MAIL_BODY_SCAN_AGAIN,
                        self._scanning_job,
                    )
                return SCAN_STEP.NextMajor
            else:
                self._logger.warning("Scan completed, but not successfully.")
                self._mail(
                    "Scan-o-Matic: '{project_name}' error while scanning",
                    som_mail_body_scan_fail(self.current_image or 0),
                    self._scanning_job,
                )

                self._scanning_effector_data.warned_scanner_error = True

                return SCAN_STEP.NextMinor

        elif self._should_continue_waiting(
            self.WAIT_FOR_SCAN_TOLERANCE_FACTOR,
        ):
            return SCAN_STEP.Wait
        else:
            self._logger.warning(
                "Giving up waiting for scan (taking too long, {0} min)".format(  # noqa: E501
                    self.scan_cycle_step_duration / 60.0,
                ),
            )
            return SCAN_STEP.NextMinor

    @property
    def _scan_completed(self) -> bool:
        scanning_thread = self._scanning_effector_data.scanning_thread
        return bool(scanning_thread and not scanning_thread.is_alive())

    def _do_report_error_scanning(self) -> SCAN_STEP:

        self._logger.info(
            "Job {0} reports scanning error".format(self._scanning_job.id),
        )
        self._logger.error(
            "Could not scan file {0}".format(
                self._scanning_effector_data.current_image_path,
            ),
        )

        if not self._scanning_effector_data.warned_scanner_error:
            self._scanning_effector_data.warned_scanner_error = True
            self._mail(
                "Scan-o-Matic: Project '{project_name}' error while scanning",
                SOM_MAIL_BODY_SCAN_ERROR,
                self._scanning_job,
            )
        return SCAN_STEP.NextMajor

    def _do_report_error_obtaining_scanner(self) -> SCAN_STEP:

        self._logger.error("Server never gave me my scanner.")
        self._do_request_scanner_off()

        if not self._scanning_effector_data.warned_scanner_usb:
            self._scanning_effector_data.warned_scanner_usb = True
            self._mail(
                "Scan-o-Matic: Project '{project_name}' could not acquire its Scanner",  # noqa: E501
                SOM_MAIL_BODY_POWER_UP_FAIL,
                self._scanning_job,
            )
        return SCAN_STEP.TruncateIteration

    def _should_continue_waiting(
        self,
        max_between_scan_fraction: float,
        delta_time: float | None = None,
    ) -> bool:
        global SECONDS_PER_MINUTE

        if delta_time is None:
            delta_time = self.scan_cycle_step_duration

        return (
            delta_time <
            self._scanning_job.time_between_scans
            * SECONDS_PER_MINUTE
            * max_between_scan_fraction
        )

    @property
    def time_since_last_scan(self) -> float:

        if not self._scanning_effector_data.previous_scan_cycle_start:
            return 0

        return (
            self.run_time
            - self._scanning_effector_data.previous_scan_cycle_start
        )

    @property
    def scan_cycle_step_duration(self) -> float:

        return (
            time.time()
            - self._scanning_effector_data.current_step_start_time
        )

    def _do_verify_image_size(self) -> SCAN_STEP:

        def get_size_of_last_image() -> int:
            try:
                return os.stat(
                    self._scanning_effector_data.current_image_path,
                ).st_size
            except OSError:
                return 0

        current_size = get_size_of_last_image()
        largest_known_size = max(
            current_size,
            self._scanning_effector_data.known_file_size,
        )

        if current_size < TOO_SMALL_SIZE:

            self._removed_current_image()

            if self._scanning_effector_data.warned_file_size is False:
                self._scanning_effector_data.warned_file_size = True
                self._mail(
                    "Scan-o-Matic: Project '{project_name}' got suspicious image",  # noqa: E501
                    som_mail_body_scan_image_small(
                        self._scanning_effector_data.current_image_path,
                        current_size,
                    ),
                    self._scanning_job,
                )

            return SCAN_STEP.TruncateIteration

        elif (
            self._scanning_effector_data.known_file_size
            and abs(
                self._scanning_effector_data.known_file_size - current_size,
            ) / largest_known_size > FILE_SIZE_DEVIATION_ALLOWANCE
        ):

            if current_size < self._scanning_effector_data.known_file_size:
                self._removed_current_image()

            if self._scanning_effector_data.warned_file_size is False:
                self._scanning_effector_data.warned_file_size = True
                self._mail(
                    "Scan-o-Matic: Project '{project_name}' got suspicious image",  # noqa: E501
                    som_mail_body_image_suspicious(
                        self._scanning_effector_data.current_image_path,
                        current_size,
                        self._scanning_effector_data.known_file_size,
                    ),
                    self._scanning_job,
                )

            return SCAN_STEP.TruncateIteration

        elif self._scanning_effector_data.warned_file_size is True:
            self._scanning_effector_data.warned_file_size = False
            self._mail(
                "Scan-o-Matic: Resolved, project '{project_name}' now got normal image",  # noqa: E501
                SOM_MAIL_BODY_IMAGE_SIZE_RESTORED,
                self._scanning_job,
            )

        self._scanning_effector_data.known_file_size = largest_known_size
        return SCAN_STEP.NextMinor

    def _removed_current_image(self) -> None:
        compile_model = self._scanning_effector_data.compile_project_model
        if compile_model is not None and compile_model.images:
            compile_model.images.pop()
        try:
            os.remove(self._scanning_effector_data.current_image_path)
        except OSError:
            pass

    def _do_verify_discspace(self) -> SCAN_STEP:

        def get_free_space() -> int:

            try:
                vfs = os.statvfs(
                    self._scanning_job.directory_containing_project,
                )
                return vfs.f_frsize * vfs.f_bavail
            except OSError:
                return 0

        if (
            self._scanning_effector_data.known_file_size
            and not self._scanning_effector_data.warned_discspace
            and self._scanning_effector_data.current_image is not None
        ):

            bytes_needed = (
                self._scanning_job.number_of_scans
                - self._scanning_effector_data.current_image
            ) * self._scanning_effector_data.known_file_size

            if bytes_needed * DISKSPACE_MARGIN_FACTOR > get_free_space():
                self._scanning_effector_data.warned_discspace = True
                self._mail(
                    "Scan-o-Matic: Project '{project_name}' may not have enough disc space",  # noqa: E501
                    som_mail_body_disk_space(
                        self._scanning_effector_data.current_image
                    ),
                    self._scanning_job,
                )

        return SCAN_STEP.NextMajor

    def _do_report_scanning_soon_done(self) -> None:

        self._scanning_effector_data.informed_close_to_end = True
        self._mail(
            "Scan-o-Matic: Project '{project_name}' on scanning is soon done.",  # noqa: E501
            som_mail_body_scanning_soon_done(self.seconds_left),
            self._scanning_job,
        )

    def _do_request_scanner_on(self) -> SCAN_STEP:
        self._logger.info("Job {0} requested scanner on".format(
            self._scanning_job.id,
        ))
        if self.pipe_effector is None:
            self._logger.error("No pipe effector available to request scanner")
            return SCAN_STEP.TruncateIteration
        self.pipe_effector.send(
            scanner_manager.JOB_CALL_SCANNER_REQUEST_ON,
            self._scanning_job.id,
        )
        return SCAN_STEP.NextMinor

    def _do_request_scanner_off(self) -> SCAN_STEP:
        time.sleep(5)
        self._logger.info("Job {0} requested scanner off".format(
            self._scanning_job.id,
        ))
        if self.pipe_effector is None:
            self._logger.error("No pipe effector available to release scanner")
            return SCAN_STEP.TruncateIteration
        self.pipe_effector.send(
            scanner_manager.JOB_CALL_SCANNER_REQUEST_OFF,
            self._scanning_job.id,
        )
        self._scanning_effector_data.usb_port = ""
        if self._scanning_effector_data.current_image is None:
            self._scanning_effector_data.current_image = 0
        self._scanning_effector_data.current_image += 1
        return SCAN_STEP.NextMajor

    def _do_request_project_compilation(self) -> SCAN_STEP:
        """Requests compile project if there was a fixture given.

        If it is the first request of compilation, the COMPILE_ACTION
        is set to initiate from the setup-method.
        """
        compile_model = self._scanning_effector_data.compile_project_model

        if (
            self._scanning_job.fixture
            and self._scanning_effector_data.compilation_state
            is not COMPILE_STATE.Finalized
            and compile_model is not None
        ):

            compile_model.email = (
                self._scanning_job.email
                if compile_model.compile_action
                in (
                    COMPILE_ACTION.AppendAndSpawnAnalysis,
                    COMPILE_ACTION.InitiateAndSpawnAnalysis
                )
                else ""
            )

            compile_job_id = self._rpc_client.create_compile_project_job(
                compile_project_factory.CompileProjectFactory.to_dict(
                    compile_model,
                ),
            )

            if compile_job_id:

                if (
                    compile_model.compile_action
                    in (
                        COMPILE_ACTION.AppendAndSpawnAnalysis,
                        COMPILE_ACTION.InitiateAndSpawnAnalysis
                    )
                ):
                    self._scanning_effector_data.compilation_state = (
                        COMPILE_STATE.Finalized
                    )
                else:
                    self._scanning_effector_data.compilation_state = (
                        COMPILE_STATE.Initialized
                    )

                # Images start at 0, next to last has index total - 2
                next_image_is_last = (
                    self._scanning_job.number_of_scans - 2
                    == self._scanning_effector_data.current_image
                )

                if next_image_is_last:
                    compile_model.compile_action = (
                        COMPILE_ACTION.AppendAndSpawnAnalysis
                    )
                else:
                    compile_model.compile_action = (
                        COMPILE_ACTION.Append
                    )
                compile_model.start_condition = (
                    compile_job_id
                )
                while compile_model.images:
                    compile_model.images.pop()
                self._logger.info(
                    f"Job {self._scanning_job.id} created compile project job",
                )
            else:
                self._logger.warning(
                    "Failed to create a compile project job, refused by server",  # noqa: E501
                )
        else:
            self._logger.info(
                "Not enqueing any project compilation since no fixture used",
            )
        return SCAN_STEP.NextMajor

    def _do_scan(self) -> SCAN_STEP:

        if self._scanning_effector_data.usb_port:

            self._scanning_effector_data.current_scan_time = self.run_time
            self._scanning_effector_data.current_image_path = (
                self._scanning_effector_data.current_image_path_pattern.format(
                    self._scanning_job.project_name,
                    str(self._scanning_effector_data.current_image).zfill(4),
                    self._scanning_effector_data.current_scan_time,
                )
            )

            self._scanning_effector_data.scanning_thread = Thread(
                target=self._scan_thread,
            )
            self._scanning_effector_data.scanning_thread.start()
            self._logger.info(f"Job {self._scanning_job.id} started scan")
            return SCAN_STEP.NextMinor
        else:
            self._logger.error(
                "No registered USB port when attempting to scan",
            )
            return SCAN_STEP.NextMajor

    def _scan_thread(self) -> None:
        if self._scanner is None:
            self._scanning_effector_data.scan_success = False
            return

        self._scanning_effector_data.scan_success = (
            self._scanner.AcquireByFile(
                scanner=self._scanning_effector_data.usb_port,
                filename=self._scanning_effector_data.current_image_path,
            )
        )

    def _setup_directory(self) -> None:
        os.makedirs(self._project_directory, exist_ok=True)

    @property
    def _project_directory(self) -> str:
        return os.path.join(
            self._scanning_job.directory_containing_project.rstrip(os.sep),
            self._scanning_job.project_name,
        )

    def _set_usb_port(self, port: str, scanner_model: str) -> None:
        self._logger.info("Got an usb port '{0}'".format(port))
        self._scanning_effector_data.scanner_model = scanner_model
        if scanner_model and self._scanner is not None:
            self._scanner.model = scanner_model
        self._scanning_effector_data.usb_port = port

    def _add_scanned_image(self, index: int, time_stamp: float, path: str) -> None:
        image_model = compile_project_factory.CompileImageFactory.create(
            index=index,
            time_stamp=time_stamp,
            path=path,
        )

        compile_model = self._scanning_effector_data.compile_project_model
        if compile_model is not None:
            compile_model.images.append(
                image_model,
            )
