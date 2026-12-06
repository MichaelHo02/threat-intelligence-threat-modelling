"""Build an inference payload from independently approved public prose spans."""

import hashlib
import json
import os
from pathlib import Path

from architecture_split_freeze import fingerprint


def approved_public_input(spans, *, approved_sha256):
    """Return prose and span IDs after checking an independently pinned digest.

    The approval digest must come from public-source review. A caller must
    obtain it from the frozen allowlist, rather than hashing its request data.
    This gate validates payload identity and shape. Source review establishes
    that the content is public prose and excludes scorer-only material.
    """
    if not isinstance(spans, list) or not spans:
        raise ValueError("Expected a nonempty public prose packet")
    ids = set()
    for span in spans:
        if not isinstance(span, dict) or set(span) != {"id", "text"}:
            raise ValueError("Only span IDs and text may enter the model input")
        if any(not isinstance(value, str) or not value.strip() for value in span.values()):
            raise ValueError("Public span IDs and text must be nonempty strings")
        if span["id"] in ids:
            raise ValueError("Duplicate public span ID")
        ids.add(span["id"])
    if fingerprint(spans) != approved_sha256:
        raise ValueError("Packet differs from the approved public prose")
    return {"evidence": [span.copy() for span in spans]}

def load_public_packet(document, *, folder, span_sha256, packet_file_sha256=None):
    data = (Path(folder) / f"{document}.json").read_bytes()
    if packet_file_sha256 is not None and hashlib.sha256(data).hexdigest() != packet_file_sha256:
        raise ValueError("Local packet file differs from the frozen source manifest")
    packet = json.loads(data)
    if not isinstance(packet, dict) or set(packet) != {"document_id", "spans"} or packet["document_id"] != document:
        raise ValueError("Unexpected input packet")
    return approved_public_input(packet["spans"], approved_sha256=span_sha256)["evidence"]


def load_frozen_packet(document, config):
    """Load bundled prose or an exact frozen copy supplied by the team."""
    folder = Path(__file__).resolve().parent / "pilot/model_inputs"
    if not (folder / f"{document}.json").is_file():
        private = os.environ.get("ARCHITECTURE_PRIVATE_INPUT_DIR")
        if not private:
            raise FileNotFoundError(
                f"{document}: set ARCHITECTURE_PRIVATE_INPUT_DIR to the frozen packet directory"
            )
        folder = Path(private)
    return load_public_packet(
        document, folder=folder, span_sha256=config["span_sha256"],
        packet_file_sha256=config.get("packet_file_sha256"),
    )
