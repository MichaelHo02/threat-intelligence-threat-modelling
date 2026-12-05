"""Audit full and reduced packet denominators without double-counting copies."""

import json
from pathlib import Path

from architecture_eval import evaluate


ROOT = Path(__file__).resolve().parent
PACKETS = ROOT / "pilot" / "packets"
LABELS = json.loads((ROOT / "pilot" / "independent_reference_labels.json").read_text())
OUTPUTS = ROOT / "pilot" / "model_outputs" / "qwen-field-adapter-run"
FULL = ["dev-lantern-full", "heldout-mosaic-full", "heldout-tide-full"]
REDUCED = ["heldout-mosaic-reduced", "heldout-tide-reduced"]


def canonical_claims(model_output):
    result = []
    for index, row in enumerate(model_output.get("claims", []), 1):
        fact = row.get("fact")
        if fact is None:
            fact = [row.get("subject"), row.get("relation"), row.get("object")]
        if not isinstance(fact, list) or len(fact) != 3 or not all(
            isinstance(part, str) and part.strip() for part in fact
        ):
            raise ValueError(f"Claim {index} has no valid triple")
        result.append({"fact": fact, "citation": row.get("citation")})
    return result


def aggregate(rows):
    names = ("raw", "verified", "evidence_only")
    output = {}
    for name in names:
        keys = ("correct", "incorrect", "omitted", "reference_total",
                "visible_correct", "visible_reference_total")
        counts = {key: sum(row[name][key] for row in rows) for key in keys}
        counts["full_reference_coverage"] = counts["correct"] / counts["reference_total"]
        counts["visible_evidence_coverage"] = counts["visible_correct"] / counts["visible_reference_total"]
        output[name] = counts
    for name, keys in {
        "citations": ("matched", "missing", "unknown", "mismatched", "wrong", "total_claim_rows"),
        "paired": ("incorrect_removed", "correct_removed", "visible_correct_removed", "hidden_correct_removed"),
    }.items():
        output[name] = {key: sum(row[name][key] for row in rows) for key in keys}
    return output


def score(name):
    packet = json.loads((PACKETS / (name + ".json")).read_text())
    claims = canonical_claims(json.loads((OUTPUTS / (name + ".json")).read_text()))
    fixture = name.rsplit("-", 1)[0]
    reference = LABELS["labels"][fixture]["reference"]
    return evaluate({"claims": claims, "evidence": packet["evidence"], "reference": reference})


def main():
    print('::orx:: {"phase":"audit","step":0,"of":1,"unit":"denominator_set"}')
    full_rows = [score(name) for name in FULL]
    reduced_rows = [score(name) for name in REDUCED]
    result = {
        "source_run": "ce1a5954-25ab-4d57-a90f-6fbe5afb4baa",
        "method": "strict scorer; full packets count each original system once; reduced conditions reported separately",
        "full_once_per_system": aggregate(full_rows),
        "heldout_reduced_conditions": aggregate(reduced_rows),
    }
    print(json.dumps(result, indent=2))
    print("::orx::", json.dumps({"phase": "audit", "step": 1, "of": 1,
          "unit": "denominator_set", "m": {"verified_coverage":
          result["full_once_per_system"]["verified"]["full_reference_coverage"]}}))


if __name__ == "__main__":
    main()
