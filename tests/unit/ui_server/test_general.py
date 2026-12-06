from collections.abc import Iterator
from pathlib import Path
from typing import Union

import pytest
from flask import Flask
from werkzeug.datastructures import MultiDict

from scanomatic.ui_server import general


@pytest.fixture(scope='module')
def app() -> Iterator[Flask]:
    _app = Flask("--dummy--")
    context = _app.app_context()
    context.push()
    try:
        yield _app
    finally:
        context.pop()


class TestJsonAbort:
    @pytest.mark.parametrize('status_code,success,is_endpoint,extra', (
        (300, False, True, {}),
        (400, True, False, {}),
        (500, False, True, {'3': 1, '1': 20}),
    ))
    def test_json_abort(
        self,
        app: Flask,
        status_code: int,
        success: bool,
        is_endpoint: bool,
        extra: dict[str, int],
    ) -> None:
        response = general.json_abort(status_code, success, is_endpoint, "", **extra)
        assert response.status_code == status_code
        assert response.get_json() == {
            'success': success, 'is_endpoint': is_endpoint, 'reason': '', **extra,
        }


@pytest.mark.parametrize("data,expect", (
    ('aGVsbG8=', b'hello'),
    ('aGVsbG8', b'hello'),
    (b'aGVsbG8', b'hello'),
))
def test_pad_decode_base64(data: Union[bytes, str], expect: bytes) -> None:
    assert general.pad_decode_base64(data) == expect


@pytest.mark.parametrize("data,expect", (
    ('aGVsbG8====', b'hello'),
    (b'aGVsbG8====', b'hello'),
))
def test_remove_pad_decode_base64(data: Union[bytes, str], expect: bytes) -> None:
    assert general.remove_pad_decode_base64(data) == expect


def test_get_image_data_as_array_from_str() -> None:
    im_str = (Path(__file__).parent / 'data' / 'image.b64').read_text()
    im = general.get_image_data_as_array(im_str)
    assert im.shape == (10, 10, 3)
    assert (im == 1).all()


def test_get_2d_list_accepts_indexed_and_text_form_fields() -> None:
    indexed = MultiDict([("markers[0][]", "1"), ("markers[0][]", "2")])
    assert general.get_2d_list(indexed, "markers") == (["1", "2"],)
    assert general.get_2d_list(indexed, "markers", {"type": float}) == ([1.0, 2.0],)
    fallback = MultiDict([("markers", "[[1, 2], [3, 4]]")])
    assert general.get_2d_list(fallback, "markers") == [[1.0, 2.0], [3.0, 4.0]]


@pytest.mark.parametrize(
    "name,expected",
    (
        ("/api/results/browse/my-project", True),
        ("/api/results/browse/my_project", True),
        ("/api/results/browse/../escape", False),
    ),
)
def test_safe_directory_name(name: str, expected: bool) -> None:
    assert general.safe_directory_name(name) is expected
