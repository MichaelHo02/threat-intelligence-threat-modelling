"""Run one cold dev gate followed by one pass over four held-out prose packets."""
import http.client
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from architecture_pilot_score import score_response

MODEL = "qwen3:4b"
DIGEST = "359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7"
PILOT = Path(__file__).resolve().parent / "pilot"
OUTPUT = Path("pilot_outputs")
PROMPT = """Extract every explicitly stated architecture fact in the evidence below.
Return JSON with one key, claims, containing a list of objects. Every fact must be an array of exactly three strings: [subject, relation, object]. Use only these exact relation strings: located in, separated from, sends data to, stores, owns, maintains. Do not put verbs or extra words in the relation slot. For a trust boundary, write [zone first mentioned, separated from, other zone]. Each claim also needs citation equal to the supporting excerpt ID. Use lowercase noun phrases without articles. Split conjunctions. Do not infer unstated facts. Never encode a whole sentence as a fact.
Evidence:
"""
PACKETS = ["dev-lantern-full", "heldout-mosaic-full", "heldout-mosaic-reduced",
           "heldout-tide-full", "heldout-tide-reduced"]


def request(path, payload=None):
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=180)
    try:
        conn.request("GET" if payload is None else "POST", path, body=payload,
                     headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        body = response.read()
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {body[:500]!r}")
        return body
    finally:
        conn.close()


def adapt_claim_shape(model_output):
    """Copy field-shaped triples to the scorer schema without editing values."""
    rows = model_output.get("claims")
    if not isinstance(rows, list):
        raise ValueError("Model output claims must be a list")
    claims = []
    field_rows = 0
    malformed = 0
    for row in rows:
        if not isinstance(row, dict):
            malformed += 1
            continue
        if "fact" in row:
            fact = row["fact"]
        elif all(key in row for key in ("subject", "relation", "object")):
            fact = [row["subject"], row["relation"], row["object"]]
            field_rows += 1
        else:
            malformed += 1
            continue
        if not isinstance(fact, list) or len(fact) != 3 or not all(
            isinstance(value, str) and value.strip() for value in fact
        ):
            malformed += 1
            continue
        claims.append({"fact": fact, "citation": row.get("citation")})
    return {"claims": claims}, {
        "input_rows": len(rows), "adapted_rows": len(claims),
        "field_shape_rows": field_rows, "malformed_rows": malformed,
    }


def run():
    try:
        request("/api/tags")
    except ConnectionRefusedError:
        executable = shutil.which("ollama") or "/opt/homebrew/bin/ollama"
        env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NO_CLOUD="1")
        with subprocess.Popen([executable, "serve"], env=env) as server:
            try:
                for _ in range(60):
                    if server.poll() is not None:
                        raise RuntimeError("Local Ollama server exited during startup")
                    try:
                        request("/api/tags")
                        break
                    except ConnectionRefusedError:
                        time.sleep(0.5)
                run_packets()
            finally:
                if server.poll() is None:
                    server.terminate()
        return
    run_packets()


def run_packets():
    models = json.loads(request("/api/tags"))["models"]
    if not any(m["name"] == MODEL and m["digest"] == DIGEST for m in models):
        raise RuntimeError("Required local manifest digest unavailable")
    OUTPUT.mkdir(exist_ok=False)
    print("Verified model manifest", DIGEST)
    for index, name in enumerate(PACKETS):
        phase = "dev" if index == 0 else "heldout"
        step = 1 if index == 0 else index
        total = 1 if index == 0 else 4
        print("::orx::", json.dumps({"phase": phase, "step": step-1, "of": total, "unit": "packets"}))
        directory = OUTPUT / name
        directory.mkdir()
        evidence = (PILOT / "model_inputs" / (name + ".json")).read_text()
        payload = json.dumps({"model": MODEL, "prompt": PROMPT + evidence, "stream": False,
                              "think": False, "format": "json", "options": {"temperature": 0,
                              "seed": 41, "num_predict": 1500, "num_ctx": 4096}}).encode()
        (directory / "request.json").write_bytes(payload)
        start = time.monotonic()
        body = request("/api/generate", payload)
        elapsed = time.monotonic() - start
        (directory / "raw.json").write_bytes(body)
        response = json.loads(body)
        model_output = json.loads(response["response"])
        (directory / "model_claims.json").write_text(
            json.dumps(model_output, indent=2), encoding="utf-8")
        normalized, shape_stats = adapt_claim_shape(model_output)
        (directory / "normalization.json").write_text(
            json.dumps(shape_stats, indent=2), encoding="utf-8")
        if shape_stats["malformed_rows"]:
            raise ValueError(f"Could not adapt {shape_stats['malformed_rows']} claim rows")
        claims = directory / "claims.json"
        claims.write_text(json.dumps(normalized, indent=2), encoding="utf-8")
        score = score_response(PILOT / "packets" / (name + ".json"),
                               PILOT / "independent_reference_labels.json", claims)
        score["normalization"] = shape_stats
        score["seconds"] = elapsed
        (directory / "score.json").write_text(json.dumps(score, indent=2))
        print(name, json.dumps(score))
        print("::orx::", json.dumps({"phase": phase, "step": step, "of": total, "unit": "packets",
              "m": {"verified_coverage": score["scores"]["verified"]["full_reference_coverage"],
                    "seconds": elapsed}}))
        if index == 0:
            if elapsed > 180 or not response.get("done") or response.get("done_reason") == "length":
                raise RuntimeError("Dev timing/completion gate failed")
            if score["scores"]["raw"]["correct"] < 1:
                raise RuntimeError("Dev gate requires at least one reference-correct claim")


if __name__ == "__main__":
    from mbaka_dev_score import summarize_reviewed_cohort

    source_run = "87f1032e-fc36-4b64-a03d-37adec373700"
    project = "eb43131f-9af8-4d3a-8df1-b62d477ab209"
    data = Path.home() / ".local/share/openresearch"
    result = summarize_reviewed_cohort(
        data / "local-runs" / source_run / "repo/aevs_native_outputs",
        data / "private-reviews" / source_run,
        data / "private-packets" / project,
        json.loads((PILOT / "paired_packets.json").read_bytes()),
    )
    result["source_run"] = source_run
    Path("reviewed_cohort.json").write_text(json.dumps(result, indent=2) + "\n")
    count = len(result["systems"])
    print("::orx::", json.dumps({"phase": "score", "step": count, "of": count,
                                "unit": "systems", "m": {"reviewed_systems": count}}))
