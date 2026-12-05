"""Run the frozen held-out comparisons sequentially using one native AEVS checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys

REVISION = "9c4a5b18eb48e1b7ad8fcd6956fcf95c73b527a7"
FIRST_RUN = "7d7f1239-7d5e-4a25-aec7-74e64ea2cb25"
RAISED_CAP_RUN = "8d9cf928-67af-43fc-aff0-dc953a017961"


def recovery_cases(registry):
    root = Path.home() / ".local/share/openresearch/local-runs" / FIRST_RUN / "repo/aevs_native_outputs"
    if json.loads((root / "mbaka-github-v1/paired_scores.json").read_text())["aevs"]["primary"]["output_status"] != "valid":
        raise ValueError("Original development gate did not pass")
    cases = {}
    for name, config in registry.items():
        if config["split"] != "heldout":
            continue
        directory = root / name
        status = json.loads((directory / "paired_scores.json").read_text())["aevs"]["primary"]["output_status"]
        attempts = [json.loads(line) for line in (directory / "attempts.jsonl").read_text().splitlines()]
        timed_out = [a for a in attempts if a.get("error_type") == "APITimeoutError"
                     and a.get("outcome") == "transport_error" and a.get("arm") == "aevs"]
        if timed_out and status == "invalid_envelope":
            failure, = timed_out
            cases[name] = RAISED_CAP_RUN if failure["stage"] == "anchor" else FIRST_RUN
    return cases


def main():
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
    worker = Path(__file__).with_name("aevs_openai_worker.py").resolve()
    registry = json.loads((worker.parent / "pilot/paired_packets.json").read_text())
    documents = recovery_cases(registry)
    private = Path.home() / ".local/share/openresearch/private-packets/eb43131f-9af8-4d3a-8df1-b62d477ab209"
    failures = []
    for index, document in enumerate(documents, 1):
        directory = output / document
        directory.mkdir(mode=0o700)
        env = dict(os.environ, ARCHITECTURE_PACKET=document, ARCHITECTURE_ANCHOR_SOURCE=documents[document])
        env.setdefault("ARCHITECTURE_PRIVATE_INPUT_DIR", str(private))
        result = subprocess.run([python, "-u", worker, source, directory], env=env)
        if result.returncode:
            failures.append(document)
        print("::orx::", json.dumps({"phase": "bundle", "step": index, "of": len(documents),
                                     "unit": "systems", "m": {"systems_finished": index}}), flush=True)
    if failures:
        raise RuntimeError(f"Incomplete paired comparisons: {', '.join(failures)}")
