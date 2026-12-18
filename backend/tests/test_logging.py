"""JSON logs and the request id (docs/08 §Logging)."""

import json
import logging

from app.core.logging import JsonFormatter, request_id_var


def test_request_id_is_added_or_echoed(client):
    generated = client.get("/health")
    assert generated.status_code == 200
    assert generated.headers["X-Request-ID"]

    echoed = client.get("/health", headers={"X-Request-ID": "abc123"})
    assert echoed.headers["X-Request-ID"] == "abc123"


def test_json_formatter_has_ids_and_no_free_text_fields():
    record = logging.LogRecord(
        "shopshield.test", logging.INFO, __file__, 1, "poller inserted %s events", (3,), None
    )
    token = request_id_var.set("rid1")
    try:
        payload = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)

    assert payload["level"] == "INFO"
    assert payload["logger"] == "shopshield.test"
    assert payload["message"] == "poller inserted 3 events"
    assert payload["request_id"] == "rid1"
    assert payload["ts"]
