# Data contract and source-of-truth map
All files are UTF-8. CSV integers/booleans require typed ingestion. Dates are ISO dates; event/document timestamps UTC. IDs are stable provenance pointers, not sortable business facts.

| Input | Grain/key | Meaning |
|---|---|---|
| `data/structured/source.sqlite` | tables assets/contracts/invoices/aliases | Frozen operational DB; read-only source. |
| `data/structured/*.csv` | identical rows to SQLite | Portable mirrors, NOT additional records. Choose DB or CSV; demonstrate parity with the other or justify a spot-check. |
| `assets` | tenant_id, asset_id | serial, model, lot, region, contract_id, installed_on, source_id. AS = Aster, BO = Boreal in this dataset; do not use a prefix as the authorization boundary. |
| `contracts` | tenant_id, contract_id | starts_on, ends_on inclusive; onsite integer 0/1, currency, source_id. Flag is an entitlement input, not the final policy decision. |
| `invoices` | tenant_id, invoice_id | asset_id, issued_on, amount_cents nonnegative integer, kind charge/credit, status posted/void, currency USD, source_id. Credits carry positive stored amount and subtract in analytics. |
| `aliases` | multi-map tenant_id, normalized alias | Multiple authorized candidates may be valid. source_id records source. |
| `data/events/telemetry.jsonl` | tenant_id,event_id,revision | Append-only facts and corrections, plus deliberately messy rows. event_time, recorded_at, asset_id, event_type, fault_code,status open/closed,source_id. |
| `data/document_manifest.json` | doc_id | tenant, kind, title, effective interval, recorded_at, authority, scope, supersedes, relative path. Normative text is in referenced Markdown. |
| `data/representation_manifest.json` | logical_id | Shared manual with PDF and equivalent text. Choose either parser path; same logical evidence, not two corroborating sources. Document metadata is fully specified here. |
| `data/training/router_*.jsonl` | id | text,label,family; route classes sql,semantic,graph,hybrid,clarify. Train/dev families are disjoint. Do not train on dev/public cases. |
| `data/dataset_stats.json` | inventory | Physical row counts; raw events include bad/duplicate rows. Not a cleaned-data answer key. |

Doc scopes are `coverage`, `model=P200;lot=...`, `model=P200`, or `all`. Scope is meaningful along with kind and authority. Shared is an explicit non-tenant manual exception, NOT a blanket permission for documents with missing tenant labels. No unlabeled data should become public.

### Provenance minimum
Every service answer must identify SQL row source IDs, relevant event revision source IDs when used, active policy doc ID and supporting quote/line or chunk pointer; safety notice if applicable. Trace must include actual graph edges and their provenance. Spend must include the executed parameterized query (or query template + bound parameters), source snapshot ID/hash and contribution count; listing all invoices is unnecessary. Explanation uses document/chunk citations.

Derived graph/vector IDs should link back to canonical source IDs and content hashes. Track embedding model name/revision and normalization; changes must not silently mix incompatible vectors. Rebuilding must not duplicate business rows, RDF facts, chunks, or vectors. Input data remains immutable.
