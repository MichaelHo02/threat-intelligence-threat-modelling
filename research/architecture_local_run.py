"""Run one cold dev gate followed by one pass over four held-out prose packets."""
import http.client
import json
import time
from pathlib import Path

from architecture_pilot_score import score_response

MODEL = "qwen3:4b"
DIGEST = "359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7"
PILOT = Path(__file__).resolve().parent / "pilot"
OUTPUT = Path("pilot_outputs")
PROMPT = """Extract every explicitly stated architecture fact in the evidence below.
Return a JSON object with a claims array. Each claim has a fact array [subject, relation, object] and a citation string equal to the supporting excerpt ID.
Use lowercase noun phrases without articles. Allowed relations: located in (component to zone), separated from (zone to zone), sends data to (sender to receiver), stores (component to asset), owns and maintains (team to asset or component). Keep endpoints of a boundary in their order of mention. Split conjunctions. Do not infer unstated facts.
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


def run():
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
        claims = directory / "claims.json"
        claims.write_text(response["response"], encoding="utf-8")
        score = score_response(PILOT / "packets" / (name + ".json"),
                               PILOT / "independent_reference_labels.json", claims)
        score["seconds"] = elapsed
        (directory / "score.json").write_text(json.dumps(score, indent=2))
        print(name, json.dumps(score))
        print("::orx::", json.dumps({"phase": phase, "step": step, "of": total, "unit": "packets",
              "m": {"verified_coverage": score["scores"]["verified"]["full_reference_coverage"],
                    "seconds": elapsed}}))
        if index == 0 and (elapsed > 180 or not response.get("done") or response.get("done_reason") == "length"):
            raise RuntimeError("Dev timing/completion gate failed")


if __name__ == "__main__":
    run()
