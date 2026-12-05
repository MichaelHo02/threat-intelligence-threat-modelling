"""Preflight source-group isolation and freeze the model-input manifest."""

import hashlib
import json


def fingerprint(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def freeze_split(records):
    """Validate one full packet per system with no groups crossing the split.

    Each record contains system, topology_group, split, condition and spans.
    Group assignments come from source provenance. The prose check only catches
    duplicates with the same text after whitespace normalization.
    """
    systems = set()
    group_split = {}
    prose_split = {}
    manifest = []
    for record in records:
        system = record["system"]
        group = record["topology_group"]
        split = record["split"]
        spans = record["spans"]
        if any(not isinstance(value, str) or not value.strip() for value in (system, group)):
            raise ValueError("Each packet requires a system and topology group")
        if split not in ("dev", "heldout") or record["condition"] != "full":
            raise ValueError("Each packet must be full and assigned to dev or heldout")
        if system in systems:
            raise ValueError(f"Multiple packets for system: {system}")
        systems.add(system)
        if group_split.setdefault(group, split) != split:
            raise ValueError(f"Topology group crosses split: {group}")
        if not isinstance(spans, list) or not spans:
            raise ValueError(f"Missing prose spans: {system}")
        span_ids = set()
        for span in spans:
            if not isinstance(span, dict) or set(span) != {"id", "text"}:
                raise ValueError("Model input spans must contain only id and text")
            if any(not isinstance(value, str) or not value.strip() for value in span.values()):
                raise ValueError("Model input span IDs and text must be nonempty strings")
            if span["id"] in span_ids:
                raise ValueError(f"Duplicate span ID in system: {system}")
            span_ids.add(span["id"])
        prose = " ".join(" ".join(span["text"] for span in spans).split())
        prose_hash = fingerprint(prose)
        if prose_split.setdefault(prose_hash, split) != split:
            raise ValueError("Duplicate normalized prose crosses split")
        manifest.append({"system": system, "topology_group": group, "split": split,
                         "input_sha256": fingerprint(spans)})
    if set(group_split.values()) != {"dev", "heldout"}:
        raise ValueError("Freeze requires at least one group in each split")
    manifest.sort(key=lambda item: item["system"])
    return {"packets": manifest, "input_manifest_sha256": fingerprint(manifest)}
