"""Local scorer for paired outputs against precommitted document references."""
import hashlib
import json
from pathlib import Path

from architecture_adjudication import make_review_batch
from architecture_packet_contract import score_document
from architecture_typed_score import fact_key, relationship_micro

GOLD = Path(__file__).parent / "pilot/scorer_gold"


def frozen_references(document, config):
    digests = config["scorer_sha256"]
    if not {"aliases", "primary"} <= digests.keys():
        raise ValueError("Missing frozen aliases or primary reference")
    files = {}
    for view, digest in digests.items():
        path = GOLD / f"{document}-{config['split']}-{view}.json"
        if view == "aliases" and "prediction_alias_file" in config:
            path = GOLD / config["prediction_alias_file"]
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Frozen scorer artifact changed: {path.name}")
        files[view] = json.loads(data)
    aliases = files.pop("aliases")
    for reference in files.values():
        if (reference["document_id"] != document or reference["split"] != config["split"]
                or reference["span_sha256"] != config["span_sha256"]):
            raise ValueError("Reference identifies another document, split or span digest")
    return aliases, files


def key(row, aliases):
    return fact_key(row["kind"], row["subject"], row.get("object"), aliases=aliases)


def score_outputs(arms, span_ids, document, frozen, output):
    aliases, references = frozen
    results = {arm: {} for arm in arms}
    extras = {}
    for view, reference in references.items():
        gold = reference["facts"]
        frozen_keys = {key(row, {}) for row in gold}
        for arm, envelope in arms.items():
            report = score_document(envelope, gold_rows=gold, span_ids=span_ids, aliases=aliases, adjudication={})
            report["relationships"] = relationship_micro([report])
            results[arm][view] = report
            if view == "primary":
                predicted = [] if envelope is None else envelope["facts"]
                extras[arm] = {key(row, aliases) for row in predicted} - frozen_keys
    batch = make_review_batch({document:extras})
    (output / "blind_extra_queue.json").write_text(json.dumps(batch.queue, indent=2))
    return results
