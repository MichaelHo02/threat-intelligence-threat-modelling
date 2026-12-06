# Cross-lingual threat modelling

Does language diversity improve LLM threat modelling? This project tests two kinds of language:
- the natural language of the instructions: EN, ZH, RU or VI;
- the representation the model writes the threat model in: direct JSON, prose then JSON, or attack trees.

Outputs are scored on the ACSE-Eval benchmark (Munshi et al. 2025).
Design, hypotheses and the analysis plan are in
[input/ideas/language-diversity-threat-modelling-design.md](input/ideas/language-diversity-threat-modelling-design.md).

## Layout

| Path | Content |
|---|---|
| `harness/data.py` | ACSE-Eval loader, fixed dev/test split (`splits.json`, seed 20261206), model input built as ACSE-Eval does it (gitingest of the CDK directory) |
| `harness/prompts/` | `R1_EN` is ACSE-Eval's zero-shot template, copied verbatim (MIT, see `ACSE_LICENSE.txt`). `R2_*` is a prose report, followed by `R2_format.txt` to convert it to JSON. `R3_*` is attack trees. ZH/RU/VI are produced by `translate.py`; back-translations and fidelity scores are in `backtranslations/` and `backtranslation_report.json` |
| `harness/run.py` | Async, resumable generation for every scenario × language × representation × run |
| `harness/score.py` | Two kinds of recall (`acse_*` reproduces ACSE-Eval's own matching; `strict` uses parsed fields with exact IDs), plus validity metrics (strict JSON parse, CWE/ATT&CK IDs that are not in the official catalogs) |
| `harness/analyze.py` | Pre-registered tests for RQ1 (language effect), RQ2 (cross-lingual vs English union at equal compute), RQ4 (Jaccard agreement) |
| `input/bibliography/` | Literature review BibTeX: axis A (multilingual), axis B (representation) |
| `data/`, `results/` | Downloaded data and model outputs (gitignored) |

## Run

```bash
python -m venv .venv && .venv/bin/pip install openai pandas scipy numpy huggingface_hub gitingest
set -a; source .env; set +a          # needs OPEN_AI_TOKEN
cd cross-lingual-threat-modelling/harness
python -c "from huggingface_hub import snapshot_download as s; s('ACSE-Eval/ACSE-Eval', repo_type='dataset', local_dir='../data/ACSE-Eval')"
# The CWE (cwe.mitre.org/data/csv/2000.csv.zip) and ATT&CK (mitre-attack/attack-stix-data) catalogs go in ../data/catalogs.
# The ID lists are extracted as cwe_ids.json and attack_ids.json; see the commit notes.
python run.py --split dev --reps R1 --runs 4
python score.py && python analyze.py --rep R1 --split dev
```

## Notes

- The main grid uses the provider-default temperature (T=1) in every arm. The baseline reproduction uses `--temperature 0`, matching the paper. The R2 formatting call always uses T=0.
- Recall uses lenient JSON repair: trailing commas and `//` comment lines are fixed before parsing. The strict-parse rate is reported separately as a validity outcome.
- The test split must not be run until the prompts and the analysis are frozen with a commit (pre-registration).
