"""Run the upstream AEVS example with the official core-only dependency path."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

REVISION = "9c4a5b18eb48e1b7ad8fcd6956fcf95c73b527a7"
MODEL = "qwen3:4b"
DIGEST = "359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7"


def main():
    output = Path("aevs_native_outputs").resolve()
    output.mkdir()
    source = output / "AEVS"
    python = output / "env/bin/python"
    print('::orx:: {"phase":"setup","step":0,"of":1,"unit":"environment"}')
    subprocess.run(["git", "clone", "-q", "https://github.com/yyz-nbt/AEVS.git", source], check=True)
    subprocess.run(["git", "-C", source, "checkout", "--detach", REVISION], check=True)
    subprocess.run([sys.executable, "-m", "venv", python.parents[1]], check=True)
    subprocess.run([python, "-m", "pip", "install", "-q", "openai==1.109.1", "requests==2.32.5", "tqdm==4.67.1"], check=True)
    host = "127.0.0.1:11484"
    executable = shutil.which("ollama") or "/opt/homebrew/bin/ollama"
    server_env = dict(os.environ, OLLAMA_HOST=host, OLLAMA_NO_CLOUD="1")
    with (output / "ollama.log").open("w") as log:
        server = subprocess.Popen([executable, "serve"], env=server_env, stdout=log, stderr=log)
        try:
            for _ in range(60):
                if server.poll() is not None:
                    raise RuntimeError("Job-owned endpoint exited during startup")
                try:
                    with urlopen(f"http://{host}/api/tags", timeout=2) as response:
                        models = json.load(response)["models"]
                    break
                except URLError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Job-owned endpoint did not become ready")
            if not any(m["name"] == MODEL and m["digest"] == DIGEST for m in models):
                raise RuntimeError("Required local model digest unavailable")
            run_example(output, source, python, host)
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


def run_example(output, source, python, host):
    print("Model:", MODEL, DIGEST, "Deduplication: upstream exact-only fallback")
    print('::orx:: {"phase":"setup","step":1,"of":1,"unit":"environment"}')
    print('::orx:: {"phase":"dev","step":0,"of":1,"unit":"example"}')
    env = dict(os.environ, OPENAI_BASE_URL=f"http://{host}/v1",
               OPENAI_MODEL=MODEL, OPENAI_API_KEY="local-only", NO_PROXY="127.0.0.1",
               no_proxy="127.0.0.1", PYTHONUNBUFFERED="1")
    start = time.monotonic()
    subprocess.run([python, "run.py", "--input", "datasets/example.txt", "--schema",
                    "schemas/example_schema.csv", "--limit", "1", "--output-dir", output / "results"],
                   env=env, cwd=source, check=True)
    for pattern in ("*stage1_anchors.json", "*stage2_extraction.json"):
        record, = (output / "results").rglob(pattern)
        stage, = json.loads(record.read_text())
        if stage.get("success") is not True or stage.get("error"):
            raise RuntimeError(f"{record.name}: {stage.get('error')}")
    prediction, = (output / "results").rglob("*predictions.txt")
    print("Native predictions:", prediction.read_text())
    print("::orx::", json.dumps({"phase": "dev", "step": 1, "of": 1, "unit": "example",
                                 "m": {"seconds": time.monotonic() - start}}))
