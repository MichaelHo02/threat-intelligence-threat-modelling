"""ACSE-Eval loading, fixed dev/test split, and model input construction (mirrors ACSE-Eval's record_to_sample)."""
import json
import random
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent / "data" / "ACSE-Eval"
CACHE = HERE.parent / "data" / "inputs"
CATALOGS = HERE.parent / "data" / "catalogs"
SPLITS = HERE / "splits.json"
SPLIT_SEED = 20261206
N_DEV, N_TEST = 10, 30


def records() -> dict[str, dict]:
    return {r["name"]: r for r in map(json.loads, (ROOT / "data.jsonl").read_text().splitlines()) if r}


def splits() -> dict[str, list[str]]:
    """Fixed once and committed: the test list is the pre-registered evaluation set."""
    if SPLITS.exists():
        return json.loads(SPLITS.read_text())
    names = sorted(records())
    random.Random(SPLIT_SEED).shuffle(names)
    s = {"seed": SPLIT_SEED, "dev": sorted(names[:N_DEV]), "test": sorted(names[N_DEV:N_DEV + N_TEST]),
         "reserve": sorted(names[N_DEV + N_TEST:])}
    SPLITS.write_text(json.dumps(s, indent=2))
    return s


def model_input(name: str) -> str:
    """Same text ACSE-Eval feeds the model in its no-diagram setting: gitingest summary + content of the CDK dir."""
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{name}.txt"
    if f.exists():
        return f.read_text()
    from gitingest import ingest
    summary, _tree, content = ingest(str(ROOT / records()[name]["infra_as_code"]))
    text = f"""
            Infrastructure as Code (CDK) Start:
            ```
            {summary}

            {content}
            ```
            Infrastructure as Code (CDK) End"""
    f.write_text(text)
    return text


def gold(name: str) -> list[dict]:
    return json.loads((ROOT / records()[name]["threat_model"]).read_text())


def catalogs() -> tuple[set[str], set[str]]:
    cwe = {c.lower() for c in json.loads((CATALOGS / "cwe_ids.json").read_text())}
    att = {a.lower() for a in json.loads((CATALOGS / "attack_ids.json").read_text())}
    return cwe, att
