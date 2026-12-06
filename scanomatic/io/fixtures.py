import os
from typing import Optional

from scanomatic.io.jsonizer import JSONSerializationError, dump, load_first_model
from scanomatic.io.logger import get_logger
from scanomatic.models.factories.fixture_factories import FixtureFactory
from scanomatic.models.fixture_models import FixtureModel

from .paths import Paths


class FixtureSettings:
    def __init__(self, name: str, dir_path: str | None = None, overwrite: bool = False) -> None:
        self._logger = get_logger("Fixture {0}".format(name))
        path_name = Paths().get_fixture_path(name, only_name=True)
        if dir_path:
            conf_rel_path = Paths().fixture_conf_file_rel_pattern.format(
                path_name,
            )
            self._conf_path = os.path.join(dir_path, conf_rel_path)
        else:
            self._conf_path = Paths().get_fixture_path(name)
        self.model = self._load_model(name, overwrite)

    def _load_model(self, name: str, overwrite: bool = False) -> FixtureModel:
        if overwrite:
            return FixtureFactory.create(path=self._conf_path, name=name)

        try:
            val = load_first_model(self._conf_path, FixtureModel)
        except JSONSerializationError:
            self._logger.error(
                "Trying to load an outdated fixture at {0}, this won't work".format(  # noqa: E501
                    self._conf_path,
                ),
            )
            return FixtureFactory.create(path=self._conf_path, name=name)
        else:
            if val is None:
                return FixtureFactory.create(path=self._conf_path, name=name)
            else:
                return val

    def get_marker_positions(self) -> list[tuple[float, float]]:
        return list(zip(
            self.model.orientation_marks_x,
            self.model.orientation_marks_y
        ))

    @property
    def path(self) -> str:
        return self._conf_path

    def update_path_to_local_copy(self, local_directory: str) -> None:
        self._conf_path = os.path.join(
            local_directory,
            Paths().experiment_local_fixturename,
        )

    def get_marker_path(self) -> Optional[str]:
        paths = Paths()
        if self.model.orientation_mark_path:
            marker_paths: tuple[str, ...] = (
                self.model.orientation_mark_path,
                os.path.join(
                    paths.images,
                    os.path.basename(self.model.orientation_mark_path)
                ),
                paths.marker,
            )
        else:
            marker_paths = (paths.marker,)

        for path in marker_paths:
            try:
                with open(path, 'rb') as _:
                    self._logger.info("Using marker at '{0}'".format(path))
                    return path
            except IOError:
                self._logger.warning(
                    f"The designated orientation marker file does not exist ({path})",  # noqa: E501
                )
        return None

    def save(self) -> None:
        dump(
            self.model,
            self.path,
            merge=True,
        )


class Fixtures:
    def __init__(self) -> None:
        self._fixtures: Optional[dict[str, FixtureSettings]] = None
        self.update()

    def __getitem__(self, fixture: str | None) -> Optional[FixtureSettings]:
        if self._fixtures and fixture is not None:
            return self._fixtures.get(fixture)
        return None

    def __contains__(self, name: object) -> bool:
        return self._fixtures is not None and name in self._fixtures

    def update(self) -> None:
        directory = Paths().fixtures
        extension = ".config"

        list_fixtures = [
            x.split(extension, 1)[0] for x in
            [
                fixture for fixture in os.listdir(directory)
                if fixture.lower().endswith(extension)
            ]
        ]
        self._fixtures = {}
        for f in list_fixtures:
            if f.lower() != "fixture":
                fixture = FixtureSettings(f, directory)
                self._fixtures[fixture.model.name] = fixture

    def get_names(self) -> tuple[str, ...]:
        if self._fixtures is None:
            return tuple()

        return tuple(sorted(self._fixtures.keys()))

    def fill_model(self, model: dict[str, str | float]) -> None:
        fixture_name = model['fixture']
        if not isinstance(fixture_name, str):
            raise TypeError("Expected fixture name to be a string")
        fixture = self[fixture_name]
        if fixture is not None:
            model['im-original-scale'] = fixture.model.scale
            model['fixture-file'] = fixture.path

        else:
            model['im-original-scale'] = 1.0
            model['im-scale'] = 1.0
            model['fixture-file'] = Paths().get_fixture_path(
                fixture_name,
                only_name=True,
            )
