# Run on CPU

Tested on Windows 10 build 26300, Python 3.11, Intel Core i5-13420H (12 logical CPUs), 16 GB RAM. Exact installed versions are in `requirements-resolved.txt`; direct dependencies are in `requirements-core.txt`. All commands below run from the ZIP root. No account, credentials, GPU, or paid API is needed.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install 'torch==2.6.0+cpu' --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple
.venv\Scripts\python.exe -m pip install -r requirements-core.txt
```

Download the public models once, before running `build` or `train`. The answering/building code uses the cache without network access. `prajjwal1/bert-tiny` is MIT licensed at commit `6f75de8b60a9f8a2fdf7b69cbd86d9e64bcb3837`; `sentence-transformers/all-MiniLM-L6-v2` is Apache-2.0 at commit `c9745ed1d9f207416be6d2e6f8de32d1f16199bf` ([model cards](https://huggingface.co/prajjwal1/bert-tiny), [embedding card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)).

```powershell
.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('prajjwal1/bert-tiny',revision='6f75de8b60a9f8a2fdf7b69cbd86d9e64bcb3837'); snapshot_download('sentence-transformers/all-MiniLM-L6-v2',revision='c9745ed1d9f207416be6d2e6f8de32d1f16199bf')"
.venv\Scripts\python.exe -m solution.cli build --data data --out artifacts
.venv\Scripts\python.exe -m solution.cli train --train data/training/router_train.jsonl --dev data/training/router_dev.jsonl --out artifacts/router
.venv\Scripts\python.exe -m solution.cli ask --artifacts artifacts --request examples/request.json --response artifacts/response.json
.venv\Scripts\python.exe -m solution.cli chat --artifacts artifacts --tenant aster
.venv\Scripts\python.exe -m solution.cli evaluate --artifacts artifacts --cases eval/public_cases.json --out artifacts/eval
.venv\Scripts\python.exe tools/check_responses.py --cases eval/public_cases.json --responses artifacts/eval/responses.json
.venv\Scripts\python.exe -m solution.cli route --artifacts artifacts --input artifacts/route_input.jsonl --out artifacts/route_predictions.jsonl
.venv\Scripts\python.exe -m solution.cli benchmark --artifacts artifacts --out artifacts/benchmark.json
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

For the separate router challenge run `.venv\Scripts\python.exe tools/evaluate_router_challenge.py --router artifacts/router --questions eval/router_challenge.jsonl --out artifacts/router/challenge`. For the telemetry update demonstration run `.venv\Scripts\python.exe tools/demo_update.py --out artifacts/update_experiment.json`. Ablations use `evaluate --arm dense_only`, `--arm sql_vector`, and `--arm full`, each with a distinct `--out` directory. The ZIP contains the measured outputs and `demo.mp4`, a captioned walkthrough generated from them by `tools/make_demo.py` (FFmpeg required to regenerate it). The vector backend is persisted SQLite exact cosine search because Qdrant's `grpc` import was blocked by this Windows host; the corpus is 489 vectors. The original `data/` directory stays unchanged.
