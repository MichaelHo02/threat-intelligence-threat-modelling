"""Compare exact scoring with a post hoc canonical-relation sensitivity map."""

import hashlib
import json
from pathlib import Path

from architecture_eval import evaluate


ROOT = Path(__file__).resolve().parent
PACKETS = ROOT / "pilot" / "packets"
LABELS = json.loads((ROOT / "pilot" / "independent_reference_labels.json").read_text())
OUTPUTS = ROOT / "pilot" / "model_outputs" / "qwen-field-adapter-run"
NAMES = ["dev-lantern-full", "heldout-mosaic-full", "heldout-mosaic-reduced",
         "heldout-tide-full", "heldout-tide-reduced"]
ALIASES = {
    "belongs to": "located in",
    "runs inside": "located in",
    "operates in": "located in",
    "holds": "stores",
}


def normalized_claims(model_output):
    claims = []
    for index, row in enumerate(model_output.get("claims", []), 1):
        if not isinstance(row, dict):
            raise ValueError(f"Claim {index} is not an object")
        fact = row.get("fact")
        if fact is None:
            fact = [row.get("subject"), row.get("relation"), row.get("object")]
        if not isinstance(fact, list) or len(fact) != 3 or not all(
            isinstance(part, str) and part.strip() for part in fact
        ):
            raise ValueError(f"Claim {index} has no valid three-string fact")
        claims.append({"fact": list(fact), "citation": row.get("citation")})
    return claims


def aggregate(results, variant):
    names = ("raw", "verified", "evidence_only")
    counts = {}
    for name in names:
        keys = ("correct", "incorrect", "omitted", "reference_total",
                "visible_correct", "visible_reference_total")
        sums = {key: sum(result[variant][name][key] for result in results)
                for key in keys}
        sums["full_reference_coverage"] = sums["correct"] / sums["reference_total"]
        sums["visible_evidence_coverage"] = (
            sums["visible_correct"] / sums["visible_reference_total"]
        )
        counts[name] = sums
    citation_keys = ("matched", "missing", "unknown", "mismatched", "wrong", "total_claim_rows")
    counts["citations"] = {
        key: sum(result[variant]["citations"][key] for result in results)
        for key in citation_keys
    }
    pair_keys = ("incorrect_removed", "correct_removed", "visible_correct_removed",
                 "hidden_correct_removed")
    counts["paired"] = {
        key: sum(result[variant]["paired"][key] for result in results)
        for key in pair_keys
    }
    return counts


def main():
    per_packet = []
    print('::orx:: {"phase":"audit","step":0,"of":1,"unit":"packet_set"}')
    for name in NAMES:
        packet = json.loads((PACKETS / (name + ".json")).read_text())
        model_path = OUTPUTS / (name + ".json")
        raw_output = json.loads(model_path.read_text())
        claims = normalized_claims(raw_output)
        labels = LABELS["labels"][name.rsplit("-", 1)[0]]["reference"]
        case = {"claims": claims, "evidence": packet["evidence"], "reference": labels}
        strict = evaluate(case)
        alias_claims = []
        for claim in claims:
            fact = list(claim["fact"])
            fact[1] = ALIASES.get(fact[1], fact[1])
            alias_claims.append({"fact": fact, "citation": claim.get("citation")})
        alias = evaluate({**case, "claims": alias_claims})
        per_packet.append({
            "packet": name,
            "source_claims_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
            "strict": strict,
            "alias_sensitivity": alias,
        })
    result = {
        "source_run": "ce1a5954-25ab-4d57-a90f-6fbe5afb4baa",
        "protocol": "diagnostic only; relation aliases applied to claims only; subjects, objects and citations unchanged",
        "alias_map": ALIASES,
        "per_packet": per_packet,
        "aggregate_strict": aggregate(per_packet, "strict"),
        "aggregate_alias_sensitivity": aggregate(per_packet, "alias_sensitivity"),
    }
    print(json.dumps(result, indent=2))
    print('::orx:: {"phase":"audit","step":1,"of":1,"unit":"packet_set"}')


if __name__ == "__main__":
    main()
