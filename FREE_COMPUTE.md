# Zero-cost, CPU-first path
Recommended: Python 3.11, SQLite, RDFLib + pySHACL, qdrant-client local persistence, a small sentence-transformer, PyTorch + Transformers, scikit-learn and pytest. Pure Python/stdlib is enough to inspect the package before installing extras.

Use `QdrantClient(path="artifacts/qdrant")`; close before reopening. It is local mode, not a cloud service or production scale demonstration. Never depend on two concurrent writers. Download models to a cache once. Use a tiny pretrained encoder (about 4.4M parameters), max length ~96, batch8 and one epoch as a starting point; cap steps after timing a smoke run. Report hardware and time, do not promise a runtime you did not measure. A poor honest model result is acceptable.

Colab free hardware/resources fluctuate; no free GPU is guaranteed and sessions may terminate. CPU must remain usable. Public Hugging Face downloads do not require publishing a model, billing or Hub login for the suggested models. Hosting is not required. Record actual revisions and licenses; access and terms can change.

For the PDF use any parser (Docling is optional), or the included accessible text representation. Do not count PDF+text as independent evidence. Avoid container services/Neo4j cloud/remote vector DBs unless you also provide the no-account path. Local Iceberg is an optional experiment; local SQLite catalog is not a concurrent production catalog.

This package's input/test/ZIP generation was validated with the Python standard library. Full candidate model training and all optional dependency combinations were not pre-benchmarked by the assignment author. Suggested requirements are ranges, not a certified lockfile. Include the exact working environment from your own run.
