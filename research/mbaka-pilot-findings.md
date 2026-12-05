# Mbaka architecture extraction pilot

Both methods used GPT-4.1 mini (2025-04-14) on the same prose-only GitHub scenario from the [Mbaka et al. study](https://doi.org/10.1016/j.cose.2025.104498). Primary gold contained four assets and one directed flow. A precommitted alternate contained a second flow.

| Run | Direct TP/FP/FN | AEVS TP/FP/FN | Directed micro-F1, direct / AEVS |
| --- | --- | --- | --- |
| Original schema | 0 / 0 / 1 | 0 / 0 / 1 | 0.00 / 0.00 |
| Exploratory flow-first schema | 1 / 0 / 0 | 0 / 5 / 1 | 1.00 / 0.00 |

The original run emitted no directed relationships in either arm. In the flow-first run, AEVS emitted three flows and two memberships unmatched by primary gold. Unmatched claims require separate support adjudication. With the two-flow alternate, the flow-first scores were 0.67 and 0.00.

The first real API response failed validation on the unary asset format. A shared formatting example repaired the run. One draw per schema order on a single development system leaves sampling variation unresolved. Held-out results are pending.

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

Use `python3 -u research/run_mbaka_pilot.py --cohort heldout` with `OPENAI_API_KEY` set and `ARCHITECTURE_PRIVATE_INPUT_DIR` pointing to the frozen prose JSON directory. Use `--cohort expansion-1` for PiggyMetrics or `--cohort dev` for Mbaka. Start in a clean directory with no `aevs_native_outputs/`. The runner makes billable calls and writes per-system outputs and receipts there.

The registry, frozen gold and source reconstruction manifests are under `research/pilot/`. Supply the frozen prose packets through the team's private channel or regenerate from pinned public sources using the manifests. The loader verifies both packet bytes and ordered span digests. The ASSURED manifest points to the pinned reconstruction module and lists its final exclusions. Verbatim held-out prose and raw API responses stay outside this PR. The PR launcher defaults to the original schema ordering. The exploratory flow-first Mbaka run remains available at its experiment commit.

Contextual verification was conditional on a valid AEVS baseline with attributable relation errors. It was not launched in this round.
