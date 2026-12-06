import json

import requests


def post_json(url: str, payload: object) -> requests.Response:

    return requests.post(
        url,
        headers={"Content-Type": 'application/json'},
        data=json.dumps(payload)
    )
