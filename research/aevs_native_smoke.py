"""Run the frozen held-out comparisons sequentially using one native AEVS checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys

REVISION = "9c4a5b18eb48e1b7ad8fcd6956fcf95c73b527a7"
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
    documents = ["mbaka-github-v1"] + [name for name, record in registry.items() if record["split"] == "heldout"]
    private = Path.home() / ".local/share/openresearch/private-packets/eb43131f-9af8-4d3a-8df1-b62d477ab209"
    failures = []
    for index, document in enumerate(documents, 1):
        directory = output / document
        directory.mkdir(mode=0o700)
        env = dict(os.environ, ARCHITECTURE_PACKET=document)
        env.setdefault("ARCHITECTURE_PRIVATE_INPUT_DIR", str(private))
        result = subprocess.run([python, "-u", worker, source, directory], env=env)
        if document == "mbaka-github-v1":
            if result.returncode:
                raise RuntimeError("Mbaka development execution failed")
            scores = json.loads((directory / "paired_scores.json").read_text())
            if scores["aevs"]["primary"]["output_status"] != "valid":
                raise RuntimeError("Mbaka did not produce a valid nonempty packet; held-out calls withheld")
        if result.returncode:
            failures.append(document)
        print("::orx::", json.dumps({"phase": "bundle", "step": index, "of": len(documents),
                                     "unit": "systems", "m": {"systems_finished": index}}), flush=True)
    if failures:
        raise RuntimeError(f"Incomplete paired comparisons: {', '.join(failures)}")
