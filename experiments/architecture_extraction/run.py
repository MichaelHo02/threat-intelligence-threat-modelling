import argparse
import hashlib
import json
import os
from pathlib import Path

import yaml
from openai import APIConnectionError, AuthenticationError, ContentFilterFinishReasonError, LengthFinishReasonError, OpenAI, RateLimitError

from .extraction import aevs, direct
from .schema import Architecture
from .score import score, summarize


ROOT = Path(__file__).resolve().parent
DEFAULT_INPUTS = (
    Path.home() / ".local/share/openresearch/private-packets/eb43131f-9af8-4d3a-8df1-b62d477ab209"
)
METHODS = {
    "direct": direct,
    "aevs": lambda client, model, spans: aevs(client, model, spans, guided=False),
    "aevs_stride": lambda client, model, spans: aevs(client, model, spans, guided=True),
}


def verified_json(path, expected_sha):
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != expected_sha:
        raise ValueError(f"Input changed: {path}")
    return json.loads(payload)


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    pending.replace(path)


def report(rows):
    results = {}
    for cohort in ("all", "architecture", "sebs-flow"):
        selected = [row for row in rows if cohort == "all" or row["cohort"] == cohort]
        methods = {}
        for method in METHODS:
            attempts = [row for row in selected if row["method"] == method]
            methods[method] = {
                "failed": sum(row["status"] == "failed" for row in attempts),
                "metrics": summarize([row["scores"] for row in attempts]),
            }
        changes = {}
        for before, after in (("direct", "aevs"), ("aevs", "aevs_stride")):
            baseline, variant = (
                methods[name]["metrics"]["data_flows"]["f1"] for name in (before, after)
            )
            changes[f"{after}-minus-{before}"] = (
                variant - baseline if baseline is not None and variant is not None else None
            )
        results[cohort] = {"methods": methods, "mean_data_flow_f1_change": changes}
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", type=Path, default=os.getenv("ARCHITECTURE_INPUT_DIR") or DEFAULT_INPUTS)
    parser.add_argument("--output", type=Path, default=Path("architecture-results"))
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--score-only", action="store_true")
    args = parser.parse_args()

    print('::orx:: {"phase":"preflight","step":0,"of":1}', flush=True)
    manifest = yaml.safe_load((ROOT / "data/manifest.yaml").read_text())
    cases = manifest["cases"]
    if len(cases) != 20 or len({case["id"] for case in cases}) != 20:
        raise ValueError("Expected the frozen set of 20 unique cases")
    frozen = []
    for case in cases:
        gold = verified_json(ROOT / "data" / case["gold"], case["gold_sha256"])
        packet = verified_json(args.inputs / case["input"], case["input_sha256"])
        if packet["document_id"] != case["id"] or not packet["spans"]:
            raise ValueError(f"Invalid input packet: {case['id']}")
        frozen.append((case, [row["text"] for row in packet["spans"]], gold))
    print(f"Verified {len(frozen)} input/gold pairs.", flush=True)
    print('::orx:: {"phase":"preflight","step":1,"of":1}', flush=True)
    if args.preflight:
        return

    model = manifest["model"]
    code = b"".join(path.read_bytes() for path in sorted(ROOT.glob("*.py")))
    config_sha = hashlib.sha256(code + (ROOT / "requirements.txt").read_bytes()).hexdigest()
    client = None if args.score_only else OpenAI(max_retries=2, timeout=150)
    rows = []
    print('::orx:: {"phase":"extract","step":0,"of":60}', flush=True)
    for case, spans, gold in frozen:
        for method, extract in METHODS.items():
            identity = {"model": model, "input_sha256": case["input_sha256"], "config_sha256": config_sha}
            path = args.output / "predictions" / case["id"] / f"{method}.json"
            cached = json.loads(path.read_text()) if path.exists() else {}
            if cached.get("identity") != identity:
                if args.score_only:
                    raise ValueError(f"Missing compatible output: {path}")
                try:
                    architecture = extract(client, model, spans)
                    cached = {"status": "ok", "prediction": architecture.model_dump()}
                except (AuthenticationError, APIConnectionError, RateLimitError):
                    raise
                except (ValueError, ContentFilterFinishReasonError, LengthFinishReasonError) as error:
                    cached = {"status": "failed", "error": str(error).splitlines()[0]}
                cached["identity"] = identity
                save(path, cached)
            architecture = Architecture.model_validate(cached["prediction"]) if cached["status"] == "ok" else None
            scores = score(architecture, gold)
            rows.append({
                "case": case["id"], "method": method, "cohort": case["cohort"],
                "status": cached["status"], "scores": scores,
            })
            print(f'{case["id"]} {method}: {cached["status"]}, data-flow F1={scores["data_flows"]["f1"]}', flush=True)
            print("::orx:: " + json.dumps({"phase": "extract", "step": len(rows), "of": 60}), flush=True)
    print('::orx:: {"phase":"score","step":0,"of":1}', flush=True)
    result = report(rows)
    save(args.output / "scores.json", rows)
    save(args.output / "summary.json", result)
    metrics = {f"{name}_data_flow_f1": record["metrics"]["data_flows"]["f1"]
               for name, record in result["all"]["methods"].items()}
    print("::orx:: " + json.dumps({"phase": "score", "step": 1, "of": 1, "m": metrics}), flush=True)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
