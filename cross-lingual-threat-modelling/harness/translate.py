"""Translate the English prompt templates into the study languages and back-translate them for a fidelity check.

Usage: python translate.py            (writes prompts/<R>_<LANG>.txt and prompts/backtranslation_report.json)
"""
import difflib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from openai import OpenAI

HERE = Path(__file__).parent
P = HERE / "prompts"
LANGS = {"ZH": "Simplified Chinese", "RU": "Russian", "VI": "Vietnamese"}
REPS = ["R1", "R2", "R3"]
MODEL = "gpt-4.1-2025-04-14"
client = OpenAI(api_key=os.environ["OPEN_AI_TOKEN"])

RULES = """Translate the prompt template below from {src} into {tgt}.
Rules:
- Translate all instructions and explanatory prose faithfully; do not add, drop or summarise content.
- Keep EXACTLY unchanged: the placeholder {{prompt}}; everything inside the JSON schema examples (keys AND example values);
  identifiers such as CWE-123, A05:2021, T1530; STRIDE category names; AWS service names; the words JSON and AWS CDK.
{extra}Return only the translated template, nothing else.

Template:
<<<
{text}
>>>"""

LANG_LINE = ("- At the end of the 'Instructions for LLM' list add one numbered item, written in {tgt}, saying: "
             "'Write all reasoning and descriptive text in {tgt}; keep JSON keys, CWE / OWASP / MITRE ATT&CK IDs "
             "and STRIDE category names in English.'\n")


def chat(prompt: str) -> str:
    r = client.chat.completions.create(model=MODEL, temperature=0, messages=[{"role": "user", "content": prompt}])
    return r.choices[0].message.content.strip().removeprefix("<<<").removesuffix(">>>").strip() + "\n"


def job(rep: str, code: str):
    tgt = LANGS[code]
    en = (P / f"{rep}_EN.txt").read_text()
    fwd = chat(RULES.format(src="English", tgt=tgt, extra=LANG_LINE.format(tgt=tgt), text=en))
    assert fwd.count("{prompt}") == 1, f"{rep}_{code}: placeholder lost"
    (P / f"{rep}_{code}.txt").write_text(fwd)
    back = chat(RULES.format(src=tgt, tgt="English", extra="", text=fwd))
    (P / "backtranslations").mkdir(exist_ok=True)
    (P / "backtranslations" / f"{rep}_{code}.txt").write_text(back)
    ratio = difflib.SequenceMatcher(None, en.split(), back.split()).ratio()
    return f"{rep}_{code}", round(ratio, 3)


if __name__ == "__main__":
    with ThreadPoolExecutor(9) as ex:
        report = dict(ex.map(lambda a: job(*a), [(r, c) for r in REPS for c in LANGS]))
    (P / "backtranslation_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
