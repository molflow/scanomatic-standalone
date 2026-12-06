import re
from typing import cast

from scanomatic.generics.abstract_model_factory import (
    AbstractModelFactory,
    SubFactoryDict,
    float_list_serializer,
    rename_setting
)
from scanomatic.models.fixture_models import (
    FixtureModel,
    FixturePlateModel,
    GrayScaleAreaModel
)


class FixturePlateFactory(AbstractModelFactory):
    MODEL = FixturePlateModel
    STORE_SECTION_SERIALIZERS = {
        "index": int,
        "x1": int,
        "y1": int,
        "x2": int,
        "y2": int
    }

    @classmethod
    def create(cls, **settings) -> FixturePlateModel:
        return cast(
            FixturePlateModel,
            super(FixturePlateFactory, cls).create(**settings),
        )


class GrayScaleAreaModelFactory(AbstractModelFactory):
    MODEL = GrayScaleAreaModel
    STORE_SECTION_SERIALIZERS = {
        'name': str,
        'section_values': float_list_serializer,
        'width': float,
        'section_length': float,
        'x1': int,
        'x2': int,
        'y1': int,
        'y2': int,
    }

    @classmethod
    def create(cls, **settings) -> GrayScaleAreaModel:
        rename_setting(settings, 'values', 'section_values')
        return cast(
            GrayScaleAreaModel,
            super(GrayScaleAreaModelFactory, cls).create(**settings),
        )


class FixtureFactory(AbstractModelFactory):
    MODEL = FixtureModel
    _SUB_FACTORIES: SubFactoryDict = {
            FixturePlateModel: FixturePlateFactory,
            GrayScaleAreaModel: GrayScaleAreaModelFactory
    }
    STORE_SECTION_SERIALIZERS = {
        'grayscale': GrayScaleAreaModel,
        "orientation_marks_x": float_list_serializer,
        "orientation_marks_y": float_list_serializer,
        "shape": list,
        "coordinates_scale": float,
        "scale": float,
        "path": str,
        "name": str,
        "plates": (tuple, FixturePlateModel)
    }

    @classmethod
    def create(cls, **settings) -> FixtureModel:
        for (old_name, new_name) in [
            ("grayscale_indices", "grayscale_targets"),
            ("mark_X", "orientation_marks_x"),
            ("mark_Y", "orientation_marks_y"),
            ("Image Shape", "shape"),
            ("Scale", "coordinates_scale"),
            ("File", "path"),
            ("Time", "time")
        ]:
            rename_setting(settings, old_name, new_name)

        if "plates" not in settings or not settings["plates"]:
            settings["plates"] = []

        for plate_name in list(settings):
            match = re.fullmatch(r"plate_(\d+)_area", plate_name)
            if match and settings[plate_name]:
                (x1, y1), (x2, y2) = settings.pop(plate_name)
                settings["plates"].append(FixturePlateFactory.create(
                    index=int(match.group(1)),
                    x1=x1,
                    x2=x2,
                    y1=y1,
                    y2=y2,
                ))

        return cast(
            FixtureModel,
            super(FixtureFactory, cls).create(**settings),
        )
