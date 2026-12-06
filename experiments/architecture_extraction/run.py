import argparse
import hashlib
import json
import os
from functools import partial
from statistics import mean
from pathlib import Path

import yaml
from agents import MaxTurnsExceeded, ModelBehaviorError, OpenAIProvider, RunConfig
from openai import APIConnectionError

from .extraction import aevs, direct, run_agent
from .schema import Architecture
from .score import score, summarize


ROOT = Path(__file__).resolve().parent
DEFAULT_INPUTS = ROOT / "data" / "inputs"
METHODS = {
    "direct": direct,
    "aevs": partial(aevs, guided=False),
    "aevs_stride": partial(aevs, guided=True),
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


def checkpointed_stage(model, run_config, identity, directories, label, name, schema, instructions,
                       payload, *, validate=None):
    query = {"instruction": instructions, "payload": payload, "schema": schema.model_json_schema()}
    signature = hashlib.sha256(json.dumps(query, sort_keys=True).encode()).hexdigest()
    key = {**identity, "request_sha256": signature}
    for directory in directories:
        path = directory / f"{name}.json"
        if not path.is_file():
            continue
        cached = json.loads(path.read_text())
        if cached["identity"] == key:
            result = schema.model_validate(cached["output"])
            if validate is not None:
                validate(result)
            print(f"{label} {name}: resumed", flush=True)
            return result
    result = run_agent(model, run_config, schema, instructions, payload,
                       label=f"{label} {name}", validate=validate)
    save(directories[0] / f"{name}.json", {"identity": key, "output": result.model_dump()})
    return result


def report(rows):
    results = {}
    for cohort in ("all", "architecture", "sebs-flow"):
        selected = [row for row in rows if cohort == "all" or row["cohort"] == cohort]
        methods = {}
        paired_flows = {}
        for method in METHODS:
            attempts = [row for row in selected if row["method"] == method]
            valid = [row for row in attempts if row["scores"] is not None]
            paired_flows[method] = {
                row["case"]: row["scores"]["data_flows"]["f1"]
                for row in valid
                if row["scores"]["data_flows"] is not None and row["scores"]["data_flows"]["f1"] is not None
            }
            methods[method] = {
                "expected": len(attempts),
                "valid": len(valid),
                "failed": sum(row["status"] == "failed" for row in attempts),
                "missing": sum(row["status"] == "missing" for row in attempts),
                "metrics": summarize([row["scores"] for row in valid]),
            }
        changes = {}
        for before, after in (("direct", "aevs"), ("aevs", "aevs_stride")):
            baseline, variant = paired_flows[before], paired_flows[after]
            matched = sorted(baseline.keys() & variant.keys())
            changes[f"{after}-minus-{before}"] = {
                "f1_change": mean(variant[case] - baseline[case] for case in matched) if matched else None,
                "paired_cases": len(matched),
            }
        results[cohort] = {
            "methods": methods,
            "complete": all(row["status"] == "ok" for row in selected),
            "paired_data_flow_f1_change": changes,
        }
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", type=Path, default=os.getenv("ARCHITECTURE_INPUT_DIR") or DEFAULT_INPUTS)
    parser.add_argument("--output", type=Path, default=Path("architecture-results"))
    parser.add_argument("--resume-from", type=Path, action="append", default=[])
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
    run_config = RunConfig(model_provider=OpenAIProvider(use_responses=False), tracing_disabled=True)
    rows = []
    print('::orx:: {"phase":"extract","step":0,"of":60}', flush=True)
    for case, spans, gold in frozen:
        for method, extract in METHODS.items():
            identity = {
                "model": model, "method": method,
                "input_sha256": case["input_sha256"], "config_sha256": config_sha,
            }
            relative = Path(case["id"]) / f"{method}.json"
            path = args.output / "predictions" / relative
            saved = json.loads(path.read_text()) if path.exists() else {}
            cached = saved if saved.get("identity") == identity else {}
            if not cached or (cached["status"] != "ok" and not args.score_only):
                for source in args.resume_from:
                    previous = source / "predictions" / relative
                    if not previous.is_file():
                        continue
                    record = json.loads(previous.read_text())
                    if record.get("identity") == identity and record["status"] == "ok":
                        cached = {**record, "reused_from": str(source.resolve())}
                        save(path, cached)
                        break
                else:
                    if args.score_only:
                        cached = {"status": "missing"}
                    else:
                        stage = partial(
                            checkpointed_stage, model, run_config, identity,
                            [root / "stages" / case["id"] / method for root in (args.output, *args.resume_from)],
                            f"{case['id']} {method}",
                        )
                        try:
                            architecture = extract(stage, spans)
                            cached = {"status": "ok", "prediction": architecture.model_dump()}
                        except (APIConnectionError, MaxTurnsExceeded, ModelBehaviorError, ValueError) as error:
                            cached = {"status": "failed", "error": str(error)}
                        cached["identity"] = identity
                        save(path, cached)
            scores = (
                score(Architecture.model_validate(cached["prediction"]), gold)
                if cached["status"] == "ok" else None
            )
            rows.append({
                "case": case["id"], "method": method, "cohort": case["cohort"],
                "status": cached["status"], "reused_from": cached.get("reused_from"),
                "error": cached.get("error"), "scores": scores,
            })
            f1 = scores["data_flows"]["f1"] if scores and scores["data_flows"] else None
            print(f'{case["id"]} {method}: {cached["status"]}, data-flow F1={f1}', flush=True)
            print("::orx:: " + json.dumps({"phase": "extract", "step": len(rows), "of": 60}), flush=True)
    print('::orx:: {"phase":"score","step":0,"of":1}', flush=True)
    result = report(rows)
    save(args.output / "scores.json", rows)
    save(args.output / "summary.json", result)
    metrics = {}
    if result["all"]["complete"]:
        metrics = {
            f"{name}_data_flow_f1": record["metrics"]["data_flows"]["f1"]
            for name, record in result["all"]["methods"].items()
            if record["metrics"]["data_flows"]["f1"] is not None
        }
    print("::orx:: " + json.dumps({"phase": "score", "step": 1, "of": 1, "m": metrics}), flush=True)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
