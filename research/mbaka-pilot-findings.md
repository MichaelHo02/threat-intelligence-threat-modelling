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
