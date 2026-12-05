"""Run one frozen research-source packet with native AEVS and a direct comparator."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

from openai import OpenAI
from aevs_evidence import serialize_spans
from aevs_raw_response import validate_stage_payload
from architecture_direct_prompt import direct_prompt
from architecture_native_facts import typed_fact
from architecture_paired_output import direct_output, native_output
from architecture_public_input import load_public_packet
from openai_attempts import append_event, recorded_call

ROOT = Path(__file__).resolve().parent
MODEL = "gpt-4.1-mini-2025-04-14"
ENDPOINT = "https://api.openai.com/v1"
document = os.environ.get("ARCHITECTURE_PACKET", "mbaka-github-v1")
registry = json.loads((ROOT / "pilot/paired_packets.json").read_text())
if document not in registry:
    raise ValueError("Requested document is not in the frozen packet registry")
config = registry[document]
native_grounding = os.environ.get("ARCHITECTURE_NATIVE_GROUNDING") == "1"
aevs_token_limit = 8000 if native_grounding else None
source, output = map(Path, sys.argv[1:])
sys.path.insert(0, str(source))
os.environ.update(OPENAI_MODEL=MODEL, OPENAI_BASE_URL=ENDPOINT)
from config import PathConfig
from pipeline import AEVSPipeline, PipelineConfig

packet_folder = ROOT / "pilot/model_inputs"
if "packet_file_sha256" in config:
    packet_folder = Path(os.environ["ARCHITECTURE_PRIVATE_INPUT_DIR"])
spans = load_public_packet(document, folder=packet_folder, span_sha256=config["span_sha256"],
                           packet_file_sha256=config.get("packet_file_sha256"))
prose, _ = serialize_spans(spans)
from mbaka_dev_score import frozen_references, score_outputs
frozen = frozen_references(document, config)
input_path = output / f"{document}.txt"
input_path.write_text(prose + "\n")
pipeline = AEVSPipeline(PathConfig(input_file=str(input_path), schema_file=str(ROOT / "architecture_native_schema.csv"),
                                   output_dir=str(output / "native")), PipelineConfig(limit=1))
schema = pipeline.schema_manager.get_schema_prompt()
client = OpenAI(base_url=ENDPOINT, max_retries=0, timeout=180 if native_grounding else 90)
records = []
order = ["direct", "anchor", "extract"]


def save(name, data):
    (output / name).write_text(json.dumps(data, indent=2, ensure_ascii=False))


# Keep the packet identity alongside the first receipt, including on a partial run.
# Only the public prose and shared schema are passed to the SDK.
packet_identity = {
    "document_id": document,
    "split": config["split"],
    "topology_group": frozen[1]["primary"]["topology_group"],
    "span_sha256": config["span_sha256"],
    "scorer_artifacts_sha256": config["scorer_sha256"],
    "schema_prompt_sha256": hashlib.sha256(schema.encode("utf-8")).hexdigest(),
    "model": MODEL,
}
save("packet_identity.json", packet_identity)


def closed_object(properties):
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


def extraction_format():
    string = {"type": "string"}
    grounding = closed_object({})
    variants = []
    for kinds, target in ((["asset"], {"enum": ["asset"], "type": "string"}),
                          (["boundary", "membership", "flow"], string)):
        relation = {"type": "string", "enum": kinds}
        fields = ({"relation": relation, "object": target, "subject": string} if kinds == ["asset"]
                  else {"subject": string, "relation": relation, "object": target})
        for role in ("subject", "relation", "object"):
            fields[role + "_grounding"] = grounding
        variants.append(closed_object(fields))
    packet = closed_object({"triplets": {"type": "array", "items": {"anyOf": variants}}})
    return {"type": "json_schema", "json_schema": {"name": "architecture_extraction",
            "strict": True, "schema": packet}}


def validate_extraction(row):
    typed_fact(row, [])
    for role in ("subject", "relation", "object"):
        if row.get(role + "_grounding") != {}:
            raise ValueError("Extraction grounding must be an empty object for native AEVS")


def completion(arm, stage, messages, limit):
    response_format = {"type": "json_object"}
    if native_grounding and stage == "extract":
        response_format = extraction_format()
        contract = ("Use only the four schema predicates. For an asset use the literal object asset. "
                    "Set subject_grounding, relation_grounding and object_grounding to {} for every triple. "
                    "Native AEVS will ground each field against the source and anchors.")
        messages = [{"role": "user", "content": messages[0]["content"] + "\n" + contract}]
        save("extract_response_format.json", response_format)
    if (len(records) >= len(order) or order[len(records)] != stage
            or len(json.dumps(messages).encode()) > config["message_byte_limit"] or not 0 < limit <= (aevs_token_limit or 3000)
            or len(messages) != 1 or messages[0]["content"].count(prose) != 1
            or messages[0]["content"].count(schema) != 1):
        raise ValueError("Request order, size, source or schema check failed")
    save(stage + "_request.json", messages)
    start = time.monotonic()
    identity, response = recorded_call(output / "attempts.jsonl", arm, stage,
        lambda: client.chat.completions.create(model=MODEL, messages=messages, temperature=0.3,
                    response_format=response_format, max_tokens=limit))
    reply = response.choices[0]
    record = {**identity, "document_id":document, "split":config["split"], "model":response.model, "endpoint":ENDPOINT, "request_id":response._request_id,
              "seconds":time.monotonic()-start, "usage":response.usage.model_dump(),
              "finish":reply.finish_reason, "content":reply.message.content}
    append_event(output / "calls.jsonl", record)
    records.append(record)
    print("Receipt", json.dumps({k:v for k,v in record.items() if k != "content"}))
    if record["model"] != MODEL or not record["request_id"] or record["finish"] != "stop":
        raise ValueError("Unexpected response model, missing receipt or incomplete completion")
    raw = json.loads(record["content"])
    key = "anchors" if stage == "anchor" else "triplets"
    validation = validate_stage_payload(raw, required_key=key)
    if not validation["success"]:
        raise ValueError(validation["error"])
    for row in raw[key]:
        fields = ("text", "type") if key == "anchors" else ("subject", "relation", "object")
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip() for k in fields):
            raise ValueError(f"Malformed {stage} row")
        if native_grounding and stage == "extract":
            validate_extraction(row)
    return record["content"]


class NativeTransport:
    def __init__(self, stage):
        self.stage = stage

    def chat_with_retry(self, messages, max_tokens=2000):
        return completion("aevs", self.stage, messages, aevs_token_limit or max_tokens)


print('::orx:: {"phase":"setup","step":1,"of":1,"unit":"environment"}')
direct_start = time.monotonic()
try:
    raw = json.loads(completion("direct", "direct", [{"role":"user","content":direct_prompt(prose, schema)}], 3000))
    for row in raw["triplets"]:
        if not isinstance(row.get("mentions"), list):
            raise ValueError("Direct response missing required mentions array")
    direct = direct_output(raw, spans)
except (ValueError, TypeError, KeyError) as exc:
    if len(records) != 1:
        raise
    # The first direct response is on disk. Score its invalid output and run the paired arm.
    direct = None
    save("direct_diagnostics.json", {"invalid_reason": str(exc)})
save("direct_facts.json", direct)
direct_seconds = time.monotonic() - direct_start
print('::orx:: {"phase":"direct","step":1,"of":1,"unit":"packet","m":{"api_calls":1}}')
native_start = time.monotonic()
pipeline.tagger.client = NativeTransport("anchor")
pipeline.extractor.client = NativeTransport("extract")
diagnostics = {}
try:
    summary = pipeline.run()
    stages = []
    for pattern in ("*stage1_anchors.json", "*stage2_extraction.json", "*stage3_verified.json"):
        path, = (output / "native").rglob(pattern)
        stage, = json.loads(path.read_text())
        if stage.get("success") is not True or stage.get("error") or stage["original_text"] != prose:
            raise ValueError(f"Failed native stage: {pattern}")
        stages.append(stage)
    if len(records) != 3 or summary["input_count"] != 1:
        raise ValueError("Incomplete native execution")
    native = native_output(stages[1], stages[2], spans, diagnostics=diagnostics)
except (ValueError, KeyError, TypeError) as exc:
    native = None
    diagnostics["invalid_reason"] = str(exc)
native_seconds = time.monotonic() - native_start
save("aevs_facts.json", native)
save("native_diagnostics.json", diagnostics)
print('::orx:: {"phase":"aevs","step":1,"of":1,"unit":"packet"}')

# Frozen reference contents are used only by the local scorer.
scores = score_outputs({"direct":direct, "aevs":native}, {s["id"] for s in spans}, document, frozen, output)
for arm, wall in (("direct", direct_seconds), ("aevs", native_seconds)):
    selected = [r for r in records if r["arm"] == arm]
    scores[arm]["packet"] = packet_identity
    scores[arm]["usage"] = {"calls":len(selected), "seconds":wall,
                            "prompt_tokens":sum(r["usage"]["prompt_tokens"] for r in selected),
                            "completion_tokens":sum(r["usage"]["completion_tokens"] for r in selected)}
save("paired_scores.json", scores)
print("Mbaka scores" if document == "mbaka-github-v1" else f"{document} scores", json.dumps(scores))
print('::orx:: {"phase":"score","step":1,"of":1,"unit":"system"}')
