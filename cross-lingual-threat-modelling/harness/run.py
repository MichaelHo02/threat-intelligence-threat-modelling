"""Generate threat models for every (scenario, language, representation, run) cell. Resumable: existing outputs are skipped.

Example:
  python run.py --split dev --langs EN,ZH,RU,VI --reps R1 --runs 4 --model gpt-4.1-mini-2025-04-14
"""
import argparse
import asyncio
import hashlib
import json
import os
import time
from pathlib import Path

from openai import AsyncOpenAI

import data

HERE = Path(__file__).parent
PROMPTS = HERE / "prompts"
RESULTS = HERE.parent / "results"
MAX_OUT = 32000
TEMP = None  # set from --temperature; None = provider default


def template(rep: str, lang: str) -> str:
    return (PROMPTS / f"{rep}_{lang}.txt").read_text()


async def call(client, sem, model, content, temperature=None):
    kw = {"temperature": temperature} if temperature is not None else {}  # None = provider default (T=1 for OpenAI)
    for attempt in range(6):
        try:
            async with sem:
                t0 = time.time()
                r = await client.chat.completions.create(
                    model=model, max_completion_tokens=MAX_OUT, messages=[{"role": "user", "content": content}], **kw)
            return {"text": r.choices[0].message.content or "", "finish_reason": r.choices[0].finish_reason,
                    "usage": r.usage.model_dump(), "latency_s": round(time.time() - t0, 2)}
        except Exception as e:  # rate limits / transient errors
            wait = 2 ** attempt * 5
            print(f"  retry {attempt + 1} after {type(e).__name__}: {str(e)[:120]} (sleep {wait}s)")
            await asyncio.sleep(wait)
    raise RuntimeError("giving up after retries")


async def cell(client, sem, model, out_dir, scen, lang, rep, run):
    out = out_dir / scen / f"{rep}_{lang}_{run}.json"
    if out.exists():
        return "skip"
    tpl = template(rep, lang)
    prompt = tpl.replace("{prompt}", data.model_input(scen))
    rec = {"scenario": scen, "lang": lang, "rep": rep, "run": run, "model": model,
           "template_sha256": hashlib.sha256(tpl.encode()).hexdigest()[:16], "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
    first = await call(client, sem, model, prompt, temperature=TEMP)
    if rep == "R2":  # two-step: prose report, then a separate, deterministic formatting call (Tam et al. 2024)
        fmt = (PROMPTS / "R2_format.txt").read_text().replace("{report}", first["text"])
        second = await call(client, sem, model, fmt, temperature=0)
        rec.update(report=first, completion=second["text"], format_call=second)
    else:
        rec.update(completion=first["text"], generation=first)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    return "done"


async def main(a):
    client = AsyncOpenAI(api_key=os.environ["OPEN_AI_TOKEN"])
    sem = asyncio.Semaphore(a.concurrency)
    scens = data.splits()[a.split] if not a.scenarios else a.scenarios.split(",")
    scens = scens[: a.limit] if a.limit else scens
    global TEMP
    TEMP = a.temperature
    out_dir = RESULTS / (a.model + (f"_T{a.temperature:g}" if a.temperature is not None else ""))
    jobs = [cell(client, sem, a.model, out_dir, s, l, r, k)
            for s in scens for l in a.langs.split(",") for r in a.reps.split(",") for k in range(1, a.runs + 1)]
    print(f"{len(jobs)} cells, model={a.model}, concurrency={a.concurrency}")
    done = 0
    for fut in asyncio.as_completed(jobs):
        st = await fut
        done += 1
        if done % 10 == 0 or done == len(jobs):
            print(f"  {done}/{len(jobs)} ({st})")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--split", default="dev", choices=["dev", "test", "reserve"])
    p.add_argument("--scenarios", default="")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--langs", default="EN,ZH,RU,VI")
    p.add_argument("--reps", default="R1")
    p.add_argument("--runs", type=int, default=4)
    p.add_argument("--model", default="gpt-4.1-mini-2025-04-14")
    p.add_argument("--concurrency", type=int, default=16)
    p.add_argument("--temperature", type=float, default=None, help="ACSE-Eval paper used 0 for its baseline")
    args = p.parse_args()
    for s in (args.scenarios.split(",") if args.scenarios else data.splits()[args.split]):
        data.model_input(s)  # build input cache before the event loop: gitingest runs its own asyncio.run
    asyncio.run(main(args))
