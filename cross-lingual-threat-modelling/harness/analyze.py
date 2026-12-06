"""Pre-registered analyses (see input/ideas/language-diversity-threat-modelling-design.md).

Unit of analysis = scenario. Paired, non-parametric tests; Holm correction within each RQ family;
rank-biserial effect size; 10k-resample bootstrap CI for the mean paired difference.

Usage: python analyze.py --model gpt-4.1-mini-2025-04-14 [--rep R1] [--split test]
"""
import argparse
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

import data

RESULTS = Path(__file__).parent.parent / "results"
LANGS = ["EN", "ZH", "RU", "VI"]
METRICS = {"cwe": "cwe_set", "att": "att_set", "owasp": "owasp_set"}
rng = np.random.default_rng(0)


def S(x) -> set:
    return set(x.split()) if isinstance(x, str) and x else set()


def wilcoxon(a, b) -> dict:
    d = np.asarray(a, float) - np.asarray(b, float)
    d = d[~np.isnan(d)]
    nz = d[d != 0]
    res = {"n": len(d), "mean_diff": float(d.mean()) if len(d) else np.nan}
    boots = rng.choice(d, (10000, len(d))).mean(1) if len(d) else np.array([np.nan])
    res["ci95"] = [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]
    if len(nz) < 1:
        return res | {"p": 1.0, "rank_biserial": 0.0}
    ranks = stats.rankdata(np.abs(nz))
    wp, wm = ranks[nz > 0].sum(), ranks[nz < 0].sum()
    p = stats.wilcoxon(nz).pvalue if len(nz) > 1 else 1.0
    return res | {"p": float(p), "rank_biserial": float((wp - wm) / (wp + wm))}


def holm(tests: dict) -> dict:
    keys = sorted(tests, key=lambda k: tests[k]["p"])
    m, run = len(keys), 0.0
    for i, k in enumerate(keys):
        run = max(run, min(1.0, (m - i) * tests[k]["p"]))
        tests[k]["p_holm"] = run
    return tests


def union_recall(rows: pd.DataFrame, gold: dict, col: str, key: str) -> tuple[float, int, float]:
    u = set().union(*map(S, rows[col]))
    g = gold[key]
    rec = len(u & g) / len(g) if g else np.nan
    prec = len(u & g) / len(u) if u else np.nan
    return rec, len(u), prec


def main(model: str, rep: str, split: str):
    df = pd.read_csv(RESULTS / model / "scores.csv")
    df = df[(df.rep == rep) & df.scenario.isin(data.splits()[split])]
    from score import gold_codes
    out = {"model": model, "rep": rep, "split": split, "n_scenarios": int(df.scenario.nunique()),
           "n_outputs": len(df), "parse_rate": float(df.parse_ok.mean())}

    # Descriptives per language (single run)
    out["single_run_by_lang"] = df.groupby("lang")[["cwe", "att", "owasp", "stride", "acse_cwe", "n_threats",
                                                     "invalid_id_rate", "parse_ok"]].mean().round(4).to_dict("index")

    # RQ1: language main effect on single-run recall
    per = df.groupby(["scenario", "lang"])[["cwe", "att"]].mean().unstack("lang")
    rq1 = {}
    for m in ["cwe", "att"]:
        t = per[m][LANGS].dropna()
        rq1[f"friedman_{m}"] = {"p": float(stats.friedmanchisquare(*[t[l] for l in LANGS]).pvalue), "n": len(t)}
        pair = holm({f"{l}_vs_EN": wilcoxon(t[l], t["EN"]) for l in LANGS[1:]})
        rq1[f"pairwise_{m}"] = pair
    out["RQ1"] = rq1

    # RQ2: compute-matched ensembles (k=4). mono_L = 4 runs of L; cross_r = run r of each language.
    rows = []
    for scen, g in df.groupby("scenario"):
        gold = gold_codes(scen)
        r = {"scenario": scen}
        for m, col in METRICS.items():
            for L in LANGS:
                r[f"mono_{L}_{m}"], r[f"mono_{L}_{m}_size"], r[f"mono_{L}_{m}_prec"] = union_recall(g[g.lang == L], gold, col, m)
            crosses = [union_recall(g[g.run == k], gold, col, m) for k in sorted(g.run.unique())
                       if set(g[g.run == k].lang) == set(LANGS)]
            r[f"cross_{m}"], r[f"cross_{m}_size"], r[f"cross_{m}_prec"] = (np.mean([c[i] for c in crosses]) for i in range(3))
            r[f"monoavg_{m}"] = np.mean([r[f"mono_{L}_{m}"] for L in LANGS])
            r[f"monoavg_{m}_size"] = np.mean([r[f"mono_{L}_{m}_size"] for L in LANGS])
        rows.append(r)
    ens = pd.DataFrame(rows).set_index("scenario")
    ens.to_csv(RESULTS / model / f"ensembles_{rep}_{split}.csv")
    rq2 = {
        "cross_vs_monoEN_cwe (primary)": wilcoxon(ens.cross_cwe, ens.mono_EN_cwe),
        "cross_vs_monoEN_att": wilcoxon(ens.cross_att, ens.mono_EN_att),
        "cross_vs_monoAVG_cwe": wilcoxon(ens.cross_cwe, ens.monoavg_cwe),
        "cross_vs_monoAVG_att": wilcoxon(ens.cross_att, ens.monoavg_att),
    }
    out["RQ2"] = holm(rq2)
    out["RQ2_means"] = ens[[c for c in ens.columns if not c.endswith("_prec")]].mean().round(4).to_dict()
    out["RQ2_size_check"] = {"cross_cwe_size - monoEN_cwe_size": wilcoxon(ens.cross_cwe_size, ens.mono_EN_cwe_size),
                             "cross_cwe_prec - monoEN_cwe_prec": wilcoxon(ens.cross_cwe_prec, ens.mono_EN_cwe_prec)}
    inv = df.groupby(["scenario", "lang"]).invalid_id_rate.mean().unstack()
    out["RQ2_invalid_noninferiority"] = wilcoxon(inv[LANGS].mean(1), inv["EN"])  # margin: +0.05

    # RQ4: within- vs cross-language Jaccard of CWE sets
    def jac(a, b):
        return len(a & b) / len(a | b) if a | b else np.nan
    jw, jx = [], []
    for scen, g in df.groupby("scenario"):
        sets = {(r.lang, r.run): S(r.cwe_set) for r in g.itertuples()}
        w = [jac(sets[a], sets[b]) for a, b in itertools.combinations(sets, 2) if a[0] == b[0]]
        x = [jac(sets[a], sets[b]) for a, b in itertools.combinations(sets, 2) if a[0] != b[0]]
        jw.append(np.nanmean(w)), jx.append(np.nanmean(x))
    out["RQ4"] = {"within_lang_jaccard": float(np.nanmean(jw)), "cross_lang_jaccard": float(np.nanmean(jx)),
                  "test": wilcoxon(jw, jx)}

    # RQ3 (pre-registered in design doc §2, implemented here): representation effect, per language, single-run recall
    full = pd.read_csv(RESULTS / model / "scores.csv")
    full = full[full.scenario.isin(data.splits()[split])]
    if {"R1", "R2", "R3"} <= set(full.rep):
        rq3 = {}
        for L in LANGS:
            t = full[full.lang == L].groupby(["scenario", "rep"])[["cwe", "att"]].mean().unstack("rep")
            for m in ["cwe", "att"]:
                tt = t[m].dropna()
                rq3[f"{L}_R2_vs_R1_{m}"] = wilcoxon(tt["R2"], tt["R1"])
                rq3[f"{L}_R3_vs_R1_{m}"] = wilcoxon(tt["R3"], tt["R1"])
        out["RQ3"] = holm(rq3)
        out["RQ3_means"] = full.groupby(["rep", "lang"])[["cwe", "att", "n_threats", "parse_strict", "invalid_id_rate"]] \
            .mean().round(4).reset_index().to_dict("records")

    path = RESULTS / model / f"analysis_{rep}_{split}.json"
    path.write_text(json.dumps(out, indent=1, default=float))
    print(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gpt-4.1-mini-2025-04-14")
    ap.add_argument("--rep", default="R1")
    ap.add_argument("--split", default="dev")
    a = ap.parse_args()
    main(a.model, a.rep, a.split)
