"""Local scorer for paired outputs against precommitted document references."""
from collections import Counter
import hashlib
import json
from pathlib import Path

from architecture_adjudication import make_review_batch
from architecture_packet_contract import score_document
from architecture_typed_score import KINDS, fact_key, metrics, relationship_micro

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

def summarize_reviewed_cohort(saved_outputs, reviews, packets, registry):
    """Reproduce frozen scores, join blinded verdicts, and pool by system."""
    from architecture_public_input import load_public_packet

    systems = {}
    review_hashes = {}
    for document, config in registry.items():
        if config["split"] != "heldout":
            continue
        folder = saved_outputs / document
        original = json.loads((folder / "paired_scores.json").read_bytes())
        spans = load_public_packet(document, folder=packets, span_sha256=config["span_sha256"],
                                   packet_file_sha256=config["packet_file_sha256"])
        span_ids = {row["id"] for row in spans}
        aliases, refs = frozen_references(document, config)
        gold = refs["primary"]["facts"]
        reference = {key(row, {}) for row in gold}
        envelopes, extras = {}, {}
        for arm in ("direct", "aevs"):
            envelopes[arm] = json.loads((folder / f"{arm}_facts.json").read_bytes())
            rows = (envelopes[arm] or {}).get("facts", [])
            extras[arm] = {key(row, aliases) for row in rows} - reference
        batch = make_review_batch({document: extras})
        raw = (reviews / f"{document}-verdicts.json").read_bytes()
        review_hashes[document] = hashlib.sha256(raw).hexdigest()
        decisions = json.loads(raw)
        if (batch.queue != json.loads((folder / "blind_extra_queue.json").read_bytes())
                or decisions.keys() != batch.attribution.keys()):
            raise ValueError(f"Review queue or coverage mismatch for {document}")
        for row in decisions.values():
            if not row["reason"].strip() or not row["evidence_ids"] or set(row["evidence_ids"]) - span_ids:
                raise ValueError(f"Missing review rationale or invalid evidence in {document}")
        verdicts = {identifier: row["verdict"] for identifier, row in decisions.items()}
        systems[document] = {}
        for arm, envelope in envelopes.items():
            support = batch.verdicts_for_scorer(system=document, arm=arm, verdicts=verdicts)
            score = score_document(envelope, gold_rows=gold, span_ids=span_ids, aliases=aliases, adjudication=support)
            score["relationships"] = relationship_micro([score])
            frozen = dict(original[arm]["primary"])
            if frozen.pop("extra_support")["pending"] != len(support) or any(score[k] != v for k, v in frozen.items()):
                raise ValueError(f"Frozen-score reproduction failed for {document} {arm}")
            score["usage"] = original[arm]["usage"]
            systems[document][arm] = score

    pooled = {}
    for arm in ("direct", "aevs"):
        scores = [arms[arm] for arms in systems.values()]
        if not scores:
            raise ValueError("No held-out systems selected")
        counts = Counter()
        usage = Counter()
        for score in scores:
            counts.update(score["extra_support"])
            usage.update(score["usage"])
        all_extras = sum(counts.values())
        pooled[arm] = {
            "relationships": relationship_micro(scores),
            "by_kind": {kind: metrics(*(sum(s["by_kind"][kind][k] for s in scores)
                                        for k in ("tp", "fp", "fn"))) for kind in KINDS},
            "leave_one_system_out": {omit: relationship_micro([arms[arm] for d, arms in systems.items() if d != omit])
                                     for omit in systems},
            "invalid_packets": sum(s["invalid_packet"] for s in scores),
            "extra_support": dict(counts),
            "unsupported_fraction_of_extras": counts["unsupported"] / all_extras if all_extras else None,
            "usage": dict(usage),
        }
    return {"systems": systems, "pooled": pooled, "review_sha256": review_hashes}
