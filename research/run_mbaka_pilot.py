"""Run the frozen architecture extraction cohort with direct OpenAI extraction and native AEVS."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from architecture_public_input import load_frozen_packet
from mbaka_dev_score import frozen_references

REVISION = "9c4a5b18eb48e1b7ad8fcd6956fcf95c73b527a7"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", choices=("dev", "heldout", "expansion-1"), default="dev")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--case", action="append", help="Run a specific registry ID (repeatable)")
    selection.add_argument("--all-cases", action="store_true", help="Run all scored systems")
    selection.add_argument("--bundled", action="store_true", help="Run scored cases included in this checkout")
    parser.add_argument("--native-grounding", action="store_true",
                        help="Use constrained extraction and let native AEVS ground the output")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    registry = json.loads((root / "pilot/paired_packets.json").read_text())
    documents = [
        name for name, record in registry.items()
        if record.get("cohort", record["split"]) == args.cohort
    ]
    if args.case:
        documents = list(dict.fromkeys(args.case))
        unknown = sorted(set(documents) - registry.keys())
        if unknown:
            parser.error(f"Unknown case IDs: {', '.join(unknown)}")
    if args.all_cases:
        documents = [name for name, record in registry.items() if record["split"] == "heldout"]
    if args.bundled:
        documents = [
            name for name, record in registry.items()
            if record["split"] == "heldout" and (root / f"pilot/model_inputs/{name}.json").is_file()
        ]
    if args.native_grounding and "mbaka-github-v1" not in documents:
        documents.insert(0, "mbaka-github-v1")
    for document in documents:
        load_frozen_packet(document, registry[document])
        frozen_references(document, registry[document])
    if not os.environ.get("OPENAI_API_KEY"):
        raise RuntimeError("OpenAI credential unavailable in tracked environment")

    output = Path("aevs_native_outputs").resolve()
    output.mkdir()
    source = output / "AEVS"
    python = output / "env/bin/python"
    print('::orx:: {"phase":"setup","step":0,"of":1,"unit":"environment"}')
    subprocess.run(["git", "clone", "-q", "https://github.com/yyz-nbt/AEVS.git", source], check=True)
    subprocess.run(["git", "-C", source, "checkout", "--detach", REVISION], check=True)
    subprocess.run([sys.executable, "-m", "venv", python.parents[1]], check=True)
    subprocess.run([python, "-m", "pip", "install", "-q", "openai==1.109.1", "requests==2.32.5", "tqdm==4.67.1"], check=True)
    worker = root / "aevs_openai_worker.py"
    failures = []
    for document in documents:
        destination = output / document
        destination.mkdir(mode=0o700)
        environment = dict(os.environ, ARCHITECTURE_PACKET=document)
        env_flag = "1" if args.native_grounding else "0"
        environment["ARCHITECTURE_NATIVE_GROUNDING"] = env_flag
        result = subprocess.run([python, "-u", worker, source, destination], env=environment)
        if args.native_grounding and document == "mbaka-github-v1":
            if result.returncode:
                raise RuntimeError("Mbaka development execution failed")
            scores = json.loads((destination / "paired_scores.json").read_text())
            if scores["aevs"]["primary"]["output_status"] != "valid":
                raise RuntimeError("Mbaka did not produce a valid nonempty AEVS packet")
        if result.returncode:
            failures.append(document)
    if failures:
        raise RuntimeError(f"Incomplete paired comparisons: {', '.join(failures)}")


if __name__ == "__main__":
    main()
