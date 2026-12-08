# Synapse AI — The Service Evidence Challenge
## AI/ML Platform Engineer · assessment version SEP-1.0

**One question:** Can you build a small, auditable system that tells a service operator what to do, when the database, documents, and a learned model appear to disagree?

A fictional industrial-equipment provider serves Aster and Boreal. Your system must answer service, spend, policy, and relationship questions using supplied structured and unstructured sources. A confident but unsafe answer is worse than a grounded request for clarification.

**Deadline:** submit within 24 elapsed hours of receiving this pack. Expected effort: 8–12 focused hours; stop at 16 and report what remains. You are not expected to work overnight. Request a timing accommodation before starting if needed. We value a working vertical slice and honest evidence more than inflated scope. No unpaid customer work: every record is fictional.

**Cost:** $0 required. CPU is a first-class path. Colab/Hugging Face/local environments are fine; a GPU, hosted model, external API, credit card, public endpoint, or account upgrade is not required. Download public model weights once; everything should run offline afterwards. No paid services may be necessary to reproduce your main result.

**AI-assisted development is encouraged.** You remain responsible for tests, decisions, and truthful claims. Record two substantive occasions where you tested, rejected, or changed an AI suggestion. Do not fabricate an override if none occurred; state that and show your verification instead. Do not provide private chain-of-thought or full chat histories.

## Read in this order
1. `BUSINESS_RULES.md` — semantics, priority and temporal rules.
2. `DATA_DICTIONARY.md` — source contracts and provenance.
3. `TASKS.md` — required working core, optional depth, and bounded design transfer.
4. `INTERFACE.md` — reproducible commands and response contract.
5. `SUBMISSION.md` — artifacts and evidence.
6. `FREE_COMPUTE.md`, `docs/REFERENCES.md` — tested-independent feasibility guidance and official references.

## What is deliberately not supplied
There is no finished RAG app, completed ontology, embedding index, data-cleaning solution, trained checkpoint, or complete evaluation harness. `solution/` contains interface stubs. Training and ontology seeds plus a public case runner remove setup boilerplate, not the experiment design. The public cases are examples, not the full test set. Hidden tests use the same published semantics and input schema; no secret business requirements.

## What not to build
No UI required. Do not deploy a production cluster, implement an open-ended autonomous agent, or fine-tune a large chat model. Spark, DPO, GRPO, vLLM and distributed lakehouses are not mandatory installations. Prefer explicit rules and bounded tools over having a generator invent coverage or SQL.

## Start
Python 3.11 is recommended. Run `python3 tools/inspect_data.py` and `python3 -m unittest discover -s tests -v` with only the standard library. These starter tests validate the package and example response contract, NOT a completed solution. Install only the optional dependencies you actually use from `requirements-suggested.txt`, then freeze the working environment you submit. Implement the commands in `INTERFACE.md`.

Keep the original `data/` files unchanged. Write derived artifacts elsewhere. Do not publish your submission until hiring review is complete; private or ZIP delivery is fine. No full git history, public Hugging Face repository, or video is required.
