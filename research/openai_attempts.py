"""Append-only SDK attempt events; a start without an outcome means usage unknown."""
import json
import os
from uuid import uuid4


def append_event(path, event):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def recorded_call(path, arm, stage, send):
    identity = {"attempt_id": uuid4().hex, "arm": arm, "stage": stage}
    append_event(path, {**identity, "outcome": "started"})
    try:
        response = send()
    except Exception as exc:
        append_event(path, {**identity, "outcome": "transport_error", "error_type": type(exc).__name__})
        raise
    append_event(path, {**identity, "outcome": "response", "request_id": response._request_id})
    return identity, response
