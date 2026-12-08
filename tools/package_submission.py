"""Create the single private ZIP without local environments or caches."""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INCLUDE_DIRS = {"data", "docs", "eval", "examples", "ontology", "solution",
                "tests", "tools", "training", "artifacts"}
INCLUDE_ROOT_FILES = {p.name for p in ROOT.iterdir() if p.is_file() and p.suffix in
                      {".md", ".txt", ".json", ".mp4"}}
EXCLUDE_NAMES = {"__pycache__", ".venv", ".git", ".cache", "demo_preview.png"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "Synapse_Service_Evidence_Ateeb.zip")
    args = parser.parse_args()
    output = args.out.resolve()
    files = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.resolve() == output:
            continue
        relative = path.relative_to(ROOT)
        if any(part in EXCLUDE_NAMES for part in relative.parts) or path.suffix == ".pyc":
            continue
        if len(relative.parts) == 1 and relative.name in INCLUDE_ROOT_FILES:
            files.append(path)
        elif relative.parts[0] in INCLUDE_DIRS:
            files.append(path)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(files, key=lambda p: p.relative_to(ROOT).as_posix()):
            archive.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(output) as archive:
        corrupt = archive.testzip()
        names = set(archive.namelist())
    required = {"RUN.md", "DECISIONS.md", "AI_USE.md", "PRODUCTION_TRANSFER.md",
                "EVAL.md", "submission_manifest.json", "demo.mp4",
                "artifacts/router/model.safetensors", "artifacts/router/checkpoint_sha256.json",
                "artifacts/eval/responses.json", "artifacts/benchmark.json",
                "artifacts/evidence_graph.ttl", "ontology/seed_shapes.ttl"}
    missing = sorted(required - names)
    if corrupt or missing:
        raise SystemExit(f"Invalid ZIP: corrupt={corrupt}, missing={missing}")
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    print(json.dumps({"zip": str(output), "files": len(names), "bytes": output.stat().st_size,
                      "sha256": digest, "corrupt_member": corrupt, "missing_required": missing}, indent=2))


if __name__ == "__main__":
    main()
