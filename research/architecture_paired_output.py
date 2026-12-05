"""Adapt direct mention offsets and native stage records without scorer inputs."""
from aevs_evidence import evidence_ids, serialize_spans
from architecture_native_facts import typed_fact

ROLES = ("subject", "relation", "object")


def direct_output(response, spans):
    prose, index = serialize_spans(spans)
    if not isinstance(response, dict) or not isinstance(response.get("triplets"), list):
        raise ValueError("Direct response requires a triplets list")
    facts = []
    for row in response["triplets"]:
        if not isinstance(row, dict) or not isinstance(row.get("mentions", []), list):
            raise ValueError("Direct row requires a list of mentions")
        cited = set()
        for mention in row.get("mentions", []):
            if not isinstance(mention, dict):
                raise ValueError("Direct mention requires an object")
            grounding = {**mention, "is_grounded": True}
            cited.update(evidence_ids({"subject_grounding": grounding}, prose, index))
        facts.append(typed_fact(row, [name for _, _, name in index if name in cited]))
    return {"facts": facts}


def native_output(extraction, verification, spans, *, diagnostics=None):
    prose, index = serialize_spans(spans)
    for stage in (extraction, verification):
        if (not isinstance(stage, dict) or stage.get("success") is not True
                or stage.get("original_text") != prose or not isinstance(stage.get("triplets"), list)):
            raise ValueError("Incomplete native stages or mismatched document")
        if stage.get("error") not in (None, ""):
            raise ValueError("Native stage reports an error")
        if "triplet_count" in stage and (
                type(stage["triplet_count"]) is not int
                or stage["triplet_count"] != len(stage["triplets"])):
            raise ValueError("Native stage triplet_count does not match returned rows")
    origins = {}
    outside_schema = 0
    for row in extraction["triplets"]:
        if not isinstance(row, dict) or not all(isinstance(row.get(role), str) for role in ROLES):
            raise ValueError("Invalid native extraction row")
        key = tuple(row[role] for role in ROLES)
        try:
            typed_fact(row, [])
        except ValueError:
            outside_schema += 1
        # Pinned restoration uses the three strings, common prose and common anchors.
        # Identical triples therefore pass together; upstream dedup keeps the first.
        origins.setdefault(key, row)
    if diagnostics is not None:
        diagnostics.update(candidate_rows=len(extraction["triplets"]),
                           candidate_schema_errors=outside_schema,
                           survivor_rows=len(verification["triplets"]))
    facts = []
    for row in verification["triplets"]:
        typed_fact(row, [])
        origin = origins.get(tuple(row[role] for role in ROLES))
        if origin is None:
            raise ValueError("No matching native extraction row")
        facts.append(typed_fact(row, evidence_ids(origin, prose, index)))
    return {"facts": facts}
