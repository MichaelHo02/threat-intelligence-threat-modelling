"""Local scorer for the two precommitted Mbaka development references."""
import json
from pathlib import Path

from architecture_adjudication import make_review_batch
from architecture_packet_contract import score_document
from architecture_typed_score import fact_key, relationship_micro

GOLD = Path(__file__).parent / "pilot/scorer_gold"


def load(name):
    return json.loads((GOLD / f"mbaka-github-v1-dev-{name}.json").read_text())


def key(row, aliases):
    return fact_key(row["kind"], row["subject"], row.get("object"), aliases=aliases)


def score_outputs(arms, span_ids, span_digest, output):
    aliases = load("aliases")
    results = {arm: {} for arm in arms}
    extras = {}
    for view in ("primary", "alternate"):
        reference = load(view)
        if reference["span_sha256"] != span_digest:
            raise ValueError("Input and reference digests differ")
        gold = reference["facts"]
        frozen_keys = {key(row, {}) for row in gold}
        for arm, envelope in arms.items():
            report = score_document(envelope, gold_rows=gold, span_ids=span_ids, aliases=aliases, adjudication={})
            report["relationships"] = relationship_micro([report])
            results[arm][view] = report
            if view == "primary":
                predicted = [] if envelope is None else envelope["facts"]
                extras[arm] = {key(row, aliases) for row in predicted} - frozen_keys
    batch = make_review_batch({"mbaka-github-v1":extras})
    (output / "blind_extra_queue.json").write_text(json.dumps(batch.queue, indent=2))
    return results
