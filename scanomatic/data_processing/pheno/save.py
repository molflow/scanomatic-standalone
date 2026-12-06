import os
import pickle
import zipfile
from io import BytesIO
from typing import Optional

import numpy as np

import scanomatic.io.jsonizer as jsonizer
import scanomatic.io.paths as paths
from scanomatic.data_processing.pheno.state import PhenotyperSettings, PhenotyperState
from scanomatic.io.logger import get_logger

_logger = get_logger("Phenotype Saver")
_paths = paths.Paths()


def _do_ask_overwrite(path: str) -> bool:
    return input(f"Overwrite '{path}' (y/N)").strip().upper().startswith("Y")


def save_state(
    settings: PhenotyperSettings,
    state: PhenotyperState,
    dir_path: str,
    ask_if_overwrite: bool = True,
) -> None:
    """Save the `Phenotyper` instance's state for future work."""
    if not os.path.isdir(dir_path):
        os.makedirs(dir_path)

    p = os.path.join(dir_path, _paths.phenotypes_raw_npy)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        np.save(p, np.asanyarray(state.phenotypes))

    p = os.path.join(dir_path, _paths.vector_phenotypes_raw)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        np.save(p, np.asanyarray(state.vector_phenotypes))

    p = os.path.join(dir_path, _paths.vector_meta_phenotypes_raw)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        np.save(p, np.asanyarray(state.vector_meta_phenotypes))

    p = os.path.join(dir_path, _paths.normalized_phenotypes)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        np.save(p, np.asanyarray(state.normalized_phenotypes))

    p = os.path.join(dir_path, _paths.phenotypes_input_data)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        np.save(p, state.raw_growth_data)

    p = os.path.join(dir_path, _paths.phenotypes_input_smooth)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        np.save(p, np.asanyarray(state.smooth_growth_data))

    p = os.path.join(dir_path, _paths.phenotypes_filter)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        np.save(p, np.asanyarray(state.phenotype_filter))

    p = os.path.join(dir_path, _paths.phenotypes_reference_offsets)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        np.save(p, np.asanyarray(state.reference_surface_positions))

    p = os.path.join(dir_path, _paths.phenotypes_filter_undo)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        with open(p, 'wb') as fh:
            pickle.dump(state.phenotype_filter_undo, fh)

    p = os.path.join(dir_path, _paths.phenotype_times)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        np.save(p, np.asanyarray(state.times_data))

    p = os.path.join(dir_path, _paths.phenotypes_meta_data)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        with open(p, 'wb') as fh:
            pickle.dump(state.meta_data, fh)

    p = os.path.join(dir_path, _paths.phenotypes_extraction_params)
    if (
        not ask_if_overwrite
        or not os.path.isfile(p)
        or _do_ask_overwrite(p)
    ):
        jsonizer.dump(settings, p)

    _logger.info("State saved to '{0}'".format(dir_path))


def save_state_to_zip(
    base_name: str | None,
    settings: PhenotyperSettings,
    state: PhenotyperState,
    target: Optional[str] = None,
) -> Optional[BytesIO]:
    dir_path = os.sep.join((base_name or "").split(os.sep)[-2:])
    if not dir_path.strip() or dir_path == ".":
        dir_path = "analysis"

    zip_stream = BytesIO()
    with zipfile.ZipFile(zip_stream, 'w', zipfile.ZIP_DEFLATED, False) as archive:
        def add_file(name: str, contents: bytes) -> None:
            path = os.path.join(dir_path, name)
            _logger.info("Zipping %s", path)
            archive.writestr(path, contents)

        for name, value in (
            (_paths.phenotypes_raw_npy, state.phenotypes),
            (_paths.vector_phenotypes_raw, state.vector_phenotypes),
            (_paths.vector_meta_phenotypes_raw, state.vector_meta_phenotypes),
            (_paths.normalized_phenotypes, state.normalized_phenotypes),
            (_paths.phenotypes_input_data, state.raw_growth_data),
            (_paths.phenotypes_input_smooth, state.smooth_growth_data),
            (_paths.phenotypes_filter, state.phenotype_filter),
            (_paths.phenotypes_reference_offsets, state.reference_surface_positions),
            (_paths.phenotype_times, state.times_data),
        ):
            with BytesIO() as member:
                np.save(member, np.asanyarray(value))
                add_file(name, member.getvalue())

        add_file(_paths.phenotypes_filter_undo, pickle.dumps(state.phenotype_filter_undo))
        add_file(_paths.phenotypes_meta_data, pickle.dumps(state.meta_data))
        add_file(_paths.phenotypes_extraction_params, jsonizer.dumps(settings).encode())
        for info in archive.filelist:
            info.create_system = 0

    zip_stream.seek(0)
    if target:
        with open(target, 'wb') as fh:
            fh.write(zip_stream.read())
        zip_stream.close()
        _logger.info("Zip file saved to {0}".format(target))
        return None
    else:
        return zip_stream
