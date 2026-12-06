import re
import unicodedata
from statistics import mean


DIMENSIONS = ("data_flows", "assets", "trust_boundaries", "memberships")


def normalize(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.findall(r"[^\W_]+", value))


def score(architecture, gold):
    aliases = {
        normalize(alias): normalize(canonical)
        for alias, canonical in gold.get("aliases", {}).items()
    }

    def canonical(value):
        name = normalize(value)
        return aliases.get(name, name)

    def convert(dimension, rows):
        if dimension == "assets":
            return {canonical(row) for row in rows}
        if dimension == "trust_boundaries":
            return {tuple(sorted(canonical(value) for value in row)) for row in rows}
        return {tuple(canonical(value) for value in row) for row in rows}

    prediction = dict.fromkeys(DIMENSIONS, [])
    payload_pairs = {
        tuple(canonical(value) for value in row[:2])
        for row in gold["data_flows"] or [] if len(row) == 3
    }
    if architecture is not None:
        names = {asset.id: asset.name for asset in architecture.assets}
        prediction["assets"] = list(names.values())
        prediction["trust_boundaries"] = [
            boundary.zones or [boundary.name] for boundary in architecture.trust_boundaries
        ]
        prediction["memberships"] = [(names[m.asset_id], m.zone) for m in architecture.memberships]
        flows = []
        for flow in architecture.data_flows:
            endpoints = (names[flow.source], names[flow.target])
            if tuple(canonical(value) for value in endpoints) in payload_pairs:
                flows.append((*endpoints, flow.data or ""))
            else:
                flows.append(endpoints)
        prediction["data_flows"] = flows

    scores = {}
    for dimension in DIMENSIONS:
        if gold[dimension] is None:
            scores[dimension] = None
            continue
        expected = convert(dimension, gold[dimension])
        returned = convert(dimension, prediction[dimension])
        tp = len(returned & expected)
        fp = len(returned - expected)
        fn = len(expected - returned)
        scores[dimension] = {
            "tp": tp, "fp": fp, "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else (0 if expected else None),
            "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if expected else None,
            "missed": sorted(expected - returned),
            "extra": sorted(returned - expected),
        }
    return scores


def summarize(rows):
    report = {}
    for dimension in DIMENSIONS:
        annotated = [row[dimension] for row in rows if row[dimension] is not None]
        positive = [row for row in annotated if row["f1"] is not None]
        report[dimension] = {
            "annotated_cases": len(annotated),
            "positive_cases": len(positive),
            "false_positives": sum(row["fp"] for row in annotated),
        }
        for metric in ("f1", "precision", "recall"):
            values = [row[metric] for row in positive if row[metric] is not None]
            report[dimension][metric] = mean(values) if values else None
            report[dimension][f"{metric}_cases"] = len(values)
    return report
