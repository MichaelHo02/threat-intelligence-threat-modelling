# Mbaka architecture extraction pilot

Both methods used GPT-4.1 mini (2025-04-14) on the same prose-only GitHub scenario from the [Mbaka et al. study](https://doi.org/10.1016/j.cose.2025.104498). Primary gold contained four assets and one directed flow. A precommitted alternate contained a second flow.

| Run | Direct TP/FP/FN | AEVS TP/FP/FN | Directed micro-F1, direct / AEVS |
| --- | --- | --- | --- |
| Original schema | 0 / 0 / 1 | 0 / 0 / 1 | 0.00 / 0.00 |
| Exploratory flow-first schema | 1 / 0 / 0 | 0 / 5 / 1 | 1.00 / 0.00 |

The original run emitted no directed relationships in either arm. In the flow-first run, AEVS emitted three flows and two memberships unmatched by primary gold. Unmatched claims require separate support adjudication. With the two-flow alternate, the flow-first scores were 0.67 and 0.00.

The first real API response failed validation on the unary asset format. A shared formatting example repaired the run. One draw per schema order on a single development system leaves sampling variation unresolved. The held-out results are below.

## Reproduction pointers

- First failed attempt — commit 54163d8, run 7e54e41a-631c-4df6-9a53-c579ecec634f.
- Completed pilot — commit 1fb49a7, run 3f5165a7-04c8-4976-995b-5761671c75bf.
- Flow-first sensitivity — commit 048c88a, run 0aa94b47-c103-4104-80fa-3acf49cfcd49.

Review the gold scope, cross-method schema comparability, and how the single-system result is interpreted.

## Held-out outcomes

The frozen primary cohort contains ASSURED, TeaStore and ewolff, with 17 eligible assets and 17 directed flows. It has no recoverable trust boundaries or zone memberships.

| System | Direct relationship TP / FP / FN | AEVS relationship TP / FP / FN |
| --- | --- | --- |
| ASSURED | 0 / 2 / 5 | 0 / 0 / 5 |
| TeaStore | 2 / 6 / 5 | 0 / 0 / 7 |
| ewolff | 0 / 2 / 5 | 0 / 0 / 5 |
| Pooled | 2 / 10 / 15 | 0 / 0 / 17 |

Strict directed micro-F1 was 13.79% for direct and 0.00% for AEVS. All 3 AEVS packets were invalid after anchor truncation, so the scores do not establish comparative extraction quality with valid outputs. Direct asset precision/recall was 12.50%/23.53%. Of 38 distinct direct extras, source review found 30 supported, 5 unknown, 3 unsupported and 0 contradicted. Direct relationship F1 ranged from 0% to 18.18% when leaving one system out.

At the higher AEVS token limit, all 6 calls finished but all 3 packets still failed schema validation. A separate offline check retained 90/113 well-typed rows and found one exact gold flow (2.41% micro-F1). This diagnostic leaves the strict scores intact.

PiggyMetrics is a separate expansion. Primary directed counts were 0/6/3 for direct and 0/0/3 for invalid AEVS. The unblinded review of 32 direct extras found 17 identity matches, 7 supported additions, 4 unknown, 3 unsupported and 1 contradicted. The expansion is excluded from the primary cohort.

| Evidence | Experiment commit | Run ID |
| --- | --- | --- |
| Primary held-out cohort | `43282e4` | `87f1032e-fc36-4b64-a03d-37adec373700` |
| Source adjudication | `d3012ae` | `8f8c9469-d977-46f6-a28d-7f4a983f2b4e` |
| Token-cap sensitivity | `0dc43bd` | `8d9cf928-67af-43fc-aff0-dc953a017961` |
| PiggyMetrics expansion | `ce25a52` | `92d4084e-212a-41ad-a9f9-c28818d4570b` |

## Continue the benchmark

Set `OPENAI_API_KEY` and run from a clean checkout with no `aevs_native_outputs/` directory.

```sh
python3 -u research/run_mbaka_pilot.py --bundled
```

This runs nine scored systems with bundled inputs and frozen gold, including OWASP College Library and W3C Minimalist Web. See the [upstream notices](pilot/model_inputs/THIRD_PARTY_NOTICES.md). Use `--case <registry-id>` to select specific systems. Add `--native-grounding` to run the repaired method with its Mbaka validation gate. Each launch writes to `aevs_native_outputs/`. Move the existing output aside before a separate launch.

To run all 14 scored systems, set `ARCHITECTURE_PRIVATE_INPUT_DIR` to a directory containing the exact frozen packets for ASSURED, TeaStore, BigBlueButton, MediaStore and TEAMMATES, then replace `--bundled` with `--all-cases`. Obtain those five packets through the team's private channel or reconstruct them from the pinned source manifests. The registry under `pilot/` records the expected packet and span digests. The launcher validates all selected input and gold hashes before making any calls. The runner installs OpenAI Python SDK 1.109.1 and makes billable requests.

## Reviewer handoff

### Research question and sources

[Apart Research Track 2](https://apartresearch.com/sprints/threat-intelligence-threat-modelling-2026#:~:text=Threat%20modelling%20starts%20with%20a%20map) asks how much of a hand-written architecture model an agent can recover from public system documentation. The benchmark compares a single direct extraction call with the official anchor–extraction–verification–supplement pipeline, adapted to the same typed schema and using the same pinned GPT-4.1 mini. Read the [AEVS paper](https://doi.org/10.3390/computers15030178) for the method and the [exact upstream code revision](https://github.com/yyz-nbt/AEVS/tree/9c4a5b18eb48e1b7ad8fcd6956fcf95c73b527a7) for behavior. [Threagile](https://threagile.io/) is the sprint's example of a machine-readable target. This benchmark scores typed JSON facts.

| Case | Research source and reference | Local reconstruction |
| --- | --- | --- |
| Mbaka GitHub (dev) | [Mbaka et al. paper](https://doi.org/10.1016/j.cose.2025.104498), [authors' scenario handout](https://github.com/winniebahati/Analysis-materials-for-threat-validation/blob/d31395384c69badb85c96ae8aa3cb31936e98477/Material/K8%20and%20GitHub%20Scenraio%20descriptions.pdf) | [Bundled dev prose packet](pilot/model_inputs/mbaka-github-v1.json) |
| ASSURED | [Versioned paper](https://arxiv.org/abs/1807.05002v2), [Figure 2](https://arxiv.org/pdf/1807.05002v2#page=6) | [Source manifest](pilot/sources/assured-v2.json), [pinned reconstruction code](https://github.com/MichaelHo02/threat-intelligence-threat-modelling/blob/60538cb2988f9af682fd80e1d6bca618320606ed/research/architecture_assured_revised_candidate.py) |
| TeaStore | [TeaStore paper](https://doi.org/10.1109/MASCOTS.2018.00030), [ArDoCo benchmark paper](https://publikationen.bibliothek.kit.edu/1000151962/149528996), [pinned TeaStore source data](https://github.com/ArDoCo/Benchmark/tree/e60ddb2676358048131178c925e86a5b33ec38f2/teastore) | [Source manifest and reference scope](pilot/sources/ardoco-screen.json) |
| ewolff | [microSecEnD dataset and paper citation](https://github.com/tuhh-softsec/microSecEnD), [pinned ewolff prose](https://github.com/ewolff/microservice/blob/99d9d07d1b68285d2ceefd8a811f31788ee43d75/README.md) | [Source manifest](pilot/sources/microsecend-ewolff.json) |
| PiggyMetrics (separate expansion) | [Pinned microSecEnD DFD](https://github.com/tuhh-softsec/microSecEnD/tree/63653e09177b6d757eada4521f8bace8a8c20766/dataset/sqshq_piggymetrics), [pinned prose](https://github.com/sqshq/piggymetrics/blob/fd5ee3c555ea9cd6067eacf3f2a3e8b85fe4fe77/README.md) | [Source manifest](pilot/sources/microsecend-piggymetrics.json) |

### Scenario inventory and expansion

Five unique scenarios have run so far: Mbaka GitHub for development, ASSURED, TeaStore and ewolff for the primary held-out cohort, and PiggyMetrics as a separately scored expansion. Prompt variants, token-cap reruns and alternate gold views reuse those systems.

The source pools are larger than the scored cohort. [ArDoCo](https://github.com/ArDoCo/Benchmark/tree/e60ddb2676358048131178c925e86a5b33ec38f2) has five systems, including the scored TeaStore. [microSecEnD](https://github.com/tuhh-softsec/microSecEnD/tree/63653e09177b6d757eada4521f8bace8a8c20766/dataset) has 17 manually modelled microservice applications, including the scored ewolff and PiggyMetrics. Its diagrams need matching prose before they can become benchmark cases. [Mbaka’s handout](https://github.com/winniebahati/Analysis-materials-for-threat-validation/blob/d31395384c69badb85c96ae8aa3cb31936e98477/Material/K8%20and%20GitHub%20Scenraio%20descriptions.pdf) also contains Kubernetes, which shares a designed topology with its GitHub scenario and should not be counted as an independent held-out system.

- **MediaStore** has reconciled candidate gold for 10 assets and 4 prose-supported flows. The original excerpt’s reuse remains unresolved. A licensed author case is available for fresh annotation under the same topology group. [Candidate screen and source provenance](pilot/sources/ardoco-screen.json)
- **Spring PetClinic** remains a candidate. The screened README and manual DFD describe different versions, so align revisions before freezing gold. [Pinned DFD](https://github.com/tuhh-softsec/microSecEnD/tree/63653e09177b6d757eada4521f8bace8a8c20766/dataset/spring-petclinic_spring-petclinic-microservices)
- **Cyber Security Brunei’s worked example** is a candidate for trust-boundary coverage. It provides prose and a reference DFD with two explicit boundaries. It still needs independent annotation and source-reuse review. [Guide, section 3.6](https://www.csb.gov.bn/sites/default/files/downloads/Guidelines/GUIDELINE_TO_CYBER_THREAT_MODELLING_FOR_RISK_ASSESSMENT_FOR_CII_v2.0.pdf#page=15)

For the next round, aim for at least ten independently structured held-out systems. Add only cases with version-matched prose and a reference model, identify which facts are recoverable from prose, and freeze the expanded split before inference. Report the expansion separately from the existing three-system primary result.

### Where the pipeline fails and how to continue

1. Start with the [higher-cap experiment diff](https://github.com/MichaelHo02/threat-intelligence-threat-modelling/commit/0dc43bd55132a23ed21c8d19b0f88a6abd6e61f0) and the [review handoff with per-system results](https://github.com/MichaelHo02/threat-intelligence-threat-modelling/pull/1#issuecomment-7438377759). Clearing truncation exposed a schema failure downstream. ASSURED had 1 invalid unary asset row, TeaStore had 19 out-of-schema predicates, and ewolff had 2 invalid unary assets and 1 out-of-schema predicate. The strict converter invalidates a packet containing a malformed survivor.
2. Trace one saved native output through the [worker](aevs_openai_worker.py), [native output adapter](architecture_paired_output.py), [typed fact conversion](architecture_native_facts.py) and [frozen schema](architecture_native_schema.csv). Review how AEVS preserves the closed predicate vocabulary and the unary asset encoding. Use the team's saved stage outputs for this step if available. The logged 2.41% offline diagnostic is the result of scoring only the well-typed rows, so keep it separate from the original strict score.
3. If testing a schema-conformance change, develop it on Mbaka, record exactly what changes, and keep the [registry and gold](pilot/paired_packets.json), model and scorer fixed. Use a separately labeled rerun on the same held-out cohort and compare with the original strict run. Report both packet validity and relationship precision/recall. The current results also expose an evidence-ID problem for direct extraction. Only 1 of its 46 rows had a known span ID.
4. Evaluate contextual verification after a valid baseline exposes source-checkable relationship errors. To measure boundaries or zone memberships, add a separate source-backed cohort with explicit gold for those categories. The current primary cohort has no recoverable labels of either kind.

For a fresh checkout, the packet loader expects a UTF-8 JSON file named `<document_id>.json` for each held-out case. Each packet contains `document_id` and ordered `spans` with `id` and `text`. Use the source recipes above and compare against the registry digests, or obtain the exact files from the team privately. To start from the discussion, see [PR #1](https://github.com/MichaelHo02/threat-intelligence-threat-modelling/pull/1).

### Schema-conformance follow-up

The [schema-constrained AEVS intervention](https://github.com/MichaelHo02/threat-intelligence-threat-modelling/commit/20ab46c3df8cffbeb6941b501645d57d6ccc5fb4) applies the closed schema at the native extraction response boundary. The prespecified Mbaka development gate passed in run `7d7f1239-7d5e-4a25-aec7-74e64ea2cb25`. AEVS returned a valid nonempty packet with 25 survivors and zero schema errors in 26 candidates. It still missed the sole primary gold flow (directed TP/FP/FN 0/22/1). The 22 unmatched predictions require source review before attributing them to unsupported extraction. No fresh direct calls were made. The same run then advanced to the three frozen held-out systems.

The [first held-out schema-conformance run](https://github.com/MichaelHo02/threat-intelligence-threat-modelling/commit/20ab46c3df8cffbeb6941b501645d57d6ccc5fb4) recorded a transport timeout at ASSURED's anchor stage. TeaStore and ewolff completed their API calls but supplied grounding offsets that failed exact source-slice validation, so both packets remain invalid. The [ASSURED-only recovery](https://github.com/MichaelHo02/threat-intelligence-threat-modelling/commit/ed6a0fbdec8bfa7d4bba2c0ace663f4a6d8cf585), run `51d28e3d-6446-4db0-9c95-798bb9665a77`, replayed a completed anchor response for the byte-identical request and made one fresh constrained extraction call. It produced a valid packet with 18 survivors, zero schema errors in 19 candidates, and directed TP/FP/FN 0/17/5. Exact-match extras are pending source adjudication. This resolves the transport interruption for ASSURED. The separate offset-policy test addresses the TeaStore and ewolff failures.

The [native-grounding intervention](https://github.com/MichaelHo02/threat-intelligence-threat-modelling/commit/4868722f39c4829abfc73c14bfd2b1b542fe119e), run `74473b08-1bc6-4027-823d-3ab1f2c6e5e1`, required empty model-supplied grounding objects and let upstream AEVS ground them. It reused matching direct and anchor responses and passed Mbaka before proceeding. All **3/3 held-out packets were valid**. Strict directed TP/FP/FN was 0/45/5 on ASSURED, 1/57/6 on TeaStore and 0/44/5 on ewolff, or **1/146/16 (1.22% micro-F1)** pooled. The matched direct baseline remains 2/10/15 (13.79%). Each native output row had a known evidence span ID (49 ASSURED, 58 TeaStore and 44 ewolff). This records citation availability; source support for unmatched relations is under independent review. The experiment added just four extraction calls including the Mbaka gate.

For a **fresh-call** reproduction of this intervention, use `python3 -u research/run_mbaka_pilot.py --cohort heldout --native-grounding` with the same setup described earlier. This option uses the measured response schema, requires Mbaka to pass, and makes fresh direct and anchor calls. To reproduce the exact matched-replay protocol, use the linked experiment revision and the original saved responses. Historical strict results above remain unchanged.

### Contextual verification

Source review found 103 unsupported and 11 contradicted claims among 147 directed AEVS predictions, meeting the material-error gate. The [frozen verifier](https://github.com/MichaelHo02/threat-intelligence-threat-modelling/commit/b542f2874c765f017f2eb22c36d355007a28eb7e) then reviewed the saved candidates in run `3263dcc8-10f2-48d8-a7e2-f92f2828cfa7`. Three valid batches removed 25 directed claims. The 3 added calls used 18,725 input and 3,684 output tokens, with 46.97 seconds of summed call time. Independent review classified 23 as unsupported, one as contradicted and one as supported. All 11 unknown claims were retained. Four predicted boundaries were removed; boundary recall is undefined on this cohort.

Exact directed F1 rose from **1.22% to 1.44%**, with recall unchanged at **1/17**. Unsupported rate fell from **103/147 (70.07%) to 80/122 (65.57%)**. The verifier passed the predefined exploratory thresholds, while direct extraction remained at **13.79% F1**. The loss of a supported extra and the ten contradictions retained in ASSURED limit the practical interpretation. See [independent review and per-system results](https://github.com/MichaelHo02/threat-intelligence-threat-modelling/pull/1#issuecomment-7438752653).

To reproduce the original verification, obtain the exact saved native run outputs privately, set `ARCHITECTURE_NATIVE_RESULTS` to their output directory and use the same frozen prose inputs via `ARCHITECTURE_PRIVATE_INPUT_DIR`. With the pinned OpenAI Python SDK (1.109.1), run `python3 -u research/verify_aevs_candidates.py`. The runner checks the original output digests before scoring and writes to `aevs_verification_outputs/`. This entry point adapts only the filesystem and cohort selection for the PR; the original inference ran from the experiment commit above.
