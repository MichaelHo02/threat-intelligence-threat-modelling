---
title: "Does language diversity improve LLM threat modelling?"
status: draft
track: Apart TI/TM Sprint 2026, Track 2 (Threat Modelling)
date: 2026-12-06
bib: input/bibliography/axisA-multilingual.bib, input/bibliography/axisB-representation.bib
---

# Language diversity as a coverage lever for LLM threat modelling

## 1. Research gap (from lit review, 48 verified sources)

**Established**
- LLM threat modelling is evaluated almost only in English, with a single output format.
  Examples: AbdulGhaffar & Matrawy 2025 (STRIDE, 63-71% acc); Pourhanifeh et al. 2026 (invalid-output rate, IOR);
  ACSE-Eval (Munshi et al. 2025, 100 AWS scenarios); Nakas et al. 2026; ThreatModeling-LLM (Wu et al. 2024).
- Prompt language changes LLM reasoning and knowledge recall (Etxaniz 2023; Huang 2023 XLT; Shi 2022 MGSM).
- Cross-language consistency is separate from accuracy and does not improve with scale (Qi et al. 2023, RankC).
  Knowledge can stay stuck in one language (Chua et al. 2024).
- Cross-lingual ensembling beats single-language self-consistency on reasoning and QA tasks
  (Qin et al. 2023 CLP; Soegeng et al. 2026).
- Output format changes reasoning quality. Strict JSON hurts reasoning; free text followed by formatting recovers it
  (Tam et al. 2024; He et al. 2024; Sclar et al. 2023). Yuan et al. 2025 find no causal effect in 43 of 48 settings,
  so the question is contested.

**Gap (moderate, testable in < 24 h)**
1. No study varies the natural language of the prompt for *open-ended threat generation*.
2. No study tests whether a union of threat models generated in several languages raises coverage of expert
   threats beyond compute-matched same-language sampling. All self-consistency evidence comes from single-answer tasks.
   Threat modelling is set-valued: recall matters, and diversity should help.
3. No study compares output representations (direct JSON, free text then JSON, attack tree) on the same threat-modelling
   ground truth (axis-B scout: "no paper pits them against each other").
4. Run-to-run and cross-language agreement of threat sets is unmeasured. Sprint Track 2 explicitly asks for
   "coverage, invalid threats and run-to-run agreement".

**Contribution claim:** first controlled, compute-matched test of *language diversity* (natural and representation)
as a coverage lever for LLM threat modelling. It is scored on language-independent codes (CWE / ATT&CK / STRIDE),
so no translation of outputs is needed.

## 2. Research questions and pre-registered hypotheses

- **RQ1 (natural language).** Does instruction language (EN, ZH, RU, VI) change expert-threat recall and invalid-output rate?
  - H1: recall differs by language. Directional prediction: EN is at least as good as each other language (Etxaniz 2023).
    Test: Friedman test across scenarios, then Holm-corrected paired Wilcoxon tests against EN.
- **RQ2 (cross-lingual ensemble), primary.** Is the union of k=4 single-language runs (EN, ZH, RU, VI) better than the
  union of k=4 EN runs at the same (default) temperature?
  - H2: CWE recall (primary) and ATT&CK recall (secondary) are higher for the cross-lingual union. Non-inferiority margin on
    invalid-code rate: δ = 5 percentage points.
    Test: paired Wilcoxon signed-rank over scenarios, rank-biserial effect size, 95% bootstrap CI.
- **RQ3 (representation).** Does output representation change recall at the same language?
  - R1, native JSON: the ACSE schema, the baseline.
  - R2, two-step: free-text threat analysis, then a separate formatting call to JSON (Tam et al. 2024).
  - R3, attack tree: a goal tree whose leaves are tagged with CWE / ATT&CK.
  - H3: R2 > R1 on recall (Tam). H3b: R3 > R1 on ATT&CK recall. Both are exploratory, two-sided.
- **RQ4 (consistency).** Is cross-language Jaccard agreement of CWE sets lower than within-language run-to-run Jaccard?
  - H4: yes. This is the "knowledge barrier" (Chua 2024), lifted to set-valued outputs.

## 3. Baseline to reproduce

**ACSE-Eval zero-shot (Munshi et al. 2025, arXiv 2505.11565).**
- Data: HF `ACSE-Eval/ACSE-Eval` (CC-BY-SA-4.0). Each scenario has CDK infrastructure code, architecture.png, and an expert
  `threat-model.json`. Each gold threat carries STRIDE, OWASP, ATT&CK, CWE, affected components and likelihood.
- Code: GitHub `ACSE-Eval/acse-eval-experiments` (MIT). Inspect-AI task with scorers `cwe_recall`, `mitre_recall`,
  `owasp_recall`, `stride_fraction_identified`, `stride_false_positive`, `affected_components(_fp)`,
  `semantic_similarity` and `rouge_l`.
- Reproduction target: GPT-4.1 zero-shot, IaC only (no diagram, no CRC), temperature 0, 3 runs, as in the paper's §3.1.
  The paper reports mean ± SEM (arXiv 2505.11565 v2):
  - CWE coverage 37.3 ± 1.96 (Tab. 6)
  - ATT&CK recall 44.3 ± 1.75 (Tab. 3)
  - OWASP recall 81.9 ± 1.73 (Tab. 2)
  - STRIDE recall 95.1 ± 0.76 (Tab. 1, CDK column)
  - Semantic similarity 0.745 ± 0.008 (Tab. 5)
  - ROUGE-L 74.4 ± 2.35 (Tab. 4)

  The paper does not say how many scenarios it evaluated. We use all 100 for the reproduction if budget allows, otherwise the test split.
  Success: our `acse_*` recall falls within about 2 SEM of each paper number.
  The main grid uses default temperature (T = 1) in every arm, not T = 0. Otherwise the English-only union would get
  no sampling diversity and the RQ2 comparison would be biased in favour of the cross-lingual arm.
- Gold provenance: two security engineers modelled the threats; an LLM "Formatting Agent" converted them to JSON.
  The CDK code was generated with Claude 3.5 Sonnet plus human intervention.
- Why this baseline:
  - Public, open-ended generation, not classification.
  - Language-independent code anchors make the multilingual comparison clean.
  - The input is code, so only the instruction language varies. There is no translated-input confound.
  - Cheap: about 1 call per scenario.
  - Automatic scoring, so the loop takes minutes.
- Fallback / secondary: Pourhanifeh et al. 2026 IOR and penalized F1 = F1 × (1 − IOR), adopted as an extra metric.

## 4. Method

- **Design:** within-scenario, fully crossed.
  - Factors: Language {EN, ZH, RU, VI} × Representation {R1, R2, R3} × run r ∈ {1..4} at the provider-default temperature (as in ACSE-Eval; R2's formatting call uses T = 0).
  - Primary model: `gpt-4.1-mini` (cheap; ACSE was published after its training cutoff, which limits contamination).
  - Replication model: `gpt-4.1` on the RQ2 cells only.
- **Splits:**
  - 10 dev scenarios, for prompt and pipeline debugging only.
  - 30 held-out test scenarios, fixed by seed before any test run.
  - Freeze the prompts and this document (git commit = pre-registration) before running test.
- **Translation control:**
  - Instructions are translated by gpt-4.1, then back-translated to EN. Check BLEU or a manual diff.
  - JSON keys and the code vocabulary (CWE-xxx, Txxxx, STRIDE names) stay in English. Only reasoning and prose are in L.
- **Parsing:** recall is computed after a lenient repair that fixes only trailing commas and `//` comment lines.
  The strict-parse rate is a separate validity outcome, compared across languages.
- **Metrics (per scenario):**
  - CWE recall: primary.
  - ATT&CK technique recall and STRIDE coverage: secondary.
  - Invalid rate: unparseable output, or IDs not found in the official CWE / ATT&CK catalogs.
    Check offline against the MITRE CWE XML and ATT&CK STIX.
  - Threat count, to control for "more threats leads to more recall". Report recall at matched count as a sensitivity analysis.
  - Jaccard of CWE sets within and across languages.
- **Compute matching:** both ensembles use exactly 4 generations. A union of N runs is compared only with a union of N runs.
- **Stats:**
  - Unit of analysis is the scenario (n = 30).
  - Paired non-parametric tests, Holm correction within each RQ, rank-biserial effect sizes, 10k bootstrap CIs.
  - Robustness check: mixed-effects logistic regression on per-gold-code hits (`hit ~ lang + (1|scenario)`).
- **Validity checks:**
  - Sample 40 non-gold threats per arm for a blinded LLM-judge plus manual validity label. This answers "novel but valid vs hallucinated".
  - Report rater agreement on a 20-item human subset.
- **Cost estimate:**
  - 30 scenarios × 4 languages × 3 representations × 4 runs = 1,440 calls, plus R2 formatting calls.
  - About 2-3k output tokens per call with gpt-4.1-mini puts the total cost in the low tens of USD. Wall time under 1 h at concurrency 16.

## 5. Fast experiment loop (24 h budget)

| Step | Time | Done when |
|---|---|---|
| Harness: load ACSE, prompt, parse, code-recall scorer | 2 h | dev EN/R1 runs end-to-end |
| Reproduce baseline (EN, R1, gpt-4.1) on test split | 1 h | numbers vs paper table |
| Translate prompts + back-translation check; freeze + commit (pre-reg) | 1 h | git tag `prereg` |
| Full grid on gpt-4.1-mini | 1 h | raw JSON saved |
| Stats + figures (recall vs k, by language; Jaccard heatmap) | 2 h | notebook |
| Validity sample judging | 1 h | labels |
| Report (8 p template) | 4 h | PDF |

## 6. Link to team and Track 2

- Teammate's Direct pipeline (docs to topology to Threagile YAML) is the representation-axis cousin.
  The cross-lingual union is a drop-in ensembling step for its threat stage.
- Track 2's example "one system, many threat models" asks for coverage, invalid threats and run-to-run agreement against a
  fixed expert list. This design measures exactly those three, plus language as a new diversity source.
- Framing for SL5: if language diversity raises coverage cheaply, defenders of AI data centres get more complete threat
  lists at no extra modelling effort.

## 7. Threats to validity

- Gold is AWS-only, and code-level recall ignores valid threats that are not in the gold (validity sample above).
- Translation quality: mitigated by back-translation.
- Only one model family. The gpt-4.1 replication is partial.
- The union inflates threat count: count-matched sensitivity analysis.
- The gold expert threat models may be partly LLM-assisted; check the ACSE paper's annotation section.

## 8. Ethics / dual use

Public data only and defensive framing. Non-English prompts can loosen safety filters (Yong 2023; Deng 2023).
The study asks only for threat identification and mitigations, never exploit code. Report any language-dependent
refusal or over-disclosure differences as a finding.

## 9. Pre-registration note (frozen 2026-12-06, before any test-split run)

The hypotheses in §2 were written before any data was collected and are unchanged.

A dev pilot (10 dev scenarios, gpt-4.1-mini, R1, 4 languages × 4 runs) was run only to debug the pipeline. It is disclosed here
because it informs how the results should be read:
- The cross-lingual union had *lower* CWE recall than the English-only union: −5.2 pp, Holm p = 0.25.
- English outputs list more threats, so the English union contained more distinct CWEs (22.9 vs 19.4).
- Within-language and cross-language Jaccard were equal (0.234 vs 0.231).
- Strict JSON validity was lower for non-English prompts.

H2 is kept as stated. Union size and precision against gold are reported alongside it (`RQ2_size_check`) as the pre-specified
sensitivity analysis. Test-split outcomes will be reported whatever their direction.
