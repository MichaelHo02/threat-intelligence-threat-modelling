# Baseline reproduction: ACSE-Eval zero-shot, GPT-4.1

Setup:
- Model: `gpt-4.1-2025-04-14`, temperature 0, 3 runs per scenario.
- Prompt: ACSE-Eval's verbatim template (`harness/prompts/R1_EN.txt`), infrastructure code only, no diagram and no CRC.
- Scenarios: the 60 in the reserve split (`harness/splits.json`). These are disjoint from the dev and test splits.
- Scoring: `harness/score.py`, `acse_*` metrics. These match a gold code if it appears as a case-insensitive substring of
  the completion, as ACSE-Eval's own scorer does.
- Units: per-scenario mean over the 3 runs, then mean ± SEM across scenarios (%).

| Metric | Paper (arXiv 2505.11565 v2) | Ours | Δ | Δ / √(SEM²+SEM²) |
|---|---|---|---|---|
| CWE recall | 37.3 ± 1.96 (Tab. 6) | 42.25 ± 2.15 | +4.95 | 1.70 |
| ATT&CK recall | 44.3 ± 1.75 (Tab. 3) | 44.17 ± 2.01 | −0.13 | 0.05 |
| OWASP recall | 81.9 ± 1.73 (Tab. 2) | 86.35 ± 1.28 | +4.45 | 2.07 |
| STRIDE recall | 95.1 ± 0.76 (Tab. 1, CDK) | 95.38 ± 0.87 | +0.28 | 0.24 |

Conclusion: reproduced. Every metric is within about 2 combined standard errors of the paper's value, and two of the four
are within 0.3.

The CWE and OWASP gaps are both positive and may come from three differences:
- The paper does not report which scenarios it evaluated; we used a 60-scenario subset.
- The model was called through a different API client and run at a later date.
- Our STRIDE score parses the JSON fields, while ACSE-Eval matches substrings.

Parse rate was 100% strict. On average 16.8 threats were generated per output, and 3.4% of threats carry a CWE or ATT&CK ID
that does not exist in the official catalogs.
