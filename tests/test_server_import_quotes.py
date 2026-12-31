from __future__ import annotations

import json

from app.services.server import _locations_from_block, _server_blocks


def test_server_import_keeps_quoted_location_and_param_values() -> None:
    text = """
    server {
        listen 8080;
        server_name a.example.com;

        location "~^/api/(.*)$" {
            add_header X-Quote "a b";
            if ("$request_method" = "POST") {
                return 405;
            }
        }
    }
    """
    block = _server_blocks(text)[0]
    location = _locations_from_block(block)[0]

    assert location["path"] == '"~^/api/(.*)$"'

    params = json.loads(location["location_param_json"])
    by_name = {item["name"]: item for item in params}
    assert by_name["add_header"]["value"] == 'X-Quote "a b"'
    assert 'if ("$request_method" = "POST"' in by_name["__raw__"]["value"]
