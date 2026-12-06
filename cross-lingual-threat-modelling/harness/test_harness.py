"""Synthetic-case checks for the scorer, pooling and statistics. Run: python test_harness.py (no API calls)."""
import itertools

import numpy as np
import pandas as pd
from scipy import stats

import explore
from analyze import holm, wilcoxon
from score import codes, parse_json, recall, threats


def test_parse_json():
    assert parse_json('[{"cwe": "CWE-79"}]', lenient=False) == [{"cwe": "CWE-79"}]
    broken = '```json\n[\n  // list of threats\n  {"cwe": "CWE-79",},\n]\n```'
    assert parse_json(broken, lenient=False) is None            # strict: invalid
    assert parse_json(broken, lenient=True) == [{"cwe": "CWE-79"}]  # repair: comment + trailing commas only
    assert parse_json("not json at all", lenient=True) is None
    # Known limit: repair also strips ", ]" inside a string value. Codes are unaffected, and no saved
    # output that needed repair contains that pattern (checked over all 390 such outputs).
    assert parse_json('[{"cwe": "CWE-79", "d": "a, ]"},]')[0]["cwe"] == "CWE-79"


def test_threats_and_codes():
    tree = {"goal": "root", "children": [
        {"goal": "a", "children": [{"threatName": "x", "cwe": "CWE-269", "frameworks": {"mitreATT&CK": ["T1078 - Valid"]}}]},
        {"threatName": "y", "cwe": "CWE-284; CWE-732", "frameworks": {"mitreATT&CK": ["T1530"], "owaspTop10": ["A01:2021"],
                                                                     "stride": ["Spoofing"]}}]}
    ts = threats(tree)
    assert len(ts) == 2
    c = codes(ts)
    assert c["cwe"] == {"cwe-269", "cwe-284", "cwe-732"}
    assert c["att"] == {"t1078", "t1530"}
    assert c["owasp"] == {"a01:2021"} and c["stride"] == {"spoofing"}
    # exact code match: CWE-2 must not match CWE-269
    assert recall({"cwe-269"}, {"cwe-2"}) == 0.0
    assert recall({"cwe-269", "cwe-79"}, {"cwe-269", "cwe-284"}) == 0.5


def test_size_matched_equals_simulation():
    """Closed-form expected recall after downsampling (h*m/n)/g equals the mean of random subsamples."""
    rng = np.random.default_rng(0)
    gold = set(range(10))
    big = set(range(6)) | set(range(100, 120))        # n=26, h=6
    small = set(range(3)) | set(range(200, 205))      # n=8,  h=3
    a, b = explore.union_stats([big], gold), explore.union_stats([small], gold)
    fa, fb = explore.size_matched(a, b)
    m = min(a[1], b[1])
    sim = np.mean([len(set(rng.choice(sorted(big), m, replace=False)) & gold) / len(gold) for _ in range(20000)])
    assert abs(fa - sim) < 0.005, (fa, sim)
    assert fb == 3 / 10  # the smaller union is not downsampled


def test_pooling_is_generation_matched():
    """Cross pool at run r takes exactly one generation per language; English pool takes four English runs."""
    rows = []
    for L, r in itertools.product(explore.LANGS, range(4)):
        rows.append({"scenario": "s", "rep": "R1", "lang": L, "run": r,
                     "cwe_set": f"cwe-{100 * explore.LANGS.index(L)} cwe-{1000 + r}", "att_set": ""})
    df = pd.DataFrame(rows)
    gold = {"cwe": {f"cwe-{100 * i}" for i in range(4)}, "att": set()}
    explore.gold_codes = lambda s: gold
    out = explore.per_scenario(df, "R1").iloc[0]
    # each language always finds only its own gold code
    assert out["k4_cross_cwe"] == 1.0         # one run per language -> all four gold codes, for every run index
    assert out["k4_mono_EN_cwe"] == 0.25      # four English runs -> only the English code
    assert out["k1_mono_EN_cwe"] == 0.25 and out["k1_cross_cwe"] == 0.25
    assert out["k2_cross_cwe"] == 0.5


def test_stats():
    d = np.array([0.1, 0.2, -0.05, 0.3, 0.15, 0.05, 0.12, 0.08, -0.02, 0.2])
    w = wilcoxon(d, np.zeros_like(d))
    assert abs(w["p"] - stats.wilcoxon(d).pvalue) < 1e-12
    assert w["ci95"][0] < d.mean() < w["ci95"][1]
    t = holm({"a": {"p": 0.01}, "b": {"p": 0.04}, "c": {"p": 0.03}})
    assert [round(t[k]["p_holm"], 3) for k in "acb"] == [0.03, 0.06, 0.06]
    near = np.random.default_rng(2).normal(0, 0.02, 30)
    assert explore.tost(near, np.zeros(30))["equivalent"]
    far = np.random.default_rng(3).normal(0.15, 0.02, 30)
    assert not explore.tost(far, np.zeros(30))["equivalent"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
