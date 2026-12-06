import glob
import os
import re

from scanomatic.generics.abstract_model_factory import (
    AbstractModelFactory,
    email_serializer,
)
from scanomatic.models import compile_project_model, fixture_models
from scanomatic.models.factories import fixture_factories


class CompileImageFactory(AbstractModelFactory[compile_project_model.CompileImageModel]):
    MODEL = compile_project_model.CompileImageModel
    STORE_SECTION_SERIALIZERS = {
        'index': int,
        'time_stamp': float,
        'path': str
    }

    @classmethod
    def create(cls, **settings: object) -> compile_project_model.CompileImageModel:
        model = super().create(**settings)
        if not model.time_stamp:
            cls.set_time_stamp_from_path(model)

        if model.index < 0:
            cls.set_index_from_path(model)

        return model

    @classmethod
    def set_time_stamp_from_path(
        cls,
        model: compile_project_model.CompileImageModel,
    ) -> None:
        match = re.search(r'(\d+\.\d+)\.tiff$', model.path)
        if match:
            model.time_stamp = float(match.groups()[0])

    @classmethod
    def set_index_from_path(
        cls,
        model: compile_project_model.CompileImageModel,
    ) -> None:
        match = re.search(r'_(\d+)_(\d+\.\d+)\.tiff$', model.path)
        if match:
            model.index = int(match.groups()[0])


class CompileProjectFactory(AbstractModelFactory[compile_project_model.CompileInstructionsModel]):
    MODEL = compile_project_model.CompileInstructionsModel
    _SUB_FACTORIES = {
        compile_project_model.CompileImageModel: CompileImageFactory,
    }
    STORE_SECTION_SERIALIZERS = {
        'compile_action': compile_project_model.COMPILE_ACTION,
        'images': (tuple, compile_project_model.CompileImageModel),
        'path': str,
        'start_condition': str,
        'email': email_serializer,
        'start_time': float,
        'fixture_type': compile_project_model.FIXTURE,
        'fixture_name': str,
        'overwrite_pinning_matrices': (tuple, tuple, int),
        'cell_count_calibration_id': str,
    }

    @classmethod
    def dict_from_path_and_fixture(
        cls,
        path: str,
        fixture: str | None = None,
        is_local: bool | None = None,
        compile_action: compile_project_model.COMPILE_ACTION = compile_project_model.COMPILE_ACTION.Initiate,
        **kwargs: object,
    ) -> dict[str, object]:
        model = cls.from_path_and_fixture(path, fixture, is_local, compile_action, **kwargs)
        return cls.to_dict(model) if model is not None else {}

    @classmethod
    def from_path_and_fixture(
        cls,
        path: str,
        fixture: str | None = None,
        is_local: bool | None = None,
        compile_action: compile_project_model.COMPILE_ACTION = compile_project_model.COMPILE_ACTION.Initiate,
        **kwargs: object,
    ) -> compile_project_model.CompileInstructionsModel | None:
        path = path.rstrip("/")

        if path != os.path.abspath(path):
            cls.get_logger().error("Not an absolute path, aborting")
            return None

        if is_local is None:
            is_local = not fixture

        image_path = os.path.join(path, "*.tiff")

        images = [
            {'path': p, 'index': i}
            for i, p in enumerate(sorted(glob.glob(image_path)))
        ]

        return cls.create(
            compile_action=compile_action.name,
            images=images,
            fixture_type=(
                is_local and compile_project_model.FIXTURE.Local.name
                or compile_project_model.FIXTURE.Global.name
            ),
            fixture_name=fixture,
            path=path,
            **kwargs,
        )


class CompileImageAnalysisFactory(
    AbstractModelFactory[compile_project_model.CompileImageAnalysisModel],
):
    MODEL = compile_project_model.CompileImageAnalysisModel
    _SUB_FACTORIES = {
        compile_project_model.CompileImageModel: CompileImageFactory,
        fixture_models.FixtureModel: fixture_factories.FixtureFactory
    }
    STORE_SECTION_SERIALIZERS = {
        'image': compile_project_model.CompileImageModel,
        'fixture': fixture_models.FixtureModel
    }
