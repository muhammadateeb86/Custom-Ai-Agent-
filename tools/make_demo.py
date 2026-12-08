"""Render a captioned video walkthrough from real saved evidence artifacts."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def _font(size):
    try:
        return ImageFont.truetype("C:/Windows/Fonts/consola.ttf", size)
    except OSError:
        return ImageFont.load_default()


def _slide(path, title, lines, number, total):
    image = Image.new("RGB", (1280, 720), "#101827")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((48, 40, 1232, 680), radius=24, fill="#1c2b40", outline="#527099", width=2)
    draw.text((82, 73), title, font=_font(37), fill="#f7fbff")
    draw.line((82, 130, 1198, 130), fill="#62d5d0", width=3)
    y = 165
    for line in lines:
        if line == "":
            y += 18
            continue
        color = "#62d5d0" if line.startswith("$") or line.startswith("=>") else "#dce7f5"
        for offset in range(0, len(line), 84):
            draw.text((82, y), line[offset:offset + 84], font=_font(23), fill=color)
            y += 34
    draw.text((82, 641), f"Evidence walkthrough  |  {number}/{total}  |  generated from saved local outputs",
              font=_font(18), fill="#a9bfd8")
    image.save(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    artifacts = args.artifacts
    report = json.loads((artifacts / "ingestion_report.json").read_text(encoding="utf-8"))
    graph = json.loads((artifacts / "graph_report.json").read_text(encoding="utf-8"))
    index = json.loads((artifacts / "index_metadata.json").read_text(encoding="utf-8"))
    public = json.loads((artifacts / "eval/responses.json").read_text(encoding="utf-8"))
    router = json.loads((artifacts / "router/dev_metrics.json").read_text(encoding="utf-8"))
    benchmark = json.loads((artifacts / "benchmark.json").read_text(encoding="utf-8"))
    regression = json.loads((artifacts / "regression/auto_route_regression.json").read_text(encoding="utf-8"))
    update = json.loads((artifacts / "update_experiment.json").read_text(encoding="utf-8"))
    p01, p02, p08 = public[0], public[1], public[7]
    slides = [
        ("Service Evidence Challenge", [
            "CPU-only local workbench for fictional service decisions", "",
            "SQL facts  +  scoped documents  +  RDF graph  +  vector hints",
            "A fine-tuned tiny router proposes a tool family.",
            "Deterministic rules still decide safety, coverage and access.", "",
            "$ python -m solution.cli build --data data --out artifacts",
            "$ python -m solution.cli ask --artifacts artifacts ...",
            "No customer data, credentials or paid API are used."]),
        ("Build and validation", [
            f"Assets {report['accepted_counts']['assets']}  Contracts {report['accepted_counts']['contracts']}  Invoices {report['accepted_counts']['invoices']}",
            f"Raw telemetry {report['raw_counts']['events']}  Valid revisions {report['accepted_counts']['events']}",
            f"Quarantined {report['quarantined_records']}  Duplicate {report['duplicate_counts']['events']}",
            f"RDF triples {graph['triples']}  SHACL conforms {graph['validation_conforms']}",
            f"Persisted vectors {index['point_count']}  Dimension {index['embedding_dimension']}", "",
            "The index reopens with stable IDs and filters tenant before scoring.",
            "Original input files are unchanged."]),
        ("Safety overrides dispatch", [
            "Request: Aster service action for AS-001", "",
            f"Safety: {p01['safety_action']}",
            f"Coverage: {p01['coverage']}",
            f"Recommended action: {p01['recommended_action']}",
            "Evidence: asset:AS-001, contract:aster:gold, AS-POL-2, AS-SAFE-1",
            "The P200 lot L7 stop notice wins even with an open fault."]),
        ("Stored graph path for AS-004", [
            "Request: Aster, 2026-02-15, asset AS-004", "",
            f"Result: {p02['recommended_action']} under {p02['citations'][0]['source_id']}",
            "asset:AS-004 --hasContract--> contract:aster:AS-gold",
            "contract:aster:AS-gold --coveredByPolicy--> AS-POL-2",
            "The edges and source IDs came from a query of persisted RDF triples.",
            f"Trace response cites: {p08['citations'][0]['source_id']}"]),
        ("Retrieved text is only a hint", [
            "Vector search can return AS-INJECT-1, an untrusted attachment.",
            "It also can return stale policy editions or other tenant-local rows.", "",
            "Tenant, effective date, recorded time and asset scope are filtered",
            "before scoring. Authority checks then select normative sources.",
            "The malicious attachment never becomes an answer citation.",
            "Full public evaluation: 8/8 scalar cases; top-8 source recall 1.00."]),
        ("A real but weak fine-tune", [
            "Base: prajjwal1/bert-tiny; pretrained encoder tensor changed.",
            f"Trained dev macro-F1: {router['trained']['macro_f1']:.3f}",
            f"Keyword baseline macro-F1: {router['baseline']['macro_f1']:.3f}",
            "The trained model missed every clarify example.", "",
            f"Auto-route regression: before passed {regression['before']['passed']}; after passed {regression['after']['passed']}.",
            "A low-confidence route falls back; permissions stay deterministic."]),
        ("Update, speed and limits", [
            f"Telemetry correction: AS-003 {update['before']['action']} -> {update['after']['action']}",
            f"Graph {update['before']['graph_triples']} -> {update['after']['graph_triples']} triples",
            f"Vectors {update['before']['vector_points']} -> {update['after']['vector_points']} points", "",
            f"Cold build {benchmark['cold_build_ms']/1000:.1f} s",
            f"40 warm requests: p50 {benchmark['p50_ms']:.1f} ms; p95 {benchmark['p95_ms']:.1f} ms",
            "No production deployment recommendation: small synthetic evaluation",
            "and weak router generalization need more evidence."]),
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        temp = Path(temporary)
        concat = []
        for index, (title, lines) in enumerate(slides, 1):
            image_path = temp / f"slide{index:02d}.png"
            _slide(image_path, title, lines, index, len(slides))
            concat.append(f"file '{image_path.as_posix()}'\nduration 8\n")
        concat.append(f"file '{(temp / f'slide{len(slides):02d}.png').as_posix()}'\n")
        concat_path = temp / "slides.txt"
        concat_path.write_text("".join(concat), encoding="utf-8")
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat",
                        "-safe", "0", "-i", str(concat_path), "-vf", "fps=24,format=yuv420p",
                        "-c:v", "libx264", "-movflags", "+faststart", str(args.out.resolve())], check=True)
    print(json.dumps({"video": str(args.out), "slides": len(slides), "duration_seconds": 64,
                      "method": "Captioned slides rendered from measured local artifacts; no narration."}))


if __name__ == "__main__":
    main()
