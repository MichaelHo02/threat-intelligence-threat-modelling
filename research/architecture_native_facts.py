"""Convert native schema triples to benchmark facts without inventing endpoints."""
from architecture_typed_score import KINDS


def typed_fact(triplet, evidence_ids):
    if not isinstance(triplet, dict):
        raise ValueError("Native triple must be an object")
    if not isinstance(evidence_ids, list) or not all(isinstance(i, str) and i.strip() for i in evidence_ids):
        raise ValueError("Evidence IDs must be a list of nonempty strings")
    subject, kind, target = (triplet.get(key) for key in ("subject", "relation", "object"))
    if kind not in KINDS or not all(isinstance(x, str) and x.strip() for x in (subject, target)):
        raise ValueError("Invalid architecture triple")
    fact = {"kind": kind, "subject": subject, "evidence_ids": list(evidence_ids)}
    if kind == "asset":
        if target != "asset":
            raise ValueError("Unary asset requires the literal object 'asset'")
    else:
        fact["object"] = target
    return fact
