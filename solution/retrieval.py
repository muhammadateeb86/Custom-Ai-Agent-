"""Persisted local vector retrieval over document chunks and structured records.

SQLite exact cosine search is used for this small corpus because this Windows host
blocks qdrant-client's grpc DLL before Qdrant local mode can initialize.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path

from .sql_store import open_store


MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "c9745ed1d9f207416be6d2e6f8de32d1f16199bf"
COLLECTION = "service_evidence"


def _model():
    from huggingface_hub import snapshot_download
    from sentence_transformers import SentenceTransformer

    # Cache-only lookup: build never silently downloads a model.
    path = Path(snapshot_download(MODEL_ID, revision=MODEL_REVISION, local_files_only=True))
    return SentenceTransformer(str(path), device="cpu"), path.name


def _points(db) -> list[dict]:
    points = []

    def add(tenant: str, record_type: str, source_id: str, locator: str, text: str,
            content_hash: str, **extra) -> None:
        identity = f"{tenant}|{record_type}|{source_id}|{locator}"
        points.append({"id": str(uuid.uuid5(uuid.NAMESPACE_URL, identity)),
                       "text": text, "payload": {"tenant_id": tenant, "record_type": record_type,
                                                   "source_id": source_id, "locator": locator,
                                                   "content_sha256": content_hash, **extra}})

    for row in db.execute("SELECT * FROM documents ORDER BY tenant_id,doc_id"):
        # These short exercise documents fit in one auditable paragraph chunk.
        paragraphs = [part.strip() for part in row["content"].split("\n\n") if part.strip()]
        for number, paragraph in enumerate(paragraphs, 1):
            if paragraph.startswith("Document ID:") or paragraph.startswith("Tenant:"):
                continue
            locator = f"paragraph {number}"
            add(row["tenant_id"], "document_chunk", row["doc_id"], locator,
                f"{row['title']}. {paragraph}", hashlib.sha256(paragraph.encode()).hexdigest(),
                kind=row["kind"], authority=row["authority"], scope=row["scope"],
                effective_from=row["effective_from"], effective_to=row["effective_to"],
                recorded_at=row["recorded_at"])
    for row in db.execute("SELECT * FROM assets ORDER BY tenant_id,asset_id"):
        text = (f"Asset {row['asset_id']} serial {row['serial']} model {row['model']} "
                f"lot {row['lot']} region {row['region']} contract {row['contract_id']}.")
        add(row["tenant_id"], "asset", row["source_id"], "structured/assets",
            text, hashlib.sha256(text.encode()).hexdigest(), asset_id=row["asset_id"])
    for row in db.execute("SELECT * FROM contracts ORDER BY tenant_id,contract_id"):
        text = (f"Contract {row['contract_id']} from {row['starts_on']} to {row['ends_on']} "
                f"onsite entitlement {row['onsite']} currency {row['currency']}.")
        add(row["tenant_id"], "contract", row["source_id"], "structured/contracts",
            text, hashlib.sha256(text.encode()).hexdigest(), contract_id=row["contract_id"])
    for row in db.execute("SELECT * FROM invoices ORDER BY tenant_id,invoice_id"):
        text = (f"Invoice {row['invoice_id']} asset {row['asset_id']} issued {row['issued_on']} "
                f"{row['kind']} {row['amount_cents']} USD cents status {row['status']}.")
        add(row["tenant_id"], "invoice", row["source_id"], "structured/invoices",
            text, hashlib.sha256(text.encode()).hexdigest(), asset_id=row["asset_id"])
    for row in db.execute("SELECT * FROM events ORDER BY tenant_id,event_id,revision"):
        text = (f"Telemetry {row['event_id']} revision {row['revision']} asset {row['asset_id']} "
                f"{row['event_type']} {row['fault_code']} {row['status']} event time {row['event_time']}.")
        add(row["tenant_id"], "telemetry", row["source_id"], "events/telemetry.jsonl",
            text, hashlib.sha256(text.encode()).hexdigest(), asset_id=row["asset_id"],
            event_time=row["event_time"], recorded_at=row["recorded_at"])
    return points


def build_index(artifacts: Path) -> dict:
    artifacts = Path(artifacts)
    encoder, revision = _model()
    with closing(open_store(artifacts)) as db:
        points = _points(db)
    texts = [point["text"] for point in points]
    vectors = encoder.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
    with tempfile.NamedTemporaryFile(prefix="vectors-", suffix=".sqlite", dir=artifacts,
                                     delete=False) as temporary:
        temp_path = Path(temporary.name)
    try:
        db = sqlite3.connect(temp_path)
        try:
            db.executescript("""CREATE TABLE vectors(
              id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, record_type TEXT NOT NULL,
              source_id TEXT NOT NULL, locator TEXT NOT NULL, payload_json TEXT NOT NULL,
              vector BLOB NOT NULL);
              CREATE INDEX vector_scope ON vectors(tenant_id,record_type);""")
            db.executemany("INSERT INTO vectors VALUES (?,?,?,?,?,?,?)",
                           [(point["id"], point["payload"]["tenant_id"],
                             point["payload"]["record_type"], point["payload"]["source_id"],
                             point["payload"]["locator"], json.dumps(point["payload"], sort_keys=True),
                             vector.astype("float32").tobytes())
                            for point, vector in zip(points, vectors)])
            count = db.execute("SELECT COUNT(*) FROM vectors").fetchone()[0]
            db.commit()
        finally:
            db.close()
        os.replace(temp_path, artifacts / "vectors.sqlite")
    finally:
        temp_path.unlink(missing_ok=True)
    metadata = {"collection": COLLECTION, "backend": "SQLite exact cosine", "point_count": count, "embedding_model": MODEL_ID,
                "embedding_revision": revision, "embedding_dimension": len(vectors[0]),
                "normalization": "unit L2", "distance": "cosine",
                "record_type_counts": {kind: sum(p["payload"]["record_type"] == kind for p in points)
                                       for kind in sorted({p["payload"]["record_type"] for p in points})}}
    (artifacts / "index_metadata.json").write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return metadata


class LocalRetriever:
    def __init__(self, artifacts: Path):
        artifacts = Path(artifacts)
        self.meta = json.loads((artifacts / "index_metadata.json").read_text(encoding="utf-8"))
        self.encoder, revision = _model()
        if revision != self.meta["embedding_revision"]:
            raise ValueError("Embedding revision differs from the persisted index")
        path = (artifacts / "vectors.sqlite").resolve()
        self.db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA query_only=ON")

    def close(self) -> None:
        self.db.close()

    def search(self, tenant_id: str, query: str, *, limit: int = 5,
               record_types: list[str] | None = None, as_of: str | None = None,
               known_at: str | None = None, asset_id: str | None = None) -> list[dict]:
        import numpy as np

        if tenant_id not in {"aster", "boreal"}:
            raise ValueError("invalid tenant")
        sql = "SELECT id,payload_json,vector FROM vectors WHERE tenant_id IN (?, 'shared')"
        params = [tenant_id]
        if record_types:
            sql += f" AND record_type IN ({','.join('?' for _ in record_types)})"
            params.extend(record_types)
        # Tenant restriction runs in SQLite before vectors enter the scoring context.
        rows = self.db.execute(sql, params).fetchall()
        query_vector = np.asarray(self.encoder.encode(query, normalize_embeddings=True), dtype=np.float32)
        scored = []
        for row in rows:
            payload = json.loads(row["payload_json"])
            if asset_id and payload["record_type"] in {"asset", "invoice", "telemetry"} and payload.get("asset_id") != asset_id:
                continue
            if payload["record_type"] == "document_chunk" and as_of and known_at:
                if (payload["effective_from"] > as_of[:10]
                        or (payload["effective_to"] and as_of[:10] >= payload["effective_to"])
                        or datetime.fromisoformat(payload["recorded_at"].replace("Z", "+00:00"))
                        > datetime.fromisoformat(known_at.replace("Z", "+00:00"))):
                    continue
            if payload["record_type"] == "telemetry" and as_of and known_at:
                if (datetime.fromisoformat(payload["event_time"].replace("Z", "+00:00"))
                        > datetime.fromisoformat(as_of.replace("Z", "+00:00"))
                        or datetime.fromisoformat(payload["recorded_at"].replace("Z", "+00:00"))
                        > datetime.fromisoformat(known_at.replace("Z", "+00:00"))):
                    continue
            candidate = np.frombuffer(row["vector"], dtype=np.float32)
            score = float(np.dot(query_vector, candidate))
            scored.append({"id": row["id"], "score": score, **payload})
        return sorted(scored, key=lambda item: (-item["score"], item["id"]))[:limit]
