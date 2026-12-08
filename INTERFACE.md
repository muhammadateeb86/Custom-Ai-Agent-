# Reproduction contract
Use Python commands below, or supply a thin compatible wrapper with the same JSON contract. No server needed. All paths relative to repository root. `build` does not train or download models implicitly. Document a separate model preparation/download command.

```
python3 -m solution.cli build --data data --out artifacts
python3 -m solution.cli train --train data/training/router_train.jsonl --dev data/training/router_dev.jsonl --out artifacts/router
python3 -m solution.cli ask --artifacts artifacts --request examples/request.json --response artifacts/response.json
python3 -m solution.cli evaluate --artifacts artifacts --cases eval/public_cases.json --out artifacts/eval
python3 tools/check_responses.py --cases eval/public_cases.json --responses artifacts/eval/responses.json
python3 -m solution.cli benchmark --artifacts artifacts --out artifacts/benchmark.json
```

`evaluate` must emit `responses.json` as an array in case order, plus your metrics. The checker only compares supplied expected scalar fields and specified source IDs (or explicitly allowed alternatives); passing it is not proof of provenance, generalization or security. Public requests include `id`; response must preserve it.

## Route-only prediction (small helper for independent evaluation)
```
python3 -m solution.cli route --artifacts artifacts --input QUESTIONS.jsonl --out PREDICTIONS.jsonl
```
Input lines contain only `{id,text}` (no labels). Output lines contain `{id,label,confidence}` from the saved model, plus optional baseline label. Five labels are defined in training/README_FREE_COMPUTE.md. Confidence is a finite number in [0,1]. Do not retrain. A route prediction is not a service answer. In `auto` answer traces include predicted route, fallback reason and actual tools so we can verify integration separately.

## Request
`kind` is service_decision/spend/explain/trace/auto. Fixed kinds are explicit to make correctness reproducible. `auto` uses the classifier on `question` and must still check required structured fields; you need not implement arbitrary NL date parsing. `tenant_id` always required. `asset_ref` required for service_decision and trace. `date_from/date_to` required for spend. `as_of/known_at` defaults are in BUSINESS_RULES. Unknown kinds yield `invalid_request`. For fixed kinds, missing required fields yield `invalid_request`. For `auto`, missing end-task parameters yield `needs_clarification`; missing/invalid trusted tenant identity or malformed supplied dates/timestamps (including an inverted date range) still yield `invalid_request`. Route classes are tool families, not a one-to-one match with operation kinds: hybrid often service_decision; sql spend; semantic explain; graph trace; clarify requests clarification. A learned prediction never overrides an explicit fixed kind.

## Response minimum
```json
{
 "id":"P02",
 "status":"answered",
 "answer":"Gold EU coverage is remote under the active edition.",
 "safety_action":"none",
 "coverage":"remote",
 "recommended_action":"remote",
 "citations":[{"source_id":"AS-POL-2","locator":"lines 3-7","quote":"In EU, Gold provides remote-only service"}],
 "evidence":{"sql_source_ids":["asset:AS-004","contract:aster:gold"],"event_source_ids":["event:AS-004:fault:r1"],"graph_paths":[]},
 "trace":{"tenant_id":"aster","as_of":"2026-02-15T12:00:00Z","known_at":"2026-02-15T12:00:00Z","tools":["sql","vector","graph"],"model_revision":"...","warnings":[]},
 "metrics":{"latency_ms":0.0}
}
```
The example is illustrative, NOT a measured output. `locator`/quote must match actual source, and fields unused for a kind may be omitted. `citations` and `trace` required for all responses, empty citations allowed on refusals. All service responses include safety_action,coverage,recommended_action. On unresolved/forbidden identity use unknown/unknown/needs_review, don't disclose foreign details. Clarification may include authorized `candidates`. For spend include `value_cents` integer, `currency=USD`, contributing count and SQL template/params in evidence. Trace must return actual paths under evidence.graph_paths with nodes/edges/provenance. No required prose style; semantic correctness and traceability matter.

`build` writes `ingestion_report.json`, graph + shapes/validation report, vector store and index metadata. `train` writes router checkpoint/tokenizer, configuration/seed, dependency versions, loss log and tensor change evidence. `evaluate` and benchmark load existing artifacts rather than silently retraining. Rebuilding twice must preserve IDs/counts; incremental updates must reconcile affected graph, SQL and vectors, not leave stale state. If a command cannot finish, exit nonzero with a useful error, never claim success with dummy artifacts.
