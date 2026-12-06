import errno
import os
import time
from typing import Optional

import scanomatic.image_analysis.analysis_image as analysis_image
import scanomatic.io.first_pass_results as first_pass_results
import scanomatic.io.image_data as image_data
import scanomatic.io.rpc_client as rpc_client
from scanomatic.data_processing.project import remove_state_from_path
from scanomatic.io.app_config import Config as AppConfig
from scanomatic.io.jsonizer import copy, dump, load_first_model
from scanomatic.io.logger import get_logger
from scanomatic.io.paths import Paths
from scanomatic.models.analysis_model import AnalysisModel, AnalysisModelFields
from scanomatic.models.compile_project_model import CompileImageAnalysisModel
from scanomatic.models.factories.analysis_factories import AnalysisModelFactory
from scanomatic.models.factories.features_factory import FeaturesFactory
from scanomatic.models.factories.scanning_factory import ScanningModelFactory
from scanomatic.models.rpc_job_models import JOB_TYPE, RPCjobModel
from scanomatic.models.scanning_model import ScanningModel
from scanomatic.models.validators.validate import get_invalid, validate

from . import proc_effector

SOM_MAIL_BODY = (
    """This is an automated email, please don't reply!

The project '{compile_instructions}' on """
    + AppConfig().computer_human_name +
    """ is done and no further action requested.

All the best,

Scan-o-Matic"""
)


def get_label_from_analysis_model(
    analysis_model: AnalysisModel,
    id_hash: str,
) -> str:
    """Make a suitable label to show in status view

    :param analysis_model: The model
    :param id_hash : The identifier of the project
    :return: label
    """
    root = os.path.basename(
        os.path.dirname(analysis_model.compilation),
    ).replace("_", " ")
    output = (
        analysis_model.output_directory.replace("_", " ")
        if analysis_model.output_directory
        else "analysis"
    )
    return f"{root} -> {output}, ({id_hash[-6:]})"


class AnalysisEffector(proc_effector.ProcessEffector):

    TYPE = JOB_TYPE.Analysis

    def __init__(self, job: RPCjobModel) -> None:
        super(AnalysisEffector, self).__init__(
            job,
            logger_name="Analysis Effector",
        )

        if job.content_model:
            self._analysis_job = AnalysisModelFactory.create(
                **job.content_model,
            )
        else:
            self._analysis_job = AnalysisModelFactory.create()
            self._logger.warning("No job instructions")
        self._config = None
        if job.id is None:
            raise ValueError("Attempted to start job without id")
        self._job_label = get_label_from_analysis_model(
            self._analysis_job,
            job.id,
        )

        self._specific_statuses['total'] = 'total'
        self._specific_statuses['current_image_index'] = 'current_image_index'
        self._allowed_calls['setup'] = self.setup

        self._reference_compilation_image_model: Optional[CompileImageAnalysisModel] = None  # noqa: E501

        self._original_model: Optional[AnalysisModel] = None
        self._job.content_model = self._analysis_job
        self._scanning_instructions: Optional[ScanningModel] = None
        self._current_image_model: Optional[CompileImageAnalysisModel] = None
        self._analysis_needs_init = True

    @property
    def current_image_index(self) -> int:
        if self._current_image_model:
            return self._current_image_model.image.index
        return -1

    @property
    def total(self) -> int:
        if self._get_is_analysing_images():
            return self._first_pass_results.total_number_of_images
        return -1

    @property
    def ready_to_start(self) -> bool:
        return self._allow_start and self.total == -1

    def _get_is_analysing_images(self) -> bool:
        return (
            self._allow_start
            and hasattr(self, "_first_pass_results")
            and bool(self._first_pass_results)
        )

    @property
    def progress(self) -> float:
        total = float(self.total)
        initiation_weight = 1
        if total > 0 and self._current_image_model:
            return (
                total - self.current_image_index + initiation_weight
            ) / (total + initiation_weight)

        return 0.0

    def __next__(self) -> bool:
        if self.waiting:
            return super().__next__()
        elif not self._stopping:
            if self._analysis_needs_init:
                return self._setup_first_iteration()
            elif not self._stopping:
                if not self._analyze_image():
                    self._stopping = True
                return not self._stopping
            else:
                self._finalize_analysis()
                raise StopIteration
        else:
            self._finalize_analysis()
            raise StopIteration

    def _finalize_analysis(self) -> None:
        if (self._start_time is None):
            self._logger.warning("ANALYSIS, Analysis was never started")
        else:
            self._logger.info(
                "ANALYSIS, Full analysis took {0} minutes".format(
                    ((time.time() - self._start_time) / 60.0),
                ),
            )
        self._logger.info(f'Analysis completed at {str(time.time())}')

        if self._analysis_job.chain:
            try:
                rc = rpc_client.get_client()
                if rc.create_feature_extract_job(
                    FeaturesFactory.to_dict(
                        FeaturesFactory.create(
                            analysis_directory=(
                                self._analysis_job.output_directory
                            ),
                            email=self._analysis_job.email,
                        ),
                    ),
                ):
                    self._logger.info("Enqueued feature extraction job")
                else:
                    self._logger.warning(
                        "Enqueing of feature extraction job refused",
                    )
            except Exception:
                self._logger.error(
                    "Could not spawn analysis at directory {0}".format(
                        self._analysis_job.output_directory
                    ),
                )
        else:
            self._mail(
                "Scan-o-Matic: Analysis for project '{project_name}' done.",
                SOM_MAIL_BODY,
                self._analysis_job
            )

        self._running = False

    def _analyze_image(self) -> bool:

        scan_start_time = time.time()
        image_model = self._first_pass_results.get_next_image_model()

        if image_model is None:
            self._stopping = True
            return False
        elif self._reference_compilation_image_model is None:
            # Using the first recieved model / last in project as reference
            # model. Used for one_time type of analysis settings
            self._reference_compilation_image_model = image_model

        # TODO: Verify that this isn't the thing causing the capping!
        if (
            image_model.fixture.grayscale is None
            or image_model.fixture.grayscale.section_values is None
            or image_model.image is None
        ):

            self._logger.error(
                "No grayscale analysis results for '{0}' means image not included in analysis".format(  # noqa: E501
                    '--NO IMAGE--' if image_model.image is None
                    else image_model.image.path,
                ),
            )
            return True

        # Overwrite grayscale with previous if has been requested
        if self._analysis_job.one_time_grayscale:

            self._logger.info(
                "Using the grayscale detected on {0} for {1}".format(
                    self._reference_compilation_image_model.image.path,
                    image_model.image.path,
                ),
            )

            image_model.fixture.grayscale = copy(
                self._reference_compilation_image_model.fixture.grayscale,
            )

        # Overwrite plate positions if requested
        if self._analysis_job.one_time_positioning:

            self._logger.info(
                "Using plate positions detected on {0} for {1}".format(
                   self._reference_compilation_image_model.image.path,
                   image_model.image.path,
                ),
            )

            image_model.fixture.orientation_marks_x = [
                v for v in
                self._reference_compilation_image_model.fixture.orientation_marks_x  # noqa: E501
            ]
            image_model.fixture.orientation_marks_y = [
                v for v in
                self._reference_compilation_image_model.fixture.orientation_marks_y  # noqa: E501
            ]
            image_model.fixture.plates = [
                copy(m) for m in
                self._reference_compilation_image_model.fixture.plates
            ]

        first_image_analysed = self._current_image_model is None
        self._current_image_model = image_model

        self._logger.info(
            f"ANALYSIS, Running analysis on '{image_model.image.path}'",
        )

        self._image.analyse(image_model)
        self._logger.info(
            "Analysis took {0}, will now write out results.".format(
                time.time() - scan_start_time,
            ),
        )

        features = self._image.features

        if features is None:
            self._logger.warning("Analysis features not set up correctly")

        image_data.ImageData.write_times(
            self._analysis_job,
            image_model,
            overwrite=first_image_analysed,
        )
        if not image_data.ImageData.write_image(
            self._analysis_job,
            image_model,
            features,
        ):
            self._stopping = True
            self._logger.critical(
                "Terminating analysis since output can't be stored",
            )
            return False

        self._logger.info(
            "Image took {0} seconds".format(time.time() - scan_start_time),
        )
        return True

    def _setup_first_iteration(self) -> bool:
        self._start_time = time.time()
        self._first_pass_results = first_pass_results.CompilationResults(
            self._analysis_job.compilation,
            self._analysis_job.compile_instructions)

        try:
            os.makedirs(self._analysis_job.output_directory)
        except OSError as e:
            if e.errno == errno.EEXIST:
                self._logger.warning(
                    "Output directory exists, previous data will be wiped",
                )
            else:
                self._running = False
                self._logger.critical(
                    "Can't create output directory '{0}'".format(
                        self._analysis_job.output_directory,
                    ),
                )
                raise StopIteration

        if (
            self._first_pass_results.plates is not None
            and len(self._first_pass_results.plates)
            != len(self._analysis_job.pinning_matrices)
        ):
            self._filter_pinning_on_included_plates()

        if self._original_model:
            dump(
                self._original_model,
                os.path.join(
                    self._analysis_job.output_directory,
                    Paths().analysis_model_file,
                ),
            )

        self._logger.info("Will remove previous files")

        self._remove_files_from_previous_analysis()

        self._image = analysis_image.ProjectImage(
            self._analysis_job,
            self._first_pass_results,
        )

        # TODO: Need rework to handle gridding of diff times for diff plates
        if not self._image.set_grid():
            self._stopping = True

        self._analysis_needs_init = False

        self._logger.info(
            'Primary data format will save {0}:{1}'.format(
                self._analysis_job.image_data_output_item,
                self._analysis_job.image_data_output_measure,
            ),
        )
        return True

    def _filter_pinning_on_included_plates(self) -> None:
        assert self._original_model is not None
        included_indices = (
            tuple()
            if self._first_pass_results.plates is None
            else tuple(
                p.index for p in self._first_pass_results.plates
            )
        )
        self._analysis_job.pinning_matrices = tuple(
            pm for i, pm in
            enumerate(self._analysis_job.pinning_matrices)
            if i in included_indices
        )
        self._logger.warning(
            "Inconsistency in number of plates reported in analysis instruction and compilation."  # noqa: E501
            f" Asuming pinning to be {self._analysis_job.pinning_matrices}"
        )
        self._original_model.pinning_matrices = (
            self._analysis_job.pinning_matrices
        )

    def _remove_files_from_previous_analysis(self) -> None:

        n = 0
        for p in image_data.ImageData.iter_image_paths(
            self._analysis_job.output_directory
        ):
            os.remove(p)
            n += 1

        if n:
            self._logger.info(f"Removed {n} pre-existing image data files")

        times_path = os.path.join(
            self._analysis_job.output_directory,
            Paths().image_analysis_time_series,
        )
        try:
            os.remove(times_path)
        except (IOError, OSError):
            pass
        else:
            self._logger.info("Removed pre-existing time data file")

        for i, _ in enumerate(self._analysis_job.pinning_matrices):

            for filename_pattern in (
                Paths().grid_pattern, Paths().grid_size_pattern,
                Paths().experiment_grid_error_image,
                Paths().experiment_grid_image_pattern
            ):

                grid_path = os.path.join(
                    self._analysis_job.output_directory,
                    filename_pattern,
                ).format(i + 1)
                try:
                    os.remove(grid_path)
                except (IOError, OSError):
                    pass
                else:
                    self._logger.info(
                        f"Removed pre-existing grid file '{grid_path}'",
                    )

        remove_state_from_path(self._analysis_job.output_directory)

    def setup(self, job: str | None = None, *_: object) -> None:
        if self._running:
            self.add_message("Cannot change settings while running")
            return

        if not self._analysis_job.output_directory:
            AnalysisModelFactory.set_default(
                self._analysis_job,
                [AnalysisModelFields.output_directory],
            )
            self._logger.info(
                "Using default '{0}' output directory".format(
                    self._analysis_job.output_directory
                ),
            )
        if not self._analysis_job.compile_instructions:
            self._analysis_job.compile_instructions = (
                Paths().get_project_compile_instructions_path_from_compilation_path(  # noqa: E501
                    self._analysis_job.compilation,
                )
            )
            self._logger.info(
                "Setting to default compile instructions path {0}".format(
                    self._analysis_job.compile_instructions,
                ),
            )

        allow_start = validate(self._analysis_job)
        self._original_model = copy(self._analysis_job)
        AnalysisModelFactory.set_absolute_paths(self._analysis_job)

        # Make logger start logging to disk
        logger_name = "Analysis Effector"
        logging_target = os.path.join(
            self._analysis_job.output_directory,
            Paths().analysis_run_log,
        )
        self._logger = get_logger(logger_name, logging_target)

        self._scanning_instructions = load_first_model(
            Paths().get_scan_instructions_path_from_compile_instructions_path(  # noqa: E501
                self._analysis_job.compile_instructions,
            ),
            ScanningModel,
        )

        if not self._scanning_instructions:
            self._logger.warning(
                "No information found about how the scanning was done,"
                " using empty instructions instead."
            )
            self._scanning_instructions = ScanningModelFactory.create()

        self.ensure_default_values_if_missing()

        self._allow_start = allow_start
        if not self._allow_start:
            self._logger.error(
                "Can't perform analysis; instructions don't validate."
            )
            for bad_instruction in get_invalid(self._analysis_job):
                self._logger.error(
                    "Bad value {0}={1}".format(
                        bad_instruction,
                        self._analysis_job[bad_instruction.name],
                    ),
                )
            self.add_message(
                "Can't perform analysis; instructions don't validate.",
            )
            self._stopping = True

    def ensure_default_values_if_missing(self) -> None:
        if not self._analysis_job.image_data_output_measure:
            AnalysisModelFactory.set_default(
                self._analysis_job,
                [AnalysisModelFields.image_data_output_measure],
            )
        if not self._analysis_job.image_data_output_item:
            AnalysisModelFactory.set_default(
                self._analysis_job,
                [AnalysisModelFields.image_data_output_item],
            )
