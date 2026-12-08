"""Reproduce build/train/evaluate from an extracted submission ZIP."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    runs = []
    commands = [
        [sys.executable, "-m", "solution.cli", "build", "--data", "data", "--out", "rebuild"],
        [sys.executable, "-m", "solution.cli", "train", "--train", "data/training/router_train.jsonl",
         "--dev", "data/training/router_dev.jsonl", "--out", "rebuild/router"],
        [sys.executable, "-m", "solution.cli", "evaluate", "--artifacts", "rebuild",
         "--cases", "eval/public_cases.json", "--out", "rebuild/eval"],
        [sys.executable, "tools/check_responses.py", "--cases", "eval/public_cases.json",
         "--responses", "rebuild/eval/responses.json"],
    ]
    with tempfile.TemporaryDirectory(prefix="archive-smoke-", dir=ROOT) as temporary:
        target = Path(temporary).resolve()
        if not target.is_relative_to(ROOT.resolve()):
            raise RuntimeError("Temporary extraction target escaped workspace")
        with zipfile.ZipFile(args.zip) as archive:
            archive.extractall(target)
        for command in commands:
            start = time.perf_counter()
            process = subprocess.run(command, cwd=target, capture_output=True,
                                     text=True, timeout=600)
            runs.append({"command": " ".join(command[1:]), "exit_code": process.returncode,
                         "elapsed_seconds": round(time.perf_counter() - start, 3),
                         "stdout_tail": process.stdout[-1500:], "stderr_tail": process.stderr[-800:]})
            print(json.dumps({"command": runs[-1]["command"], "exit_code": process.returncode,
                              "elapsed_seconds": runs[-1]["elapsed_seconds"]}), flush=True)
            if process.returncode:
                break
    result = {"source_zip": args.zip.name, "runs": runs,
              "passed": len(runs) == len(commands) and all(run["exit_code"] == 0 for run in runs)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    raise SystemExit(not result["passed"])


if __name__ == "__main__":
    main()
