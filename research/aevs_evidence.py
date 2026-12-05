"""Map native stage-two grounding offsets back to frozen prose span IDs."""


def serialize_spans(spans):
    """Accept spans from a validated manifest. Offsets count Python characters."""
    words = []
    index = []
    start = 0
    for span in spans:
        text = " ".join(span["text"].split())
        words.append(text)
        end = start + len(text)
        index.append((start, end, span["id"]))
        start = end + 1
    return " ".join(words), index


def evidence_ids(triplet, prose, index):
    """Return grounded mentions only. Span overlap alone cannot establish support."""
    ids = set()
    for role in ("subject", "relation", "object"):
        item = triplet.get(role + "_grounding")
        if not isinstance(item, dict) or item.get("is_grounded") is not True:
            continue
        start, end = item.get("char_start"), item.get("char_end")
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(prose):
            continue
        anchor = item.get("anchor_text")
        if not isinstance(anchor, str) or prose[start:end].casefold() != anchor.casefold():
            continue
        for left, right, span_id in index:
            if left <= start and end <= right:
                ids.add(span_id)
                break
    return [span_id for _, _, span_id in index if span_id in ids]
