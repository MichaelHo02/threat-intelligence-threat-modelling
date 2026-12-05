"""Score one frozen extraction response against the pilot's packet and labels.

Usage: python3 research/architecture_pilot_score.py PACKET LABELS RESPONSE
PACKET is scorer-only JSON (e.g. dev-lantern-full.json). RESPONSE contains
the model's decoded {"claims": [...]} object. Write stdout to a score file.
"""

import argparse
import hashlib
import json
from pathlib import Path

from architecture_eval import evaluate


def read_frozen_json(path):
    content = path.read_bytes()
    return json.loads(content), hashlib.sha256(content).hexdigest()


def score_response(packet_path, labels_path, response_path):
    fixture, _, condition = packet_path.stem.rpartition("-")
    if not fixture or condition not in {"full", "reduced"}:
        raise ValueError("Packet filename must end in -full.json or -reduced.json")

    packet, packet_hash = read_frozen_json(packet_path)
    labels, labels_hash = read_frozen_json(labels_path)
    response, response_hash = read_frozen_json(response_path)
    claims = response["claims"]
    if not isinstance(claims, list):
        raise ValueError("Response claims must be a JSON array")
    for index, claim in enumerate(claims, 1):
        fact = claim.get("fact") if isinstance(claim, dict) else None
        if not isinstance(fact, list) or len(fact) != 3 or not all(
            isinstance(part, str) and part.strip() for part in fact
        ):
            raise ValueError(f"Claim {index} requires exactly three nonempty fact strings")
        citation = claim.get("citation")
        if citation is not None and not isinstance(citation, str):
            raise ValueError(f"Claim {index} citation must be a string or null")

    scores = evaluate({
        "claims": claims,
        "evidence": packet["evidence"],
        "reference": labels["labels"][fixture]["reference"],
    })
    return {
        "fixture": fixture,
        "condition": condition,
        "sha256": {"packet": packet_hash, "labels": labels_hash, "response": response_hash},
        "scores": scores,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("response", type=Path)
    args = parser.parse_args()
    print(json.dumps(score_response(args.packet, args.labels, args.response), indent=2))


if __name__ == "__main__":
    main()
