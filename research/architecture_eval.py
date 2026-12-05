"""Score cited architecture claims against a separately labelled reference.

Usage: python3 research/architecture_eval.py CASE.json
A claim has a fact (three strings: subject, relation, object) and a citation.
A case contains raw claims, visible evidence with id and fact fields, and
reference facts independently labelled from the original documentation.
"""

import argparse
import json
from pathlib import Path


def evaluate(case):
    evidence = {card["id"]: tuple(card["fact"]) for card in case["evidence"]}
    if len(evidence) != len(case["evidence"]):
        raise ValueError("Evidence IDs must be unique within the packet")

    reference = {tuple(fact) for fact in case["reference"]}
    raw = {tuple(claim["fact"]) for claim in case["claims"]}
    verified = {
        tuple(claim["fact"])
        for claim in case["claims"]
        if evidence.get(claim["citation"]) == tuple(claim["fact"])
    }
    evidence_only = set(evidence.values())

    return {
        name: {
            "correct": len(facts & reference),
            "incorrect": len(facts - reference),
            "omitted": len(reference - facts),
            "reference_total": len(reference),
        }
        for name, facts in (
            ("raw", raw),
            ("verified", verified),
            ("evidence_only", evidence_only),
        )
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    args = parser.parse_args()
    case = json.loads(args.case.read_text(encoding="utf-8"))
    print(json.dumps(evaluate(case), indent=2))


if __name__ == "__main__":
    main()
