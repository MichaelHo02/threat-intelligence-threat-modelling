"""One bounded, unscored direct/AEVS smoke on the upstream generic example."""
import json
import os
from pathlib import Path
import sys
import time

from openai import OpenAI
from openai_attempts import append_event, recorded_call

MODEL = "gpt-4.1-mini-2025-04-14"
ENDPOINT = "https://api.openai.com/v1"
source, output = map(Path, sys.argv[1:])
sys.path.insert(0, str(source))
os.environ.update(OPENAI_MODEL=MODEL, OPENAI_BASE_URL=ENDPOINT)
from config import PathConfig
from pipeline import AEVSPipeline, PipelineConfig

calls = []
client = OpenAI(base_url=ENDPOINT, max_retries=0, timeout=60)
example = source / "datasets/example.txt"
prose = example.read_text().strip()
if prose != "John Doe is a student at National University of Singapore.":
    raise ValueError("Unexpected smoke example")
schema = source / "schemas/example_schema.csv"
pipeline = AEVSPipeline(PathConfig(input_file=str(example), schema_file=str(schema),
                                   output_dir=str(output / "native")), PipelineConfig(limit=1))

def completion(arm, stage, messages, limit):
    if len(calls) >= 3 or len(json.dumps(messages).encode()) > 16000 or limit > 3000:
        raise ValueError("Smoke call or token budget exceeded")
    calls.append(arm)
    start = time.monotonic()
    identity, response = recorded_call(output / "attempts.jsonl", arm, stage,
        lambda: client.chat.completions.create(model=MODEL, messages=messages, temperature=0.3,
                    response_format={"type":"json_object"}, max_tokens=limit))
    record = dict(**identity, model=response.model, endpoint=ENDPOINT, request_id=response._request_id,
                  seconds=time.monotonic()-start, usage=response.usage.model_dump(),
                  finish=response.choices[0].finish_reason, content=response.choices[0].message.content)
    append_event(output / "calls.jsonl", record)
    print("API receipt", json.dumps({k:v for k,v in record.items() if k != "content"}))
    if response.model != MODEL or record["finish"] != "stop":
        raise ValueError("Unexpected response model or incomplete response")
    return record["content"]

class NativeTransport:
    def __init__(self, stage):
        self.stage = stage

    def chat_with_retry(self, messages, max_tokens=2000):
        return completion("aevs", self.stage, messages, max_tokens)

print('::orx:: {"phase":"setup","step":1,"of":1,"unit":"environment"}')
print('::orx:: {"phase":"dev","step":0,"of":1,"unit":"example"}')
prompt = ("Extract all explicit triples as a JSON object with a triplets array. Each item has "
          "subject, relation and object strings.\n"+pipeline.schema_manager.get_schema_prompt()+"\nText: "+prose)
direct = json.loads(completion("direct","extract",[{"role":"user","content":prompt}],2000))
if not isinstance(direct.get("triplets"),list):
    raise ValueError("Invalid direct envelope")
pipeline.tagger.client = NativeTransport("anchor")
pipeline.extractor.client = NativeTransport("extract")
summary = pipeline.run()
for pattern in ("*stage1_anchors.json","*stage2_extraction.json"):
    path, = (output / "native").rglob(pattern)
    stage, = json.loads(path.read_text())
    if not stage["success"] or stage.get("error"):
        raise RuntimeError(f"{pattern}: {stage.get('error')}")
if calls != ["direct","aevs","aevs"]:
    raise ValueError(f"Unexpected execution path: {calls}")
print("Direct:",direct,"AEVS:",summary)
print('::orx:: {"phase":"dev","step":1,"of":1,"unit":"example","m":{"api_calls":3}}')
