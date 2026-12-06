# What wins Apart sprints: patterns from 20 winning projects (10 sprints, 2024–2026)

Method:
- A subagent read the project pages: the abstract and the anonymised reviewer comments.
- The full PDFs were not read.
- Scores are not published.

## Null and negative results win when they meet three conditions

1. **They are controlled.** Counterfactual, prompt-swap or random baselines show that the null is real and not a weak setup.
   - [Looking for a Hidden Agenda](https://apartresearch.com/sprints/projects/looking-for-a-hidden-agenda-can-a-models-activations-reveal-steganography-that-its-text-hides-3cuz) placed 2nd. A reviewer praised its "willingness to report negative results".
   - [Do collusion probes generalise?](https://apartresearch.com/sprints/projects/do-collusion-probes-generalise-prompt-confounds-in-narcbench-70ro) placed 3rd.
2. **The title states the claim.** The title says "looks like X, isn't X".
   - [Readable but Not Causal](https://apartresearch.com/sprints/projects/readable-but-not-causal-limits-of-selfattributed-welfare-representations-in-language-models-ehin) placed 1st.
   - [Monoculture Looks Like Collusion](https://apartresearch.com/sprints/projects/monoculture-looks-like-collusion-a-replay-test-for-hidden-information-flow-between-llm-agents-3b9b) placed 1st.
3. **They ship something reusable**: a setting, a monitor, or a list of detection gaps.
   - [Noticing the Escapes](https://apartresearch.com/sprints/projects/noticing-the-escapes-who-spots-a-runaway-agent-and-how-long-does-it-take-pne8) placed 1st with 0 of 9 incidents caught.
   - [Omission Attacks](https://apartresearch.com/sprints/projects/omission-attacks-when-doing-nothing-is-the-attack-0y1v) placed 1st.

A negative result without ground truth was marked down: [bot detection](https://apartresearch.com/project/comparative-llm-methods-for-social-media-bot-detection-u9s4).

## Recurring reviewer criticisms

- Small n, or a single model.
- No repeated runs.
- No significance tests.
- Overgeneralising from one benchmark.
- Confounds in cross-language comparisons: [Cross-Linguistic Sycophancy](https://apartresearch.com/project/crosslinguistic-sycophancy-in-frontier-llms-a-benchmark-study-w55u), 3rd place, was criticised because only 3 languages "confounds the causal interpretation".

## Recurring praise

- Not overclaiming.
- Limitations stated clearly.
- Pre-registration. Monoculture's one statistic chosen after the fact was flagged.
- An LLM judge validated against humans.
- Ablations with confidence intervals.
- A concrete anchor in a real incident or for defenders.

## Implications for our entry

- **Title states the null.** Candidate: "Saying It in Another Language Doesn't Find New Threats: Cross-Lingual and Representation Diversity vs. Same-Budget English Sampling on ACSE-Eval".
- **Compute-matched comparison.** Already in our design: a 4-run union in each arm, the same temperature.
- **Equivalence, not just a failed test.** Add a TOST equivalence test with a ±5 pp margin, so "no gain" becomes a positive statement of equivalence.
  This is an exploratory addition after pre-registration. Label it exploratory.
- **Mechanism decomposition.** Language changes verbosity and JSON validity. Show recall at matched union size, so "format, not knowledge" is demonstrated rather than asserted.
- **Validate the scorer.** Hand-label a sample of threats that the gold list misses, and report agreement. This answers "novel but valid vs hallucinated".
- **One headline figure.** Recall against ensemble size k (1–4), one line per arm, with bootstrap bands. Add a heatmap of gold threats found by any arm versus none.
- **Detection-gap list.** List the gold threat classes (CWE / ATT&CK) that no condition finds. This mirrors the Escapes winner.
- **Practitioner takeaway.** Spend budget on more English samples or a critic pass, not on translation.
- **Reusable artifacts.** Multilingual prompts with back-translation, the harness, the strict and ACSE scorers, and the catalog-validity check.
