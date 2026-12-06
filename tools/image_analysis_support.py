from collections.abc import Sequence
from typing import TypedDict

from scanomatic.generics.model import Model


class VersionChangesModel(Model):
    def __init__(self, **kwargs: object) -> None:
        self.first_pass_change_1: float = 0.997
        self.oldest_allow_fixture: float = 0.9991
        super().__init__()


PlateMetadata = TypedDict(
    "PlateMetadata",
    {"Version": float, "Pinning Matrices": Sequence[Sequence[int] | None]},
)


def get_active_plates(
    meta_data: PlateMetadata,
    suppress_analysis: bool,
    graph_watch: Sequence[int],
    versions: VersionChangesModel,
) -> tuple[int, list[str]]:
    """Makes list of only relevant plates according to how
    analysis was started"""

    plate_position_keys = []

    if meta_data['Version'] >= versions.first_pass_change_1:
        v_offset = 1
    else:
        v_offset = 0

    for i in range(len(meta_data['Pinning Matrices'])):
        if (
            (suppress_analysis is False or graph_watch[0] == i)
            and meta_data['Pinning Matrices'][i] is not None
        ):
            plate_position_keys.append("plate_{0}_area".format(i + v_offset))

    plates = len(plate_position_keys)

    return plates, plate_position_keys
