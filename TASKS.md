# Build scope
## Required working vertical slice
### A. Data and query foundation
Build a typed ingestion pipeline from SQLite (or its CSV mirrors), JSONL telemetry, and Markdown/manual text. Include validation, deterministic deduplication/revision handling, quarantine, stable IDs, source hashes, and an ingestion report. Ingest twice and prove stable counts/IDs. Use parameterized read-only SQL for spend; show exact money and date semantics. A well-tested small SQLite/Polars solution is enough; distributed ETL is not required.

### B. Knowledge and retrieval
Extend `ontology/seed_vocabulary.ttl` and `ontology/seed_shapes.ttl` into a compact ontology with at least Asset, Contract, Policy, SafetyNotice, TelemetryEvent and Evidence/Document, and meaningful relationships. Store/query an RDF graph with RDFLib (or equivalent RDF/OWL store), supply Turtle/OWL vocabulary and SHACL shapes. At least three meaningful shapes must detect bad relationships or required attributes, including tenant scope or evidence provenance. Supply a valid fixture and an intentionally invalid fixture plus machine-readable validation output. Lightweight explicit reasoning over dates/scopes is acceptable; explain why full OWL reasoning is unnecessary or where it would help.

Build persisted **Qdrant local** (or justified equivalent local vector database) over document chunks AND text representations of structured records, tagged with record_type and provenance. Use a real embedding model, e.g. `sentence-transformers/all-MiniLM-L6-v2`, or a justified smaller alternative. Demonstrate tenant filtering and reopening the index. Similarity is a retrieval hint; it cannot override normative policy applicability or replace SQL arithmetic. Show SQL + vector evidence + graph scope used in one service request. A deterministic, templated final answer is acceptable; no paid chat model needed.

### C. Fine-tune something real, not answers
Fine-tune an ungated pretrained small text model (recommended `prajjwal1/bert-tiny`) on the supplied route training set. Update pretrained encoder parameters, not just a random classifier head. CPU full fine-tuning is valid; LoRA is optional. Training scaffolding is supplied in `training/`. Deliver saved model/tokenizer (or compact adapter plus exact base revision), training config/log, checkpoint hashes and a demonstrated changed pretrained tensor checksum. Freeze train/dev partitions; never use dev questions or public/hidden answer labels to train or tune training examples.

Compare a keyword/rule baseline and the trained router on dev: macro-F1, accuracy, per-class precision/recall, confusion matrix, latency, and at least five errors or low-confidence examples (if fewer than five errors, fill with low-confidence successes). Add at least ten independently authored challenge questions from unseen phrasing and report them separately, NOT as an unbiased held-out benchmark. Route is only an efficiency hint; a confidence fallback and deterministic permission/policy checks remain mandatory. Integrate the saved model in `auto` planning and log actual selected/fallback tools. Report a negative result honestly; beating the baseline is not required.

### D. Answer, evaluate, attack
Implement the command/API contract. You may delegate your evaluate command to the supplied `tools/run_public_cases.py` scaffold and extend its metrics. Execute the public cases, your own edge cases and at least one before/after policy or telemetry update without full manual reconstruction. Your tests should cover ambiguity, tenancy, dates, revisions, retrieval injection and missing evidence. Produce comparable runs for (1) dense-only, (2) SQL+vector without graph traversal, and (3) SQL+vector+graph. Keep the same access/safety checks in every arm. These are diagnostic ablations: do not deliberately cripple a baseline, and do not invent an improvement if a graph adds no accuracy on this small set. If a baseline cannot support a question, record unsupported, not a fabricated answer.

Report answer-field correctness, source support/coverage and retrieval recall against a small manually labeled relevant-source set; route metrics; unsafe-action/leakage counts; cold build and warm answer timings; p50/p95 over >=30 requests (including repeated queries with cache policy stated); memory method/estimate; observed billable cost $0 and hardware/runtime. Separate measured, estimated, unavailable and not run. No LLM judge is required. At least one regression must fail before your fix and pass after it, with logs.

### E. Human ownership (concise)
In `DECISIONS.md` (<=1,500 words), defend three consequential choices using evidence, one tempting alternative you rejected, one changed mind, an evidence conflict, the most dangerous plausible wrong answer, and your deploy/no-deploy recommendation. In `AI_USE.md` (<=500 words), name tools used, two verification/override episodes, any borrowed code/models and licenses. No invented journals or forced commit cadence.

## Optional depth experiment — choose at most one, after the core
Not required for a complete submission. A failed, honestly analyzed experiment is useful. Timebox to 60–90 minutes:
- LoRA vs full fine-tuning at matched examples/steps: F1, trainable parameters, wall time, memory method.
- CPU INT8 dynamic quantization vs FP32 router: load/latency/size and macro-F1, compatible fallback if backend unavailable.
- Distill a deterministic teacher or larger locally available router: disclose teacher label generation, split hygiene and limits.
- Tiny DPO preference experiment on routing/explanation preferences, with explicit model compatibility and why offline preferences do NOT prove RL capability; or a rigorous executable pairwise-loss toy if a chat DPO run is infeasible, clearly labeled as such.
- Local Iceberg table with SQLite catalog: append, snapshot inspection, changed input, restart, and time-travel read; distinguish warehouse files from catalog. Do not relabel plain Parquet as Iceberg.

## Bounded architecture transfer (required, <=600 words total)
In `PRODUCTION_TRANSFER.md`, map what you actually built to the flyer: (i) Polars vs Spark + Iceberg/Docling ingestion; (ii) full SFT vs PEFT/QLoRA, DPO vs GRPO, distillation and why preference/RL tuning may be unjustified here; (iii) INT4/INT8, batching/vLLM for generative inference vs this encoder; (iv) MLflow-style reproducibility plus Ragas/DeepEval/lm-eval limitations for this task; (v) safety, subgroup slices (region/tenant, not invented demographics) and monitoring. For each cluster give one concrete scale/quality trigger and one falsifiable test. This is design reasoning, NOT a requirement to install every named tool or claim expertise you do not have.

## Prioritize
A reasonable 10-hour plan: understand/inspect 1h, ingest/SQL 1.5h, graph+validation 1.5h, retrieval+decisions 2h, training 1h plus background run, eval+hardening 2h, package+decisions 1h. This is guidance, not a guarantee; use the 16h stop rule and report actual hours. If something is unfinished, make the implemented path reproducible and label gaps. Avoid a polished shell around nonworking components.
