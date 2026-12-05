"""Score cited architecture claims against a separately labelled reference.

Usage: python3 research/architecture_eval.py CASE.json
A claim has a fact (three strings: subject, relation, object) and a citation.
A case contains raw claims, visible evidence cards with id and fact fields,
and frozen reference facts independently labelled from the original prose.
All three methods use the same reference. Fact counts use distinct triples,
while citation counts use claim rows so repeated claims cannot hide bad cites.
Boundary endpoints are sorted for reference scoring. Citations still require
an exact match to the evidence card as written.
"""

import argparse
import json
from pathlib import Path


def evaluate(case):
    evidence = {card["id"]: tuple(card["fact"]) for card in case["evidence"]}
    if len(evidence) != len(case["evidence"]):
        raise ValueError("Evidence IDs must be unique within the packet")

    reference = {reference_key(fact) for fact in case["reference"]}
    if len(reference) != len(case["reference"]):
        raise ValueError("Frozen reference must contain distinct facts")

    raw = set()
    verified = set()
    citations = {"matched": 0, "missing": 0, "unknown": 0, "mismatched": 0}
    for claim in case["claims"]:
        fact = tuple(claim["fact"])
        key = reference_key(fact)
        citation = claim.get("citation")
        raw.add(key)
        if citation is None or citation == "":
            citations["missing"] += 1
        elif citation not in evidence:
            citations["unknown"] += 1
        elif evidence[citation] != fact:
            citations["mismatched"] += 1
        else:
            citations["matched"] += 1
            verified.add(key)

    evidence_only = {reference_key(fact) for fact in evidence.values()}
    visible_reference = reference & evidence_only
    removed = raw - verified

    scores = {
        name: {
            "correct": len(facts & reference),
            "incorrect": len(facts - reference),
            "omitted": len(reference - facts),
            "reference_total": len(reference),
            "full_reference_coverage": coverage(facts, reference),
            "visible_correct": len(facts & visible_reference),
            "visible_reference_total": len(visible_reference),
            "visible_evidence_coverage": coverage(facts, visible_reference),
        }
        for name, facts in (
            ("raw", raw),
            ("verified", verified),
            ("evidence_only", evidence_only),
        )
    }
    scores["citations"] = {
        **citations,
        "wrong": citations["unknown"] + citations["mismatched"],
        "total_claim_rows": len(case["claims"]),
    }
    scores["paired"] = {
        "incorrect_removed": len(removed - reference),
        "correct_removed": len(removed & reference),
        "visible_correct_removed": len(removed & visible_reference),
        "hidden_correct_removed": len((removed & reference) - visible_reference),
    }
    return scores


def reference_key(fact):
    subject, relation, object_ = fact
    if relation == "separated from":
        subject, object_ = sorted((subject, object_))
    return subject, relation, object_


def coverage(facts, denominator):
    if not denominator:
        return None
    return len(facts & denominator) / len(denominator)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    args = parser.parse_args()
    case = json.loads(args.case.read_text(encoding="utf-8"))
    print(json.dumps(evaluate(case), indent=2))


if __name__ == "__main__":
    main()
