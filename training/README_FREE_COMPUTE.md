# CPU-first service intent router — candidate starter

This kit is **not a completed solution**. It supplies labeled task data and an unexecuted Hugging Face training notebook. You implement the baseline, development evaluation, confidence handling, failure slices, and experiment analysis. No accuracy, runtime, or free hosted GPU availability is promised.

## Task and safety boundary

Classify a tenant-scoped industrial service request into exactly one label:

| Label | Meaning |
| --- | --- |
| `sql` | Aggregate/count/sum/filter using purely authoritative structured database facts. A stored policy title can be a filter without requiring policy interpretation. |
| `semantic` | Explain authoritative policy/manual content using documents only. Section numbers, intervals, and alarm numbers do not imply summation. |
| `graph` | Retrieve relationships, paths, or entity lineage using the graph only. |
| `hybrid` | Decide service/coverage for an individual asset using **SQL facts + authoritative documents + graph scope**. |
| `clarify` | An unresolved asset alias, a missing identifier needed for the requested answer, or incompatible constraints prevents a well-defined answer. |

The tenant is always supplied. Missing tenant is not a clarification case in this task. Merely mentioning an asset does not turn a database-only lookup into `hybrid`; merely mentioning a policy does not turn a structured filter into `semantic`.

**The router is an efficiency hint, NEVER authorization or policy authority.** Downstream services must independently enforce tenant scope and permissions and retrieve the required authoritative evidence. Neither a label nor confidence can approve coverage, authorize a query, or bypass scope checks. A wrong route must fail safely rather than fabricate an answer.

## Public data

- `router_train.jsonl`: **240 rows**, 48 per label, 40 template families.
- `router_dev.jsonl`: **45 rows**, 9 per label, 15 template families.
- `router_finetune_starter.ipynb`: unexecuted training infrastructure and candidate TODOs.

Every JSONL row has exactly `{id, text, label, family}`, all string fields. Families and exact texts are disjoint across train and development. Rows within a family are related entity variants, not independent examples of language diversity. There are six variants per training family and three per development family. The data is authored synthetic task material, not anonymized production logs or evidence of deployment quality. Entities and service terms are fictional task context, not actual contracts or policy advice. A family-disjoint split reduces direct template leakage but does not eliminate broader synthetic-language bias.

Do not randomly repartition individual rows across families. Measure class and family behavior, inspect examples and truncation, and disclose the small evaluation set and correlated variants when interpreting results. Lexical hard negatives deliberately include policy titles in database-only questions, numbers in document explanations, and explicit identifier ambiguity.

## Run without a GPU

Use a local machine with Python 3.10+ and a CPU. A free hosted notebook's CPU runtime is another option if currently available, subject to that provider's quotas and terms. No credit card, paid API, or GPU is required by this code; network access is needed for package installation and the initial Hugging Face download. Allow several GB of disk for the environment/cache and start with a few GB of available RAM. Actual consumption and speed depend on your machine.

Create a fresh environment (Unix-like shell):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install 'torch>=2.6' --index-url https://download.pytorch.org/whl/cpu
python -m pip install 'transformers>=4.48,<5' safetensors jupyterlab ipykernel scikit-learn nbformat
python -m ipykernel install --user --name router-cpu --display-name 'Router CPU'
```

Choose the `Router CPU` kernel in Jupyter. Package availability differs by OS/architecture; use the official PyTorch CPU installer for your platform if the wheel index does not support it. Keep the encoder fully trainable rather than freezing it to work around an environment problem. Capture exact installed dependency versions for your submission (`python -m pip freeze > requirements-resolved.txt`).

The notebook defaults to **`../data/training` relative to the kernel working directory**, suitable for a packaged notebook/data layout. If you run directly from this kit directory, configure the data location explicitly:

```bash
# Run from the directory containing the two public JSONL files and notebook.
export TRAINING_DATA_ROOT="$PWD"
export ROUTER_OUTPUT_DIR="$PWD/router_artifacts"
export HF_MODEL_REVISION=main
jupyter lab router_finetune_starter.ipynb
```

In an existing hosted notebook kernel, set `os.environ["TRAINING_DATA_ROOT"]` to your uploaded public data directory **before** running the configuration cell. The output path is configurable through `ROUTER_OUTPUT_DIR`. For a repeatable experiment, replace `main` with a reviewed model commit and record the resolved commit and exact environment; a mutable branch and random seeds alone are not full reproducibility guarantees.

### What the starter actually does

- Loads `AutoTokenizer` and **`AutoModelForSequenceClassification`** from `prajjwal1/bert-tiny`, with a configurable revision defaulting to `main`.
- Initializes a new five-label classification head on a pretrained encoder.
- Uses CPU PyTorch, AdamW, **one epoch**, maximum sequence length **96**, and batch size **8**. Updates all model parameters, including pretrained encoder weights, and verifies an encoder tensor changed.
- Keeps development rows out of gradient updates.
- On execution, saves trained model weights, tokenizer, actual batch training-loss logs, and run settings under `ROUTER_OUTPUT_DIR`.

The first model load may warn that classifier weights are newly initialized; that is expected. Training loss is not an evaluation metric. The notebook includes no executed cells, fabricated logs, or precomputed results.

## Candidate work to complete

1. Build and evaluate a simple reproducible baseline before fine-tuning.
2. Implement development accuracy, macro-F1, per-label precision/recall/F1, and a confusion matrix. Save predictions with row IDs and families.
3. Propose and measure confidence thresholding/abstention; justify the selection protocol and distinguish uncertainty abstention from the **ground-truth `clarify` intent**. Softmax scores are not automatically calibrated.
4. Inspect failure slices: database policy-name filters, document numbers, ambiguous identifiers, graph lineage versus coverage, incompatible constraints, and input truncation. Show actual errors and acknowledge missing evidence if a slice has too few examples.
5. Write an experiment analysis comparing baseline and trained model, including limitations, actual metrics, environment/revision, and next experiments. Do not claim synthetic scores demonstrate production readiness. Keep evaluation-set access and tuning history explicit.
6. Describe the independent authorization, tenant isolation, evidence retrieval, and safe-fallback controls required downstream.

Expected artifacts include your completed notebook, saved model/tokenizer, genuine logs and metrics, threshold policy, failure analysis, and concise experiment report. Additional experiments are welcome only when clearly separated from this one-epoch starter and honestly documented. Never invent outputs or report training loss as development performance.
