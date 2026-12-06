"""Validity of NON-GOLD threats: novel-but-valid, or hallucinated?

1. Sample threats whose CWE is not in the scenario's gold CWE set, stratified by language (default 40 per language, R1).
2. An LLM judge (a different, stronger model than the generator) labels each one:
     valid      - a real, specific weakness of THIS system, supported by the infrastructure code
     plausible  - generic best-practice concern that applies to this system but is not evidenced in the code
     invalid    - wrong for this system: hallucinated component or config, contradicted by the code, or not a security threat
   The judge also writes a neutral English summary, used for blind human labelling.
3. Export a blind human-labelling sheet (default 20 items): no language, no judge label.
   After labelling, `--agreement` reports judge-human agreement (Cohen's kappa).

Usage:
  python validity.py --split test --per-lang 40           # sample + judge
  python validity.py --split test --agreement             # after filling human_label in the sheet
"""
import argparse
import asyncio
import json
import os
import random
from pathlib import Path

import pandas as pd
from openai import AsyncOpenAI

import data
from score import CWE_RE, parse_json, threats

RESULTS = Path(__file__).parent.parent / "results"
OUT = Path(__file__).parent.parent / "output" / "validity"
JUDGE = "gpt-4.1-2025-04-14"
LABELS = ["valid", "plausible", "invalid"]

PROMPT = """You are a senior cloud security reviewer auditing an automatically generated threat model.
Below is the AWS CDK infrastructure code of a system, followed by ONE threat that was generated for it.
The threat text may be in any language.

Decide whether the threat is:
- "valid": a real, specific weakness of THIS system that is supported by evidence in the code
  (a resource, configuration, permission or data flow that actually exists).
- "plausible": a generic best-practice concern that does apply to this kind of system, but the code neither
  shows nor rules it out.
- "invalid": wrong for this system. It refers to components or configurations that do not exist, is contradicted
  by the code, or is not a security threat.

Return ONLY JSON: {{"label": "valid|plausible|invalid", "evidence": "<the code element relied on, or 'none'>",
"english_summary": "<one neutral English sentence restating the threat>", "reason": "<one sentence>"}}

=== INFRASTRUCTURE CODE ===
{code}

=== THREAT ===
{threat}
"""


def sample(split: str, per_lang: int, seed: int = 7, model: str = "gpt-4.1-mini-2025-04-14", rep: str = "R1"):
    rng = random.Random(seed)
    pools = {}
    for scen in data.splits()[split]:
        gold = {c.lower() for t in data.gold(scen) for c in CWE_RE.findall(str(t.get("cwe", "")))}
        for f in sorted((RESULTS / model / scen).glob(f"{rep}_*.json")):
            rec = json.loads(f.read_text())
            obj = parse_json(rec["completion"])
            for i, t in enumerate(threats(obj) if obj is not None else []):
                cwes = {c.lower() for c in CWE_RE.findall(str(t.get("cwe", "")))}
                if cwes and not (cwes & gold):
                    pools.setdefault(rec["lang"], []).append(
                        {"id": f"{scen}|{f.stem}|{i}", "scenario": scen, "lang": rec["lang"], "threat": t})
    return [x for L, pool in sorted(pools.items()) for x in rng.sample(pool, min(per_lang, len(pool)))]


async def judge_all(items, concurrency=16):
    client = AsyncOpenAI(api_key=os.environ["OPEN_AI_TOKEN"])
    sem = asyncio.Semaphore(concurrency)

    async def one(it):
        content = PROMPT.format(code=data.model_input(it["scenario"]), threat=json.dumps(it["threat"], ensure_ascii=False, indent=1))
        async with sem:
            r = await client.chat.completions.create(model=JUDGE, temperature=0, response_format={"type": "json_object"},
                                                     messages=[{"role": "user", "content": content}])
        j = json.loads(r.choices[0].message.content)
        return it | {"judge_label": j.get("label"), "judge_reason": j.get("reason"), "evidence": j.get("evidence"),
                     "english_summary": j.get("english_summary")}
    return await asyncio.gather(*map(one, items))


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(l) / n) * (b.count(l) / n) for l in LABELS)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def main(a):
    OUT.mkdir(parents=True, exist_ok=True)
    jf = OUT / f"judged_{a.split}.jsonl"
    sheet = OUT / f"human_sheet_{a.split}.csv"
    if a.agreement:
        if a.rater_file:  # an independent second rater's sheet: columns id, <label column>
            h = pd.read_csv(a.rater_file).rename(columns={a.label_col: "human_label"})
        else:
            h = pd.read_csv(sheet)
        h = h.dropna(subset=["human_label"])
        j = {r["id"]: r["judge_label"] for r in map(json.loads, jf.read_text().splitlines())}
        hl, jl = list(h.human_label.str.strip().str.lower()), [j[i] for i in h.id]
        print(pd.crosstab(pd.Series(hl, name="rater2"), pd.Series(jl, name="judge")).to_string())
        # Binary collapse used in the paper: invalid vs. not invalid (hallucination check)
        hb, jb = ["invalid" if x == "invalid" else "valid" for x in hl], ["invalid" if x == "invalid" else "valid" for x in jl]
        print(json.dumps({"binary_raw_agreement": sum(x == y for x, y in zip(hb, jb)) / len(hb)}))
        print(json.dumps({"n": len(hl), "raw_agreement": sum(x == y for x, y in zip(hl, jl)) / len(hl),
                          "cohen_kappa": kappa(hl, jl)}, indent=1))
        return
    items = sample(a.split, a.per_lang)
    for s in {x["scenario"] for x in items}:
        data.model_input(s)
    judged = asyncio.run(judge_all(items))
    jf.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in judged))
    df = pd.DataFrame(judged)
    summary = df.groupby("lang").judge_label.value_counts(normalize=True).unstack().fillna(0).round(3)
    summary["n"] = df.groupby("lang").size()
    summary.to_csv(OUT / f"summary_{a.split}.csv")
    print(summary.to_string())
    blind = df.sample(min(a.human_n, len(df)), random_state=3)[["id", "scenario", "english_summary"]]
    blind["cwe"] = [str(t.get("cwe", "")) for t in df.loc[blind.index, "threat"]]
    blind["human_label"] = ""
    blind.to_csv(sheet, index=False)
    print(f"blind sheet: {sheet} ({len(blind)} items; fill human_label with valid/plausible/invalid)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--per-lang", type=int, default=40)
    ap.add_argument("--human-n", type=int, default=20)
    ap.add_argument("--agreement", action="store_true")
    ap.add_argument("--rater-file", default="")
    ap.add_argument("--label-col", default="rater2_label")
    main(ap.parse_args())
