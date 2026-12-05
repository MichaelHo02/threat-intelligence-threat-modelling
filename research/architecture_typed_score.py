"""Offline scoring for the proposed architecture packet contract.

Facts use kind, subject and, for binary facts, object. Predictions also carry
evidence_ids. Gold recoverability and blind support judgments stay scorer-side.
Only flow and membership enter directed relationship micro-F1.
"""

from collections import Counter


KINDS = ("asset", "boundary", "membership", "flow")
RELATIONSHIPS = ("membership", "flow")
SUPPORT = ("supported", "unsupported", "contradicted", "unknown", "pending")


def fact_key(kind, subject, object_=None, *, aliases):
    if kind not in KINDS or not isinstance(subject, str) or not subject.strip():
        raise ValueError("A fact requires a recognized kind and a named subject")
    subject = aliases.get(subject, subject)
    if kind == "asset" and object_ is None:
        return kind, subject
    if kind == "asset" or not isinstance(object_, str) or not object_.strip():
        raise ValueError("Only binary facts take an object, and it must be named")
    object_ = aliases.get(object_, object_)
    if kind == "boundary":
        subject, object_ = sorted((subject, object_))
    return kind, subject, object_


def metrics(tp, fp, fn):
    predictions = tp + fp
    reference = tp + fn
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "precision": tp / predictions if predictions else None,
        "recall": tp / reference if reference else None,
        "f1": 2 * tp / (predictions + reference) if predictions + reference else None,
    }


def score_packet(prediction, *, gold, span_ids, aliases, adjudication):
    """Score one system against frozen gold and independent support judgments.

    Adjudication maps canonical extra keys to prose-support judgments. A
    supported extra remains an exact-match FP against frozen gold and appears
    separately in the support counts. Missing or unknown citations do not, on
    their own, decide if a claim is recoverable or supported by the document.
    """
    eligible = {key for key, recoverable in gold.items() if recoverable}
    excluded = gold.keys() - eligible
    predicted = set()
    citation_counts = Counter()
    invalid = False
    try:
        if not isinstance(prediction, list):
            raise ValueError("Output must contain a list of facts")
        for row in prediction:
            if not isinstance(row, dict):
                raise ValueError("A fact must be a JSON object")
            key = fact_key(row.get("kind"), row.get("subject"), row.get("object"), aliases=aliases)
            cites = row.get("evidence_ids", [])
            if not isinstance(cites, list) or not all(isinstance(cite, str) for cite in cites):
                raise ValueError("Evidence IDs must be strings in an array")
            predicted.add(key)
            if not cites:
                citation_counts["missing"] += 1
            elif set(cites) - span_ids:
                citation_counts["unknown_id"] += 1
            else:
                citation_counts["known_ids"] += 1
    except ValueError:
        invalid = True
        predicted.clear()
        citation_counts.clear()

    tp, fp, fn = predicted & eligible, predicted - gold.keys(), eligible - predicted
    by_kind = {
        kind: metrics(*(sum(key[0] == kind for key in keys) for keys in (tp, fp, fn)))
        for kind in KINDS
    }
    extra_support = Counter(adjudication.get(key, "pending") for key in fp)
    if extra_support.keys() - set(SUPPORT):
        raise ValueError("Unrecognized blind adjudication verdict")
    return {
        "by_kind": by_kind,
        "invalid_packet": invalid,
        "citation_rows": {k: citation_counts[k] for k in ("missing", "unknown_id", "known_ids")},
        "extra_support": {verdict: extra_support[verdict] for verdict in SUPPORT},
        "nonrecoverable_gold": len(excluded),
        "predicted_nonrecoverable_gold": len(predicted & excluded),
    }


def relationship_micro(system_scores):
    counts = [row["by_kind"][kind] for row in system_scores for kind in RELATIONSHIPS]
    return metrics(*(sum(row[key] for row in counts) for key in ("tp", "fp", "fn")))
