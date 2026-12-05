"""Test a clean return, transport error, and real process termination before response."""
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from openai_attempts import recorded_call


def main():
    path = Path("attempts.jsonl").resolve()
    def events():
        return [json.loads(line) for line in path.read_text().splitlines()]
    def success():
        assert events()[-1]["outcome"] == "started"
        return SimpleNamespace(_request_id="fixture-request")
    def failure():
        assert events()[-1]["stage"] == "anchor"
        raise ConnectionError()
    recorded_call(path,"direct","extract",success)
    try:
        recorded_call(path,"aevs","anchor",failure)
    except ConnectionError:
        pass
    proc = subprocess.run([sys.executable,__file__,str(path)])
    assert proc.returncode == 17
    data = events()
    assert [row["outcome"] for row in data] == ["started","response","started","transport_error","started"]
    assert data[0]["attempt_id"] == data[1]["attempt_id"] and data[2]["attempt_id"] == data[3]["attempt_id"]
    assert len({row["attempt_id"] for row in data}) == 3 and data[1]["request_id"] == "fixture-request"
    print("Recorded outcomes:", [row["outcome"] for row in data], "model calls: 0")
    print('::orx:: {"phase":"ledger","step":3,"of":3,"unit":"paths","m":{"paths_checked":3}}')


if __name__ == "__main__":
    recorded_call(Path(sys.argv[1]),"aevs","extract",lambda: os._exit(17))
