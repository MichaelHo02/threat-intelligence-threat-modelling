"""Write analysis numbers into LaTeX for the paper: output/paper/generated/{results.tex, tab_rq1.tex, tab_rq3.tex}.

main.tex reads a value with \\res{key}. A key that has not been generated renders as a red [TBD: key].
Run after: score.py, analyze.py --split S, explore.py --split S, (optionally) validity.py --split S.
Usage: python fill_paper.py --split test
"""
import argparse
import json
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
RESULTS = HERE.parent / "results"
GEN = HERE.parent / "output" / "paper" / "generated"
MAIN = "gpt-4.1-mini-2025-04-14"
REPL = "gpt-4.1-2025-04-14"
LANG_NAME = {"EN": "English", "ZH": "Chinese", "RU": "Russian", "VI": "Vietnamese"}


def pp(x):  # proportion -> percentage points string, typographic minus
    return f"{100 * x:+.1f}".replace("-", "$-$") if x == x else "n/a"


def pct(x):
    return f"{100 * x:.1f}" if x == x else "n/a"


def pval(p):
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def test_macros(prefix, t, out):
    out[f"{prefix}Delta"] = pp(t["mean_diff"])
    out[f"{prefix}Abs"] = f"{abs(100 * t['mean_diff']):.1f}"
    out[f"{prefix}CI"] = f"[{pp(t['ci95'][0])}, {pp(t['ci95'][1])}]"
    if "p_holm" in t:
        out[f"{prefix}P"] = pval(t["p_holm"])
    if "p" in t:
        out[f"{prefix}Praw"] = pval(t["p"])
    if "rank_biserial" in t:
        out[f"{prefix}RB"] = f"{t['rank_biserial']:+.2f}".replace("-", "$-$")


def main(split):
    global GEN
    if split != "test":  # only test-split numbers may reach the paper
        GEN = GEN.with_name(f"generated_{split}")
    GEN.mkdir(parents=True, exist_ok=True)
    m = {}
    an = json.loads((RESULTS / MAIN / f"analysis_R1_{split}.json").read_text())
    m["nScen"], m["nOut"] = str(an["n_scenarios"]), str(an["n_outputs"])
    rq2 = an["RQ2"]
    test_macros("prim", rq2["cross_vs_monoEN_cwe (primary)"], m)
    test_macros("att", rq2["cross_vs_monoEN_att"], m)
    test_macros("avgCwe", rq2["cross_vs_monoAVG_cwe"], m)
    means = an["RQ2_means"]
    for k in ["cross_cwe", "mono_EN_cwe", "cross_att", "mono_EN_att", "cross_cwe_size", "mono_EN_cwe_size"]:
        m[k.replace("_", "")] = f"{means[k]:.1f}" if "size" in k else pct(means[k])
    sz = an["RQ2_size_check"]["cross_cwe_size - monoEN_cwe_size"]
    m["sizeCI"] = "[" + ", ".join(f"{v:+.1f}".replace("-", "$-$") for v in sz["ci95"]) + "]"
    for L in ["RU", "ZH", "VI"]:
        m[f"mono{L}cwe"], m[f"mono{L}att"] = pct(means[f"mono_{L}_cwe"]), pct(means[f"mono_{L}_att"])
        m[f"mono{L}cwesize"] = f"{means[f'mono_{L}_cwe_size']:.1f}"
    m["monoENatt"] = pct(means["mono_EN_att"])
    m["sizeDelta"] = f"{an['RQ2_size_check']['cross_cwe_size - monoEN_cwe_size']['mean_diff']:+.1f}".replace("-", "$-$")
    test_macros("prec", an["RQ2_size_check"]["cross_cwe_prec - monoEN_cwe_prec"], m)
    test_macros("inv", an["RQ2_invalid_noninferiority"], m)
    m["invNonInf"] = "met" if an["RQ2_invalid_noninferiority"]["ci95"][1] < 0.05 else "not met"
    m["friedmanCwe"] = pval(an["RQ1"]["friedman_cwe"]["p"])
    m["friedmanAtt"] = pval(an["RQ1"]["friedman_att"]["p"])
    r4 = an["RQ4"]
    m["jacWithin"], m["jacCross"] = f"{r4['within_lang_jaccard']:.3f}", f"{r4['cross_lang_jaccard']:.3f}"
    m["jacP"] = pval(r4["test"]["p"])

    # RQ1 table
    srl = an["single_run_by_lang"]
    rows = []
    for L in ["EN", "ZH", "RU", "VI"]:
        s = srl[L]
        rows.append(f"{LANG_NAME[L]} & {pct(s['cwe'])} & {pct(s['att'])} & {pct(s['owasp'])} & {s['n_threats']:.1f} & "
                    f"{pct(s['parse_ok'])} & {pct(s['invalid_id_rate'])} \\\\")
    sc = pd.read_csv(RESULTS / MAIN / "scores.csv")
    from data import splits
    sc = sc[(sc.rep == "R1") & sc.scenario.isin(splits()[split])]
    strict = sc.groupby("lang").parse_strict.mean()
    rows = [r.replace(" \\\\", "") for r in rows]
    rows = [f"{r.rsplit(' & ', 2)[0]} & {pct(strict[L])} & {r.rsplit(' & ', 1)[1]} \\\\"
            for r, L in zip(rows, ["EN", "ZH", "RU", "VI"])]
    (GEN / "tab_rq1.tex").write_text(
        "\\begin{tabular}{lcccccc}\n\\toprule\nLanguage & CWE rec. & ATT\\&CK rec. & OWASP rec. & Threats/output & "
        "Strict JSON & Invalid IDs \\\\\n\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\n\\end{tabular}\n")

    # RQ3 table
    if "RQ3_means" in an:
        r3 = pd.DataFrame(an["RQ3_means"])
        REP_NAME = {"R1": "Direct JSON", "R2": "Prose then JSON", "R3": "Attack trees"}
        lines = [f"{REP_NAME[rep]} & {LANG_NAME[l]} & {pct(c)} & {pct(a)} & {n:.1f} & {pct(p)} \\\\"
                 for rep, l, c, a, n, p in zip(r3.rep, r3.lang, r3.cwe, r3.att, r3.n_threats, r3.parse_strict)]
        (GEN / "tab_rq3.tex").write_text(
            "\\begin{tabular}{llcccc}\n\\toprule\nFormat & Language & CWE rec. & ATT\\&CK rec. & Threats/output & Strict JSON \\\\\n"
            "\\midrule\n" + "\n".join(lines) + "\n\\bottomrule\n\\end{tabular}\n")
        for rep in ["R1", "R2", "R3"]:
            m[f"strict{rep}"] = pct(r3[r3.rep == rep].parse_strict.mean())
            m[f"threats{rep}"] = f"{r3[r3.rep == rep].n_threats.mean():.1f}"
            m[f"cwe{rep}"] = pct(r3[r3.rep == rep].cwe.mean())
        sig = [k for k, v in an["RQ3"].items() if v["p_holm"] < 0.05]
        m["rqThreeSig"] = ", ".join(k.replace("_", " ") for k in sig) if sig else "none"

    # exploratory
    ex_path = RESULTS / MAIN / f"explore_{split}.json"
    if ex_path.exists():
        ex = json.loads(ex_path.read_text())["R1"]
        t = ex["tost_cross_vs_monoEN_cwe"]
        m["tostP"], m["tostEq"] = pval(t["p_tost"]), "equivalent" if t["equivalent"] else "not equivalent"
        m["tostCI"] = f"[{pp(t['ci90'][0])}, {pp(t['ci90'][1])}]"
        km = ex["kcurve_means"]
        m["kOneEN"], m["kFourEN"] = pct(km["k1_mono_EN_cwe"]), pct(km["k4_mono_EN_cwe"])
        m["kTwoEN"], m["kThreeEN"] = pct(km["k2_mono_EN_cwe"]), pct(km["k3_mono_EN_cwe"])
        m["kOneENatt"], m["kFourENatt"] = pct(km["k1_mono_EN_att"]), pct(km["k4_mono_EN_att"])
        test_macros("smCwe", ex["sizematched_cross_vs_monoEN"]["cwe"], m)
        test_macros("smAtt", ex["sizematched_cross_vs_monoEN"]["att"], m)
        exa = json.loads(ex_path.read_text())
        for rep in ["R2", "R3"]:
            if rep in exa:
                test_macros(f"sm{rep}Cwe", exa[rep]["sizematched_cross_vs_monoEN"]["cwe"], m)
                test_macros(f"sm{rep}Att", exa[rep]["sizematched_cross_vs_monoEN"]["att"], m)
                m[f"rawCross{rep}"] = pp(exa[rep]["tost_cross_vs_monoEN_cwe"]["mean_diff"])
                m[f"rawCross{rep}Abs"] = f"{abs(100 * exa[rep]['tost_cross_vs_monoEN_cwe']['mean_diff']):.1f}"
                tr = exa[rep]["tost_cross_vs_monoEN_cwe"]
                m[f"rawCross{rep}CI"] = f"[{pp(tr['ci90'][0])}, {pp(tr['ci90'][1])}]"
                m[f"rawCross{rep}Tost"] = pval(tr["p_tost"])
    # TOST sensitivity to the equivalence margin (margin chosen after the primary result was known)
    pcsv = RESULTS / MAIN / f"explore_R1_{split}.csv"
    if pcsv.exists():
        import explore
        ps = pd.read_csv(pcsv)
        for name, mg in [("Two", 0.02), ("Three", 0.03), ("Four", 0.04), ("Five", 0.05)]:
            r = explore.tost(ps.k4_cross_cwe, ps.k4_mono_EN_cwe, margin=mg)
            m[f"tostM{name}"] = pval(r["p_tost"])
    gaps = RESULTS / MAIN / "gaps_cwe.csv"
    if gaps.exists():
        g = pd.read_csv(gaps)
        m["gapNever"], m["gapTotal"] = str(int((g.n_found_by_any_arm == 0).sum())), str(len(g))
        m["gapFindRate"] = pct(g.n_found_by_any_arm.sum() / g.n_scenarios_in_gold.sum())

    # GPT-4.1 replication of RQ2
    rp = RESULTS / REPL / f"analysis_R1_{split}.json"
    if rp.exists():
        ra = json.loads(rp.read_text())
        test_macros("rep", ra["RQ2"]["cross_vs_monoEN_cwe (primary)"], m)
        test_macros("repAtt", ra["RQ2"]["cross_vs_monoEN_att"], m)
        m["repJacWithin"], m["repJacCross"] = f"{ra['RQ4']['within_lang_jaccard']:.3f}", f"{ra['RQ4']['cross_lang_jaccard']:.3f}"
        m["repJacP"] = pval(ra["RQ4"]["test"]["p"])
        m["repSizeDelta"] = f"{ra['RQ2_size_check']['cross_cwe_size - monoEN_cwe_size']['mean_diff']:+.1f}".replace("-", "$-$")
        rex = RESULTS / REPL / f"explore_{split}.json"
        if rex.exists():
            rx = json.loads(rex.read_text())["R1"]
            m["repTostEq"] = "equivalent" if rx["tost_cross_vs_monoEN_cwe"]["equivalent"] else "not equivalent"
            m["repTostP"] = pval(rx["tost_cross_vs_monoEN_cwe"]["p_tost"])
            test_macros("repSmCwe", rx["sizematched_cross_vs_monoEN"]["cwe"], m)
            test_macros("repSmAtt", rx["sizematched_cross_vs_monoEN"]["att"], m)

    # token cost of the generation-matched pools (all API calls, incl. the prose-to-JSON formatting call)
    tok = []
    for f in (RESULTS / MAIN).glob("*/*.json"):
        if f.parent.name not in splits()[split]:
            continue
        r = json.loads(f.read_text())
        calls = [r[k]["usage"] for k in ("generation", "report", "format_call") if k in r]
        tok.append({"s": r["scenario"], "lang": r["lang"], "rep": r["rep"],
                    "inp": sum(u["prompt_tokens"] for u in calls), "out": sum(u["completion_tokens"] for u in calls)})
    tok = pd.DataFrame(tok)
    tok["tot"] = tok.inp + tok.out
    for rep in ["R1", "R2", "R3"]:
        x = tok[tok.rep == rep]
        en, cr = x[x.lang == "EN"][["out", "tot"]].sum(), x[["out", "tot"]].sum() / 4
        m[f"tokOut{rep}"] = pp(cr.out / en.out - 1)
        m[f"tokTot{rep}"] = pp(cr.tot / en.tot - 1)
    per = tok.groupby("rep").tot.mean()
    m["tokRtwoRatio"] = f"{per['R2'] / per['R1']:.1f}"
    m["lenientR1"] = pct(sc.parse_ok.mean())
    m["lenientMin"] = pct(sc.groupby("lang").parse_ok.mean().min())

    # validity judge
    vs = HERE.parent / "output" / "validity" / f"summary_{split}.csv"
    if vs.exists():
        v = pd.read_csv(vs).set_index("lang")
        for L in v.index:
            for lab in ["valid", "plausible", "invalid"]:
                m[f"val{L}{lab}"] = pct(v.loc[L, lab]) if lab in v.columns else "0.0"

    tex = "% generated by harness/fill_paper.py -- do not edit\n" + "\n".join(
        f"\\expandafter\\def\\csname res@{k}\\endcsname{{{v}}}" for k, v in sorted(m.items()))
    (GEN / "results.tex").write_text(tex + "\n")
    print(f"{len(m)} values -> {GEN / 'results.tex'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test")
    main(ap.parse_args().split)
