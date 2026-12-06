from collections.abc import Iterable
from typing import TypedDict

import numpy as np
from flask import Blueprint, Response, current_app, jsonify, request, send_file
from pydantic import ValidationError

from scanomatic.data_processing import calibration
from scanomatic.data_processing.calibration import delete_ccc
from scanomatic.image_analysis import first_pass_image
from scanomatic.image_analysis.exceptions import GrayscaleError
from scanomatic.image_analysis.grayscale import get_grayscale
from scanomatic.image_analysis.grayscale_detection import detect_grayscale
from scanomatic.image_analysis.grid_array import GridArray
from scanomatic.image_analysis.grid_cell import GridCell
from scanomatic.io.fixtures import Fixtures
from scanomatic.io.paths import Paths
from scanomatic.models.factories.analysis_factories import AnalysisModelFactory
from scanomatic.ui_server.json_safety import sanitize_json_numbers

from .general import (
    GridParameters,
    get_grayscale_is_valid,
    grid_cell_corners,
    json_abort,
    serve_numpy_as_image,
    valid_array_dimensions,
)


def get_int_tuple(data: Iterable[int | str] | None) -> tuple[int, ...] | None:

    if data:
        return tuple(int(v) for v in data)
    return None


blueprint = Blueprint('calibration_api', __name__)


@blueprint.route("/active", methods=['GET'])
def get_active_calibrations() -> Response:

    cccs = [
        {
            'id': ccc[calibration.CellCountCalibration.identifier],
            'species': ccc[calibration.CellCountCalibration.species],
            'reference':
                ccc[calibration.CellCountCalibration.reference],
        }
        for ccc in calibration.get_active_cccs().values()
    ]

    return jsonify(cccs=cccs)


@blueprint.route("/under_construction", methods=['GET'])
def get_under_construction_calibrations() -> Response:

    try:
        identifiers, cccs = zip(
            *calibration.get_under_construction_cccs().items()
        )
        return jsonify(
            identifiers=identifiers,
            species=[
                ccc[calibration.CellCountCalibration.species]
                for ccc in cccs],
            references=[
                ccc[calibration.CellCountCalibration.reference]
                for ccc in cccs]
        )
    except ValueError:
        return json_abort(
            400,
            reason="No CCCs are under constructions"
        )


@blueprint.route("/initiate_new", methods=['POST'])
def initiate_new_ccc() -> Response:

    data_object = request.get_json(silent=True, force=True)
    if not data_object:
        data_object = request.values

    species = data_object.get("species")
    reference = data_object.get("reference")
    if not isinstance(species, str) or not isinstance(reference, str):
        return json_abort(400, reason="Species and reference are required")
    ccc = calibration.get_empty_ccc(species, reference)
    if ccc is None:
        return json_abort(
            400,
            reason="Combination of species and reference not unique"
        )

    success = calibration.add_ccc(ccc)

    if not success:
        return json_abort(
            400,
            reason="Possibly someone just beat you to that combination " +
            "of species and reference!"
        )

    return jsonify(
        identifier=ccc[calibration.CellCountCalibration.identifier],
        access_token=ccc[
            calibration.CellCountCalibration.edit_access_token]
    )


@blueprint.route("/<ccc_identifier>/add_image", methods=['POST'])
def upload_ccc_image(ccc_identifier: str) -> Response:

    data_object = request.get_json(silent=True, force=True)
    if not data_object:
        data_object = request.values

    image = request.files.get('image', default=None)
    if image is None:
        return json_abort(
            400,
            reason="Didn't get any image"
        )

    image_identifier = calibration.add_image_to_ccc(
        ccc_identifier, image, access_token=data_object.get("access_token")
    )

    if not image_identifier:
        return json_abort(
            401,
            reason="Refused to save image, probably bad access token"
        )

    return jsonify(image_identifier=image_identifier)


@blueprint.route("/<ccc_identifier>/image_list", methods=['GET'])
def list_ccc_images(ccc_identifier: str) -> Response:

    image_list = calibration.get_image_identifiers_in_ccc(ccc_identifier)
    if image_list is False:
        return json_abort(
            400,
            reason="No such ccc known"
        )

    return jsonify(image_identifiers=image_list)


@blueprint.route(
    "/<ccc_identifier>/image/<image_identifier>/get",
    methods=['GET'])
def download_ccc_image(ccc_identifier: str, image_identifier: str) -> Response:

    im_path = Paths().ccc_image_pattern.format(
        ccc_identifier, image_identifier)
    return send_file(im_path, mimetype='Image/Tiff')


@blueprint.route(
    "/<ccc_identifier>/image/<image_identifier>/data/set",
    methods=['POST'])
def set_ccc_image_data(ccc_identifier: str, image_identifier: str) -> Response:
    """ Sets any of the allowed image data fields

    Most easy way to find out which these are is to look at
    /<ccc_identifier>/image/get/<image_identifier>/data

    Note: The request must contain an access_token

    Args:
        ccc_identifier: The ccc identifier
        image_identifier: The image identifier

    Returns:

    """
    data_object = request.get_json(silent=True, force=True)
    if not data_object:
        data_object = request.values

    data_update = {}
    for data_type in calibration.CCCImage:
        if data_type is calibration.CCCImage.identifier:
            continue
        val = data_object.get(data_type.name, None)
        if val:
            if (
                data_type is calibration.CCCImage.marker_x
                or data_type is calibration.CCCImage.marker_y
                and isinstance(val, str)
            ):

                try:
                    val = [float(v) for v in val.split(",")]
                except ValueError:
                    current_app.logger.warning(
                        "The parameter " +
                        "{0} value '{1}' not understood".format(
                            data_type, val))
                    continue

            data_update[data_type.name] = val

            if data_type is calibration.CCCImage.fixture and \
                    calibration.CCCImage.grayscale_name.name not in \
                    list(data_object.keys()) and isinstance(val, str):

                fixture_settings = Fixtures()[val]
                if fixture_settings is not None:
                    data_update[
                        calibration.CCCImage.grayscale_name.name] = \
                        fixture_settings.model.grayscale.name

    success = calibration.set_image_info(
        ccc_identifier,
        image_identifier,
        access_token=data_object.get("access_token"),
        **data_update
    )

    if not success:
        return json_abort(
            401,
            reason="Update refused, probably bad access token"
        )

    return jsonify()


@blueprint.route(
    "/<ccc_identifier>/image/<image_identifier>/data/get",
    methods=['GET'])
def get_ccc_image_data(ccc_identifier: str, image_identifier: str) -> Response:

    data = calibration.get_image_json_from_ccc(
        ccc_identifier, image_identifier)
    if data is None:
        return json_abort(
            400,
            reason="The image or CCC don't exist"
        )

    return jsonify(**{
        key.name: value for key, value in data.items()
        if isinstance(key, calibration.CCCImage) and key is not calibration.CCCImage.plates
    })


@blueprint.route(
    "/<ccc_identifier>/image/<image_identifier>/slice/set",
    methods=['POST'])
def slice_ccc_image(ccc_identifier: str, image_identifier: str) -> Response:

    data_object = request.get_json(silent=True, force=True)
    if not data_object:
        data_object = request.values

    data = first_pass_image.get_local_fixture_for_image(
        ccc_identifier, image_identifier)
    if data is None:
        return json_abort(
            400,
            reason="The image or CCC don't exist or not enough info set " +
            "to do slice"
        )

    success = calibration.save_image_slices(
        ccc_identifier, image_identifier,
        grayscale_slice=data["grayscale"],
        plate_slices=data['plates'],
        access_token=data_object.get("access_token"))

    if not success:
        return json_abort(
            401,
            reason="Probably not the correct access token."
        )

    return jsonify()


@blueprint.route(
    "/<ccc_identifier>/image/<image_identifier>/slice/get/<slice>",
    methods=['GET'])
def get_ccc_image_slice(ccc_identifier: str, image_identifier: str, slice: str) -> Response:
    """

    :param ccc_identifier:
    :param image_identifier:
    :param slice: either 'gs' for grayscale or the plate index 0-3
    :return:
    """
    if slice.lower() == 'gs':
        image = calibration.get_grayscale_slice(
            ccc_identifier, image_identifier)
    else:
        try:
            plate = int(slice)
        except ValueError:
            return json_abort(400, reason="Expected gs or a plate index")
        image = calibration.get_plate_slice(
            ccc_identifier, image_identifier, plate, gs_transformed=False)

    if image is None:
        return json_abort(
            400,
            reason="No such image slice exists, has it been sliced?"
        )
    return serve_numpy_as_image(image)


@blueprint.route(
    "/<ccc_identifier>/image/<image_identifier>/grayscale/analyse",
    methods=['POST'])
def analyse_ccc_image_grayscale(ccc_identifier: str, image_identifier: str) -> Response:

    data_object = request.get_json(silent=True, force=True)
    if not data_object:
        data_object = request.values

    grayscale_image = calibration.get_grayscale_slice(
        ccc_identifier, image_identifier)
    image_data = calibration.get_image_json_from_ccc(
        ccc_identifier, image_identifier)
    if image_data is None:
        return json_abort(
            400,
            reason='Unknown image or CCC'
        )

    gs_name = image_data[calibration.CCCImage.grayscale_name]
    if gs_name is None or grayscale_image is None:
        return json_abort(400, reason="Missing grayscale name or image slice")
    grayscale_config = get_grayscale(gs_name)
    try:
        values = detect_grayscale(
            grayscale_image,
            grayscale_config,
            debug=False,
        )
    except GrayscaleError:
        return json_abort(
            400,
            reason='Failed to detect grayscale'
        )
    valid = get_grayscale_is_valid(values, grayscale_config)
    if not valid:
        return json_abort(
            400,
            reason='Grayscale results are not valid'
        )

    success = calibration.set_image_info(
        ccc_identifier, image_identifier,
        grayscale_source_values=values,
        grayscale_target_values=grayscale_config.targets,
        access_token=data_object.get("access_token")
    )

    if success:

        return jsonify(
            source_values=values,
            target_values=grayscale_config.targets
        )

    else:

        return json_abort(
            401,
            reason="Refused to set image grayscale info, probably bad " +
            "access token"
        )


@blueprint.route(
    "/<ccc_identifier>/image/<image_identifier>/plate/<int:plate>/transform",
    methods=['POST'])
def transform_ccc_image_plate(ccc_identifier: str, image_identifier: str, plate: int) -> Response:

    data_object = request.get_json(silent=True, force=True)
    if not data_object:
        data_object = request.values

    success = calibration.transform_plate_slice(
        ccc_identifier,
        image_identifier,
        plate,
        access_token=data_object.get("access_token")
    )
    if not success:
        return json_abort(
            401,
            reason="Probably bad access token, or not having sliced " +
            "image and analysed grayscale first"
        )

    return jsonify()


@blueprint.route(
    "/<ccc_identifier>/image/<image_identifier>/plate/<int:plate>/grid/set",
    methods=['POST'])
def grid_ccc_image_plate(ccc_identifier: str, image_identifier: str, plate: int) -> Response:

    image_data = calibration.get_image_json_from_ccc(
        ccc_identifier, image_identifier)
    if image_data is None:
        return json_abort(
            400,
            reason="The image or CCC don't exist",
        )

    image = calibration.get_plate_slice(
        ccc_identifier, image_identifier, plate, gs_transformed=False)
    if image is None:
        return json_abort(
            400,
            reason="No such image slice exists, has it been sliced?",
        )

    data_object = request.get_json(silent=True, force=True)
    if not data_object:
        data_object = request.values

    try:
        parameters = GridParameters.model_validate({
            "pinning_format": data_object.get("pinning_format"),
            "gridding_correction": data_object.get("gridding_correction") or None,
        })
    except ValidationError:
        return json_abort(400, reason="Invalid pinning format or gridding correction")

    analysis_model = AnalysisModelFactory.create()
    analysis_model.output_directory = ""
    grid_array = GridArray(
        (None, plate - 1), parameters.pinning_format, analysis_model)

    if not grid_array.detect_grid(image, grid_correction=parameters.gridding_correction):
        if not grid_array.has_grid:
            return json_abort(400, reason="Grid detection failed")
        xy1, xy2 = grid_cell_corners(grid_array)

        return json_abort(
            400,
            grid=grid_array.grid,
            xy1=xy1,
            xy2=xy2,
            reason="Grid detection failed",
        )

    grid = grid_array.grid
    xy1, xy2 = grid_cell_corners(grid_array)

    grid_path = Paths().ccc_image_plate_grid_pattern.format(
        ccc_identifier, image_identifier, plate)
    np.save(grid_path, grid)

    current_app.logger.info(
        "xy1 shape {0}, xy2 shape {1}".format(
            np.asarray(xy1).shape, np.asarray(xy2).shape)
    )

    success = calibration.set_plate_grid_info(
        ccc_identifier, image_identifier, plate,
        grid_shape=parameters.pinning_format,
        grid_cell_size=grid_array.grid_cell_size,
        access_token=data_object.get("access_token"))

    if not success:
        return json_abort(
            401,
            grid=grid_array.grid,
            xy1=xy1,
            xy2=xy2,
            reason="Probably bad access token, or trying to re-grid " +
            "image after has been used"
        )

    return jsonify(
        grid=sanitize_json_numbers(grid_array.grid),
        xy1=sanitize_json_numbers(xy1),
        xy2=sanitize_json_numbers(xy2)
    )


class ColonyBounds(TypedDict):
    ylow: int
    yhigh: int
    xlow: int
    xhigh: int
    center: tuple[float, float]


def get_bounding_box_for_colony(
    grid: np.ndarray, x: int, y: int, width: float, height: float
) -> ColonyBounds:

    px_y, px_x = grid[:, y, x]
    px_y = max(px_y, 0)
    px_x = max(px_x, 0)
    return {
        'ylow': int(max(np.round(px_y - height / 2), 0)),
        'yhigh': int(np.round(px_y + height / 2) + 1),
        'xlow': int(max(np.round(px_x - width / 2), 0)),
        'xhigh': int(np.round(px_x + width / 2) + 1),
        'center': (px_y, px_x),
    }


def get_colony_detection(colony_im: np.ndarray) -> GridCell:

    # first plate, upper left colony (just need something):
    identifier = ["unknown_image!", 0, [0, 0]]

    grid_cell = GridCell(identifier, None, save_extra_data=False)
    grid_cell.source = colony_im.astype(np.float64)

    grid_cell.attach_analysis(
        blob=True, background=True, cell=True,
        run_detect=False)

    grid_cell.detect(remember_filter=False)
    return grid_cell


@blueprint.route(
    "/<ccc_identifier>/image/<image_identifier>" +
    "/plate/<int:plate>/detect/colony/<int:x>/<int:y>", methods=["POST"])
def detect_colony(
    ccc_identifier: str, image_identifier: str, plate: int, x: int, y: int
) -> Response:

    image = calibration.get_plate_slice(
        ccc_identifier, image_identifier, plate, True)

    if image is None:
        return json_abort(
            400,
            reason="Image plate slice hasn't been prepared probably"
        )

    grid_path = Paths().ccc_image_plate_grid_pattern.format(
        ccc_identifier, image_identifier, plate)
    try:
        grid = np.load(grid_path)
    except IOError:
        return json_abort(
            400,
            reason="Gridding is missing"
        )

    image_json = calibration.get_image_json_from_ccc(
        ccc_identifier, image_identifier)

    if not image_json or plate not in \
            image_json[calibration.CCCImage.plates]:

        return json_abort(
            400,
            reason="Image id not known or plate not know"
        )

    plate_json = image_json[calibration.CCCImage.plates][plate]
    cell_size = plate_json[calibration.CCCPlate.grid_cell_size]
    if cell_size is None or len(cell_size) != 2:
        return json_abort(400, reason="Missing grid cell size")
    h, w = cell_size
    box = get_bounding_box_for_colony(grid, x, y, w, h)
    colony_im = image[
        box['ylow']: box['yhigh'],
        box['xlow']: box['xhigh'],
    ]

    grid_cell = get_colony_detection(colony_im)
    if grid_cell.source is None:
        return json_abort(400, reason="Missing colony image")
    blob = grid_cell.blob.filter_array
    background = grid_cell.background.filter_array
    blob_exists = blob.any()
    blob_pixels = grid_cell.source[blob]
    background_exists = background.any()
    background_reasonable = background.sum() >= 20

    return jsonify(
        blob=sanitize_json_numbers(blob.tolist()),
        background=sanitize_json_numbers(background.tolist()),
        image=sanitize_json_numbers(grid_cell.source.tolist()),
        image_max=sanitize_json_numbers(grid_cell.source.max()),
        image_min=sanitize_json_numbers(grid_cell.source.min()),
        blob_max=sanitize_json_numbers(blob_pixels.max() if blob_exists else -1),
        blob_min=sanitize_json_numbers(blob_pixels.min() if blob_exists else -1),
        blob_exists=int(blob_exists),
        background_exists=int(background_exists),
        background_reasonable=int(background_reasonable),
        grid_position=sanitize_json_numbers(box['center']),
    )


@blueprint.route(
    "/<ccc_identifier>/image/<image_identifier>/" +
    "plate/<int:plate>/compress/colony/<int:x>/<int:y>", methods=["POST"])
def compress_calibration(
    ccc_identifier: str, image_identifier: str, plate: int, x: int, y: int
) -> Response:
    """Set compressed calibration entry

    Request Keys:
        "image": The grayscale calibrated image
        "blob": The filter indicating what is the colony
        "background": The filter indicating what is the background
        "override_small_background": boolean for allowing less than
            20 pixel backgrounds
    Returns:

    """
    data_object = request.get_json(silent=True, force=True)
    if not data_object:
        data_object = request.values

    image_data = calibration.get_image_json_from_ccc(
        ccc_identifier, image_identifier)
    if image_data is None:
        return json_abort(
            400,
            reason="The image or CCC don't exist"
        )

    try:
        image = np.array(data_object.get("image", [[]]), dtype=np.float64)
    except TypeError:
        return json_abort(
            400,
            reason="Image data is not understandable as a float array"
        )

    try:
        blob_filter = np.array(data_object.get("blob", [[]]), dtype=bool)
    except TypeError:
        return json_abort(
            400,
            reason="Blob filter data is not understandable as a boolean " +
            "array"
        )

    try:
        background_filter = np.array(
            data_object.get("background", [[]]), dtype=bool)
    except TypeError:
        return json_abort(
            400,
            reason="Background filter data is not understandable as a " +
            "boolean array"
        )

    if not valid_array_dimensions(
            2, image, blob_filter, background_filter):
        return json_abort(
            400,
            reason="Supplied data does not have the correct dimensions." +
            " Image-shape is {0}, blob {1}, and bg {2}.".format(
                image.shape, blob_filter.shape, background_filter.shape) +
            " All need to be identical shape and 2D."
        )

    if (blob_filter & background_filter).any():
        return json_abort(
            400,
            reason="Blob and background filter may not overlap"
        )

    if not blob_filter.any():
        return json_abort(
            400,
            reason="Blob is empty/there's no colony detected"
        )

    if background_filter.sum() < 3:
        return json_abort(
            400,
            reason="Background must be consisting of at least 3 pixels"
        )

    if background_filter.sum() < 20 and not data_object.get(
            "override_small_background", False):

        return json_abort(
            400,
            reason="Background must be at least 20 pixels." +
            " Currently only {0}.".format(background_filter.sum()) +
            " This check can be over-ridden."
        )

    try:
        cell_count = int(data_object['cell_count'])
    except KeyError:
        return json_abort(
            400, reason="Missing expected parameter cell_count")
    except ValueError:
        return json_abort(400, reason="cell_count should be an integer")
    if cell_count < 0:
        return json_abort(
            400, reason="cell_count should be greater or equal than zero")

    if calibration.set_colony_compressed_data(
            ccc_identifier, image_identifier, plate, x, y, cell_count,
            image=image, blob_filter=blob_filter,
            background_filter=background_filter,
            access_token=data_object.get("access_token")):

        return jsonify()

    else:

        return json_abort(
            401,
            reason="Probably invalid access token"
        )


@blueprint.route('/<ccc_identifier>/delete', methods=['POST'])
def delete_non_deployed_calibration(ccc_identifier: str) -> Response:

    data_object = request.get_json(silent=True, force=True)
    if not data_object:
        data_object = request.values

    if not calibration.is_valid_edit_request(
            ccc_identifier,
            access_token=data_object.get("access_token")):

        return json_abort(
            401,
            reason="Invalid access token or CCC not under construction")

    if delete_ccc(
            ccc_identifier,
            access_token=data_object.get("access_token")):

        return jsonify()

    else:

        return json_abort(
            400,
            reason='Unexpected error removing CCC'
        )


@blueprint.route('/<ccc_identifier>/construct/<int:power>', methods=['POST'])
def construct_calibration(ccc_identifier: str, power: int) -> Response:

    data_object = request.get_json(silent=True, force=True)
    if not data_object:
        data_object = request.values

    if not calibration.is_valid_edit_request(
            ccc_identifier,
            access_token=data_object.get("access_token")):

        return json_abort(
            401,
            reason="Invalid access token or CCC not under construction"
        )

    response = calibration.construct_polynomial(
        ccc_identifier,
        power,
        access_token=data_object.get("access_token")
    )

    if not response:
        return json_abort(400, reason="Failed to save ccc.")
    response["colonies"] = calibration.get_all_colony_data(ccc_identifier)

    if response["validation"] == "OK":
        return jsonify(
            **response
        )

    extra_info = ''
    if 'polynomial_coefficients' in response:
        extra_info = ' ({})'.format(
            calibration.poly_as_text(np.asarray(response['polynomial_coefficients'])))
    if 'correlation' in response:
        extra_info += ' correlation: {}'.format(response['correlation'])

    return json_abort(
        400,
        reason="Construction refused. " +
        "Validation of polynomial says: {}{}".format(
            response["validation"],
            extra_info
        ))


@blueprint.route('/<ccc_identifier>/finalize', methods=['POST'])
def finalize_calibration(ccc_identifier: str) -> Response:
    data_object = request.get_json(silent=True, force=True)
    if not data_object:
        data_object = request.values

    if not calibration.is_valid_edit_request(
            ccc_identifier,
            access_token=data_object.get("access_token")):

        return json_abort(
            401,
            reason="Invalid access token or CCC not under construction"
        )

    if calibration.activate_ccc(
            ccc_identifier,
            access_token=data_object.get("access_token")):
        return jsonify()
    else:
        return json_abort(
            400,
            reason="Failed to activate ccc"
        )
