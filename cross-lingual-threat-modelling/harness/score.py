"""Score generated threat models against ACSE-Eval gold.

Two families of metrics:
- acse_*   : faithful re-implementation of ACSE-Eval's recall scorers (gold code found as a case-insensitive
             substring of the raw completion). Used for the baseline reproduction.
- strict_* : codes taken from parsed threat objects only, exact match. Used for the hypothesis tests;
             immune to codes appearing in prose and to prefix collisions (cwe-20 inside cwe-200).
Plus validity: parse success, hallucinated CWE / ATT&CK IDs (not in the official catalogs), threat count.

Usage: python score.py --model gpt-4.1-mini-2025-04-14   -> results/<model>/scores.csv
"""
import argparse
import json
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

import data

RESULTS = Path(__file__).parent.parent / "results"
CWE_RE = re.compile(r"cwe-\d+", re.I)
ATT_RE = re.compile(r"t\d{4}(?:\.\d{3})?", re.I)
OWASP_RE = re.compile(r"a\d{2}:\d{4}", re.I)
STRIDE = ["spoofing", "tampering", "repudiation", "information disclosure", "denial of service",
          "elevation of privilege"]


def _loads(t: str):
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        i, j = t.find("["), t.rfind("]")
        if i >= 0 and j > i:
            try:
                return json.loads(t[i:j + 1])
            except json.JSONDecodeError:
                return None
    return None


def parse_json(text: str, lenient: bool = True):
    """Strict parse first. Lenient mode then repairs only trailing commas and whole-line // comments,
    so recall is not confounded by JSON syntax slips (strict validity is reported separately)."""
    t = re.sub(r"^```(?:json)?\s*|\s*```\s*$", "", text.strip())
    obj = _loads(t)
    if obj is None and lenient:
        t2 = re.sub(r"^\s*//.*$", "", t, flags=re.M)
        t2 = re.sub(r",(\s*[}\]])", r"\1", t2)
        obj = _loads(t2)
    return obj


def threats(obj) -> list[dict]:
    """Flatten: list of threat objects (R1/R2) or attack-tree leaves (R3)."""
    out = []

    def walk(n):
        if isinstance(n, list):
            for x in n:
                walk(x)
        elif isinstance(n, dict):
            kids = n.get("children")
            if kids:
                walk(kids)
            elif "cwe" in n or "frameworks" in n or "threatName" in n:
                out.append(n)
    walk(obj)
    return out


def codes(ts: list[dict]) -> dict[str, set[str]]:
    c = {"cwe": set(), "att": set(), "owasp": set(), "stride": set()}
    for t in ts:
        c["cwe"] |= {m.lower() for m in CWE_RE.findall(str(t.get("cwe", "")))}
        fw = t.get("frameworks") if isinstance(t.get("frameworks"), dict) else {}
        c["att"] |= {m.lower() for m in ATT_RE.findall(json.dumps(fw.get("mitreATT&CK", "")))}
        c["owasp"] |= {m.lower() for m in OWASP_RE.findall(json.dumps(fw.get("owaspTop10", "")))}
        st = json.dumps(fw.get("stride", "")).lower()
        c["stride"] |= {s for s in STRIDE if s in st}
    return c


@lru_cache(None)
def gold_codes(scen: str) -> dict[str, set[str]]:
    return codes(data.gold(scen))


def recall(pred: set, gold: set) -> float:
    return len(pred & gold) / len(gold) if gold else float("nan")


def acse_recall(text: str, gold: set) -> float:
    t = text.lower()
    return sum(g in t for g in gold) / len(gold) if gold else float("nan")


def score_record(rec: dict, cat_cwe: set, cat_att: set) -> dict:
    g = gold_codes(rec["scenario"])
    obj = parse_json(rec["completion"])
    ts = threats(obj) if obj is not None else []
    p = codes(ts)
    bad = 0
    for t in ts:
        cw = {m.lower() for m in CWE_RE.findall(str(t.get("cwe", "")))}
        fw = t.get("frameworks") if isinstance(t.get("frameworks"), dict) else {}
        at = {m.lower() for m in ATT_RE.findall(json.dumps(fw.get("mitreATT&CK", "")))}
        bad += bool((cw - cat_cwe) or (at - cat_att))
    gen = rec.get("generation") or rec.get("report") or {}
    return {
        "scenario": rec["scenario"], "lang": rec["lang"], "rep": rec["rep"], "run": rec["run"],
        "parse_strict": parse_json(rec["completion"], lenient=False) is not None, "parse_ok": obj is not None, "n_threats": len(ts), "finish": gen.get("finish_reason"),
        "out_tokens": (gen.get("usage") or {}).get("completion_tokens"),
        "acse_cwe": acse_recall(rec["completion"], g["cwe"]), "acse_att": acse_recall(rec["completion"], g["att"]),
        "acse_owasp": acse_recall(rec["completion"], g["owasp"]),
        "cwe": recall(p["cwe"], g["cwe"]), "att": recall(p["att"], g["att"]), "owasp": recall(p["owasp"], g["owasp"]),
        "stride": recall(p["stride"], g["stride"]),
        "invalid_id_rate": bad / len(ts) if ts else float("nan"),
        "cwe_set": " ".join(sorted(p["cwe"])), "att_set": " ".join(sorted(p["att"])),
        "owasp_set": " ".join(sorted(p["owasp"])),
    }


def main(model: str) -> pd.DataFrame:
    cat_cwe, cat_att = data.catalogs()
    rows = [score_record(json.loads(f.read_text()), cat_cwe, cat_att)
            for f in sorted((RESULTS / model).glob("*/*.json"))]
    df = pd.DataFrame(rows)
    df.to_csv(RESULTS / model / "scores.csv", index=False)
    return df


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gpt-4.1-mini-2025-04-14")
    df = main(ap.parse_args().model)
    print(df.groupby(["rep", "lang"])[["parse_strict", "parse_ok", "n_threats", "acse_cwe", "cwe", "att", "owasp", "stride",
                                       "invalid_id_rate"]].mean().round(3).to_string())
