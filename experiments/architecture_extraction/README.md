# Threagile architecture extraction with AEVS and STRIDE

Compare the revised AEVS adaptation with frozen Direct and earlier AEVS
outputs from run `5ca4bc2f-aaf9-4d9b-be84-49b6e14b0d4f`. Only revised
AEVS calls the model. The frozen bundle records the parent commit, model,
input and gold hashes, and original predicted topologies. Preflight
checks those hashes and re-scores the original topologies.

The revised pipeline discovers typed anchors with source positions, extracts
directed transfer candidates, restores their elements independently, and
sends partially restored candidates to a separate verification call.
A supplement call uses unused anchors and passes through the same verification.
Unlike the general knowledge-graph task in the paper, verification and
supplementation here are scoped to directed data flows. The audit sidecar
`topology-evidence.json` records anchors, restoration and candidate decisions.

The revised method uses OpenAI Agents SDK and writes source-supported facts in
`topology.json` before attempting native YAML. The scorer reads that file even
when the subsequent native `threagile.yaml` cannot be completed. Native
submission is accepted after AJV validates it against the upstream Threagile
schema and the official CLI generates a technical-assets report. Rejecting
a YAML submission returns validation feedback to the agent.

This project uses the schema from Threagile release
[v0.9.1](https://github.com/Threagile/threagile/tree/86a99b1e4aa72f6dad71c015abfd1c3c3b91a85c).
That release reports model version `1.0.0`. The schema and upstream license
are in `vendor/threagile/`.

## Run locally

Use Node 22 or later and a Threagile CLI and RAA plugin from the same release.
Threagile's Dockerfile documents how the executable and plugin are built.
Point `THREAGILE_BIN` and `THREAGILE_RAA_PLUGIN` at those files if they are
outside PATH and the working directory, respectively. The benchmark disables
diagram and PDF generation, so its local validation does not need Graphviz.

```sh
npm ci
npm run check
npm test
npm start -- --preflight
npm start -- --output architecture-results
```

Preflight verifies input and gold hashes without calling OpenAI. The tests
script model responses through the actual Agents SDK runner and exercise the
official Threagile CLI. A normal run reads the configured OpenAI API key from
the environment. `--score-only` scores compatible maps already stored in the
output directory without calling OpenAI. `--inputs` overrides the input folder.
Inference runs four case-method attempts concurrently by default.
`--concurrency N` overrides this. Each attempt exports a native OpenAI Agents
SDK trace tagged with its case and method. Its trace ID is saved with the
result. Trace spans exclude full model inputs and outputs.

## Dataset and scoring

The manifest pins 20 input/reference pairs. The references cover architecture
facts such as directed flows and assets. They do not annotate every mandatory
Threagile property. An agent can report an evidence gap when a required field
has no supported value. Model validity and output coverage do not establish
correctness against the source.

The deterministic scorer compares submitted assets, directed flows, and region
memberships with the gold and applies the existing alias and payload rules.
Temporary exclusions are listed per case under
`exclude_from_scoring` in the manifest. Each entry gives a reason and is
reported in `summary.json`. The original gold stays available for review.
Reports give topology coverage, paired data-flow F1, and the separate
Threagile runnable rate. Headline F1 requires complete topology coverage.
