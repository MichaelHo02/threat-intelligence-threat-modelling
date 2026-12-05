"""Build an inference payload from independently approved public prose spans."""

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
