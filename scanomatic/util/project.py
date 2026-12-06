import glob
import os

import scanomatic.io.paths as paths
from scanomatic.io.jsonizer import dump, load_first_model
from scanomatic.io.logger import get_logger
from scanomatic.models.scanning_model import ScanningModel
from scanomatic.models.validators.validate import validate

_logger = get_logger("Projects util")
_paths = paths.Paths()


def rename_project(
    new_name: str,
    old_name: str | None = None,
    update_folder_name: bool = True,
    update_image_names: bool = True,
    update_scan_instructions: bool = True,
) -> None:

    if update_image_names:
        rename_project_images(new_name, old_name=old_name)

    if update_scan_instructions:
        rename_scan_instructions(new_name, old_name=old_name)

    if update_folder_name:
        rename_project_folder(new_name)


def _get_basepath(name: str) -> str:

    return os.path.dirname(os.path.abspath(name))


def _ensure_only_basename(name: str) -> str:

    return os.path.basename(os.path.abspath(name))


def _ensure_valid_old_name(old_name: str | None) -> str:

    if old_name is None:
        return os.path.basename(os.path.abspath("."))
    return old_name


def rename_project_images(new_name: str, old_name: str | None = None) -> None:

    base_path = _get_basepath(new_name)
    new_name = _ensure_only_basename(new_name)
    old_name = _ensure_valid_old_name(old_name)
    cut_site = len(old_name)
    search_pattern = "{0}_*_*.tiff".format(old_name)

    for image_path in glob.glob(os.path.join(base_path, search_pattern)):

        image_name = os.path.basename(image_path)
        destination = os.path.join(base_path, new_name + image_name[cut_site:])
        _logger.info("Renaming file {0} => {1}".format(image_path, destination))

        os.rename(image_path, destination)


def rename_project_folder(new_name: str) -> None:

    base_path = _get_basepath(new_name)
    destination = os.path.join(os.path.dirname(base_path), new_name)

    _logger.info("Renaming project directory {0} => {1}".format(
        base_path,
        destination,
    ))

    os.rename(base_path, destination)


def rename_scan_instructions(
    new_name: str, old_name: str | None = None, **model_updates: object
) -> None:

    base_path = _get_basepath(new_name)
    new_name = _ensure_only_basename(new_name)
    old_name = _ensure_valid_old_name(old_name)

    for instructions in glob.glob(
        os.path.join(
            base_path,
            _paths.scan_project_file_pattern.format(old_name + "*"),
        )
    ):

        destination = os.path.join(
            base_path,
            os.path.basename(instructions.replace(old_name, new_name, 1)),
        )
        _logger.info("Renaming file {0} => {1}".format(
            instructions,
            destination,
        ))
        os.rename(instructions, destination)
        m = load_first_model(destination, ScanningModel)
        if m is None:
            _logger.error(f"Cannot read scan instructions from {destination}")
            continue
        m.project_name = new_name
        for key, value in model_updates.items():
            setattr(m, key, value)
        if validate(m):
            dump(
                m,
                destination,
                merge=True,
            )

            _logger.info("Updated the contents of {0}".format(destination))
        else:
            _logger.error(
                "Can't update contents of {0} because model doesn't validate".format(  # noqa: E501
                    destination,
                ),
            )
