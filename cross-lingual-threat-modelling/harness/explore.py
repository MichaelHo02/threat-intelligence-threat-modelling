"""EXPLORATORY analyses, added after the pre-registration tag `prereg` (label them so in the report).

1. TOST equivalence: is the cross-lingual union equivalent to the English union within a margin of ±5 pp?
2. Size-matched recall: the expected recall of each union after random downsampling to the smaller union's size.
   This separates "finds different threats" from "lists more threats".
3. k-curves: recall against ensemble size k = 1..4 for mono-language unions and cross-language unions.
4. Representation diversity: within one language, the union of R1/R2/R3 vs a union of 3 R1 runs (k = 3).
5. Gap list: gold CWE / ATT&CK codes that no output in any arm finds.

Usage: python explore.py --model gpt-4.1-mini-2025-04-14 --split test
"""
import argparse
import csv
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

import data
from analyze import LANGS, S, holm, wilcoxon
from score import gold_codes

RESULTS = Path(__file__).parent.parent / "results"
MARGIN = 0.05
rng = np.random.default_rng(1)
COL = {"cwe": "cwe_set", "att": "att_set"}


def tost(a, b, margin=MARGIN) -> dict:
    d = np.asarray(a, float) - np.asarray(b, float)
    d = d[~np.isnan(d)]
    p_lo = stats.wilcoxon(d + margin, alternative="greater").pvalue  # H0: diff <= -margin
    p_hi = stats.wilcoxon(d - margin, alternative="less").pvalue     # H0: diff >= +margin
    boots = rng.choice(d, (10000, len(d))).mean(1)
    ci90 = [float(np.percentile(boots, 5)), float(np.percentile(boots, 95))]
    return {"n": len(d), "mean_diff": float(d.mean()), "ci90": ci90, "margin": margin,
            "p_tost": float(max(p_lo, p_hi)), "equivalent": bool(max(p_lo, p_hi) < 0.05)}


def union_stats(sets: list[set], gold: set) -> tuple[float, int, int]:
    u = set().union(*sets)
    return len(u & gold), len(u), len(gold)


def rec(h, n, g):
    return h / g if g else np.nan


def size_matched(a, b):
    """Expected recall of each union after random downsampling to m = min(|A|, |B|) (hypergeometric mean)."""
    (ha, na, g), (hb, nb, _) = a, b
    m = min(na, nb)
    f = lambda h, n: (h * m / n) / g if n and g else np.nan
    return f(ha, na), f(hb, nb)


def per_scenario(df: pd.DataFrame, rep: str) -> pd.DataFrame:
    rows = []
    d = df[df.rep == rep]
    for scen, g in d.groupby("scenario"):
        gold = gold_codes(scen)
        sets = {m: {(r.lang, r.run): S(getattr(r, c)) for r in g.itertuples()} for m, c in COL.items()}
        runs = sorted(g.run.unique())
        row = {"scenario": scen}
        for m in COL:
            G = gold[m]
            # k-curves
            for k in range(1, 5):
                for L in LANGS:
                    vals = [rec(*union_stats([sets[m][(L, r)] for r in c], G))
                            for c in itertools.combinations(runs, k) if all((L, r) in sets[m] for r in c)]
                    row[f"k{k}_mono_{L}_{m}"] = np.mean(vals) if vals else np.nan
                vals = [rec(*union_stats([sets[m][(L, r)] for L in c], G))
                        for r in runs for c in itertools.combinations(LANGS, k) if all((L, r) in sets[m] for L in c)]
                row[f"k{k}_cross_{m}"] = np.mean(vals) if vals else np.nan
            # size-matched at k=4: cross (per run index) vs mono EN
            en = union_stats([sets[m][("EN", r)] for r in runs if ("EN", r) in sets[m]], G)
            pairs = [size_matched(union_stats([sets[m][(L, r)] for L in LANGS if (L, r) in sets[m]], G), en)
                     for r in runs]
            row[f"sm_cross_{m}"] = np.mean([p[0] for p in pairs])
            row[f"sm_monoEN_{m}"] = np.mean([p[1] for p in pairs])
        rows.append(row)
    return pd.DataFrame(rows).set_index("scenario")


def rep_diversity(df: pd.DataFrame) -> pd.DataFrame:
    """Within each language: union of {R1,R2,R3} at run r (averaged over r) vs union of 3 R1 runs (averaged over triples)."""
    rows = []
    for scen, g in df.groupby("scenario"):
        gold = gold_codes(scen)
        row = {"scenario": scen}
        for m, c in COL.items():
            sets = {(r.lang, r.rep, r.run): S(getattr(r, c)) for r in g.itertuples()}
            runs = sorted(g.run.unique())
            for L in LANGS:
                mix = [rec(*union_stats([sets[(L, R, r)] for R in ("R1", "R2", "R3")], gold[m]))
                       for r in runs if all((L, R, r) in sets for R in ("R1", "R2", "R3"))]
                mono = [rec(*union_stats([sets[(L, "R1", r)] for r in t], gold[m]))
                        for t in itertools.combinations(runs, 3) if all((L, "R1", r) in sets for r in t)]
                row[f"repmix_{L}_{m}"] = np.mean(mix) if mix else np.nan
                row[f"R1x3_{L}_{m}"] = np.mean(mono) if mono else np.nan
        rows.append(row)
    return pd.DataFrame(rows).set_index("scenario")


def gap_list(df: pd.DataFrame, out_dir: Path):
    names = {}
    with open(data.CATALOGS / "2000.csv", encoding="utf-8", errors="ignore") as f:
        for r in csv.DictReader(f):
            names["cwe-" + r[list(r)[0]]] = r.get("Name", "")
    stix = data.CATALOGS / "attack_names.json"
    if not stix.exists():
        objs = json.loads((data.CATALOGS / "enterprise-attack.json").read_text())["objects"]
        stix.write_text(json.dumps({ref["external_id"].lower(): o.get("name", "") for o in objs
                                    if o.get("type") == "attack-pattern" for ref in o.get("external_references", [])
                                    if ref.get("source_name") == "mitre-attack"}))
    names.update(json.loads(stix.read_text()))
    for m, c in COL.items():
        tally = {}
        for scen, g in df.groupby("scenario"):
            found = set().union(*map(S, g[c]))
            for code in gold_codes(scen)[m]:
                t = tally.setdefault(code, [0, 0])
                t[0] += 1
                t[1] += code in found
        rows = sorted(([k, names.get(k, ""), v[0], v[1], round(v[1] / v[0], 3)] for k, v in tally.items()),
                      key=lambda x: (x[4], -x[2]))
        pd.DataFrame(rows, columns=["code", "name", "n_scenarios_in_gold", "n_found_by_any_arm", "find_rate"]) \
            .to_csv(out_dir / f"gaps_{m}.csv", index=False)


def main(model: str, split: str):
    df = pd.read_csv(RESULTS / model / "scores.csv")
    df = df[df.scenario.isin(data.splits()[split])]
    out_dir = RESULTS / model
    res = {"label": "EXPLORATORY (post-registration)", "model": model, "split": split}
    for rep in sorted(df.rep.unique()):
        ps = per_scenario(df, rep)
        ps.to_csv(out_dir / f"explore_{rep}_{split}.csv")
        r = {"tost_cross_vs_monoEN_cwe": tost(ps.k4_cross_cwe, ps.k4_mono_EN_cwe),
             "tost_cross_vs_monoEN_att": tost(ps.k4_cross_att, ps.k4_mono_EN_att),
             "sizematched_cross_vs_monoEN": holm({m: wilcoxon(ps[f"sm_cross_{m}"], ps[f"sm_monoEN_{m}"]) for m in COL}),
             "kcurve_means": {c: round(float(ps[c].mean()), 4) for c in ps.columns if c.startswith("k")}}
        res[rep] = r
    if {"R1", "R2", "R3"} <= set(df.rep):
        rd = rep_diversity(df)
        rd.to_csv(out_dir / f"explore_repmix_{split}.csv")
        res["repmix_vs_R1x3"] = holm({f"{L}_{m}": wilcoxon(rd[f"repmix_{L}_{m}"], rd[f"R1x3_{L}_{m}"])
                                      for L in LANGS for m in COL})
    gap_list(df, out_dir)
    (out_dir / f"explore_{split}.json").write_text(json.dumps(res, indent=1, default=float))
    print(json.dumps(res, indent=1, default=float))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gpt-4.1-mini-2025-04-14")
    ap.add_argument("--split", default="dev")
    a = ap.parse_args()
    main(a.model, a.split)
