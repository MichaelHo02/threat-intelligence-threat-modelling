"""Load JSON-shaped packets at the boundary of the offline typed scorer."""

from collections import Counter

from architecture_typed_score import fact_key, score_packet


RECOVERABILITY = ("recoverable", "unrecoverable", "unknown")


def score_document(output, *, gold_rows, span_ids, aliases, adjudication):
    """Score a decoded model envelope and a trusted, independently loaded gold list.

    A gold configuration error aborts scoring. A prediction shape error is
    counted as an invalid packet and still contributes recoverable omissions.
    """
    gold = {}
    statuses = Counter()
    for row in gold_rows:
        status = row.get("recoverability")
        if status not in RECOVERABILITY:
            raise ValueError(f"Unrecognized gold recoverability: {status!r}")
        # Gold supplies canonical IDs. The dev alias map applies to predictions.
        key = fact_key(row.get("kind"), row.get("subject"), row.get("object"), aliases={})
        if key in gold:
            raise ValueError(f"Duplicate canonical gold fact: {key!r}")
        gold[key] = status == "recoverable"
        statuses[status] += 1

    if not isinstance(output, dict):
        facts, output_status = None, "invalid_envelope"
    elif "facts" not in output:
        facts, output_status = None, "missing_facts"
    else:
        facts, output_status = output["facts"], None

    scores = score_packet(
        facts, gold=gold, span_ids=span_ids, aliases=aliases, adjudication=adjudication,
    )
    if output_status is None:
        if scores["invalid_packet"]:
            output_status = "invalid_facts"
        elif facts:
            output_status = "valid"
        else:
            output_status = "empty"
    return {
        **scores,
        "output_status": output_status,
        "gold_recoverability": {status: statuses[status] for status in RECOVERABILITY},
    }
