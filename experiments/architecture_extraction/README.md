# Architecture extraction with AEVS and STRIDE

This experiment tests whether AEVS-style structured extraction improves directed
data-flow F1 over Direct, and whether STRIDE-derived reading questions improve
the same AEVS-style pipeline. The run uses 20 documents and one pinned model.
The two AEVS arms share the extractor, verifier, stage count and token caps.

## Dataset

The YAML manifest pins file digests and source references. The 14 architecture
inputs reuse previously frozen packets. The six SeBS-Flow inputs are the
application paragraphs from section 5 of the pinned paper. The runner reads
local packets from `data/inputs/` by default. Use `--inputs PATH` or
`ARCHITECTURE_INPUT_DIR` to select a different directory. The current packets
are local copies. A distributable dataset still requires source review and
replacement of cases whose reuse terms are unclear. Each packet holds its document ID and an ordered list of text
spans. The scorer reads the normalized JSON gold from this repository.

The SeBS-Flow references use the paper prose and author diagrams, with one
per-case annotation note. Labels collapse parallel copies of a function to a
single logical component. Workflow order alone does not establish a data
transfer. For Trip Booking the gold includes the prose-supported aggregate
write to the shared database. Unannotated categories have JSON null. An empty
list indicates reviewed absence.

## Method and scoring

The output schema draws on Threagile concepts. Data flows record sender and
receiver explicitly. A boundary can have a name or two explicit sides.
Membership records a component and its containing trust region.

The AEVS-style implementation validates quoted spans, proposes links,
supplements from unused anchors, and verifies each candidate's complete directed
transfer with the extraction model in batches. This is an adaptation of AEVS to architecture
graphs. The generic and STRIDE prompt variants live in the same module. STRIDE
questions target what the text says about components and transfers.

Scoring is deterministic and runs on saved structured outputs. Component names
are normalized and resolved against any frozen aliases. The scorer matches
directed endpoints and uses the payload to distinguish flows only where the
gold defines it. The primary outcome is mean per-case F1 over cases with
positive data-flow gold. Comparisons use matching cases where both methods
returned valid outputs. Failure and missing counts are explicit, and headline
F1 is reported only for a complete matrix. Assets, boundaries, and memberships
have their own scores and denominators.

Run from the repository root using Python 3.12 and the pinned requirements.
`python -m experiments.architecture_extraction.run --preflight` verifies all
20 pairs without calling the model. The same entry point runs extraction and
scoring with the API credential supplied via the environment. Use
`--output PATH` to retain predictions and per-stage checkpoints across
invocations. Use `--resume-from PATH` to import compatible outputs from a
previous results directory. Checkpoints are matched against the case input,
method, model, code, and stage request. `--score-only` reports available
compatible predictions and explicitly counts missing cases without calling the
model. Re-run all methods for a formal comparison after changes to extraction
behavior.
