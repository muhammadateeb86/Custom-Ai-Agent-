"""Deterministic, typed ingestion of the immutable exercise sources."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path


TENANTS = {"aster", "boreal"}
TABLES = ("assets", "contracts", "invoices", "aliases")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def iso_date(value: str) -> str:
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("invalid ISO date")
    return value


def utc_timestamp(value: str) -> str:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("timestamp must be UTC with Z suffix")
    parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    if parsed.tzinfo is None or parsed.utcoffset().total_seconds() != 0:
        raise ValueError("timestamp must be UTC")
    return parsed.astimezone(timezone.utc).isoformat(timespec="auto").replace("+00:00", "Z")


def normalized_alias(value: str) -> str:
    return " ".join(value.casefold().split())


def _valid_text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing {field}")
    return value


def _validate_row(table: str, row: dict) -> dict:
    row = dict(row)
    if row.get("tenant_id") not in TENANTS:
        raise ValueError("invalid tenant_id")
    _valid_text(row.get("source_id"), "source_id")
    if table == "assets":
        for field in ("asset_id", "serial", "model", "lot", "contract_id"):
            _valid_text(row.get(field), field)
        iso_date(row["installed_on"])
        if row.get("region") not in {"US", "EU"}:
            raise ValueError("invalid region")
    elif table == "contracts":
        _valid_text(row.get("contract_id"), "contract_id")
        iso_date(row["starts_on"])
        iso_date(row["ends_on"])
        if row["starts_on"] > row["ends_on"]:
            raise ValueError("inverted contract interval")
        if type(row.get("onsite")) is not int or row["onsite"] not in (0, 1):
            raise ValueError("invalid onsite flag")
        if row.get("currency") != "USD":
            raise ValueError("invalid currency")
    elif table == "invoices":
        for field in ("invoice_id", "asset_id"):
            _valid_text(row.get(field), field)
        iso_date(row["issued_on"])
        if type(row.get("amount_cents")) is not int or row["amount_cents"] < 0:
            raise ValueError("invalid amount_cents")
        if row.get("kind") not in {"charge", "credit"} or row.get("status") not in {"posted", "void"}:
            raise ValueError("invalid invoice kind/status")
        if row.get("currency") != "USD":
            raise ValueError("invalid currency")
    elif table == "aliases":
        _valid_text(row.get("asset_id"), "asset_id")
        _valid_text(row.get("alias"), "alias")
        row["alias_norm"] = normalized_alias(row["alias"])
    return row


def _validate_event(row: dict) -> dict:
    row = dict(row)
    if row.get("tenant_id") not in TENANTS:
        raise ValueError("invalid tenant_id")
    for field in ("event_id", "asset_id", "event_type", "fault_code", "source_id"):
        _valid_text(row.get(field), field)
    if type(row.get("revision")) is not int or row["revision"] < 1:
        raise ValueError("invalid revision")
    row["event_time"] = utc_timestamp(row.get("event_time"))
    row["recorded_at"] = utc_timestamp(row.get("recorded_at"))
    if row.get("status") not in {"open", "closed"}:
        raise ValueError("invalid status")
    return row


def _create_schema(db: sqlite3.Connection) -> None:
    db.executescript("""
        CREATE TABLE assets(tenant_id TEXT NOT NULL, asset_id TEXT NOT NULL, serial TEXT NOT NULL,
          model TEXT NOT NULL, lot TEXT NOT NULL, region TEXT NOT NULL, contract_id TEXT NOT NULL,
          installed_on TEXT NOT NULL, source_id TEXT NOT NULL, PRIMARY KEY(tenant_id, asset_id));
        CREATE TABLE contracts(tenant_id TEXT NOT NULL, contract_id TEXT NOT NULL,
          starts_on TEXT NOT NULL, ends_on TEXT NOT NULL, onsite INTEGER NOT NULL,
          currency TEXT NOT NULL, source_id TEXT NOT NULL, PRIMARY KEY(tenant_id, contract_id));
        CREATE TABLE invoices(tenant_id TEXT NOT NULL, invoice_id TEXT NOT NULL,
          asset_id TEXT NOT NULL, issued_on TEXT NOT NULL, amount_cents INTEGER NOT NULL,
          kind TEXT NOT NULL, status TEXT NOT NULL, currency TEXT NOT NULL,
          source_id TEXT NOT NULL, PRIMARY KEY(tenant_id, invoice_id));
        CREATE TABLE aliases(tenant_id TEXT NOT NULL, alias TEXT NOT NULL, alias_norm TEXT NOT NULL,
          asset_id TEXT NOT NULL, source_id TEXT NOT NULL);
        CREATE INDEX alias_lookup ON aliases(tenant_id, alias_norm);
        CREATE TABLE events(tenant_id TEXT NOT NULL, event_id TEXT NOT NULL, revision INTEGER NOT NULL,
          asset_id TEXT NOT NULL, event_time TEXT NOT NULL, recorded_at TEXT NOT NULL,
          event_type TEXT NOT NULL, fault_code TEXT NOT NULL, status TEXT NOT NULL,
          source_id TEXT NOT NULL, PRIMARY KEY(tenant_id, event_id, revision));
        CREATE INDEX event_lookup ON events(tenant_id, asset_id, event_time, recorded_at);
        CREATE TABLE event_conflicts(tenant_id TEXT NOT NULL, event_id TEXT NOT NULL,
          revision INTEGER NOT NULL, asset_id TEXT NOT NULL, event_time TEXT NOT NULL,
          recorded_at TEXT NOT NULL, source_id TEXT NOT NULL, source_line INTEGER NOT NULL);
        CREATE TABLE documents(doc_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, kind TEXT NOT NULL,
          title TEXT NOT NULL, effective_from TEXT NOT NULL, effective_to TEXT NOT NULL,
          recorded_at TEXT NOT NULL, authority TEXT NOT NULL, scope TEXT NOT NULL,
          supersedes TEXT NOT NULL, path TEXT NOT NULL, content TEXT NOT NULL,
          content_sha256 TEXT NOT NULL);
    """)


def build_foundation(data_dir: Path, out_dir: Path) -> dict:
    """Build a clean SQLite snapshot and deterministic evidence reports.

    Inputs are read only. A failed build leaves the previous database intact.
    """
    data_dir, out_dir = Path(data_dir).resolve(), Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    source = data_dir / "structured" / "source.sqlite"
    telemetry = data_dir / "events" / "telemetry.jsonl"
    doc_manifest = data_dir / "document_manifest.json"
    representation_manifest = data_dir / "representation_manifest.json"
    source_hashes = {str(p.relative_to(data_dir)).replace("\\", "/"): sha256(p)
                     for p in sorted(data_dir.rglob("*")) if p.is_file()}
    snapshot_id = hashlib.sha256(json.dumps(source_hashes, sort_keys=True).encode()).hexdigest()
    report = {"snapshot_id": snapshot_id, "source_hashes": source_hashes,
              "raw_counts": {}, "accepted_counts": {}, "duplicate_counts": {},
              "quarantine_counts": {}, "schema_version": 1}
    quarantine = []
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(prefix="evidence-", suffix=".sqlite", dir=out_dir,
                                         delete=False) as temp:
            temp_path = Path(temp.name)
        db = sqlite3.connect(temp_path)
        try:
            _create_schema(db)
            src = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
            src.row_factory = sqlite3.Row
            try:
                columns = {
                    "assets": ("tenant_id", "asset_id", "serial", "model", "lot", "region", "contract_id", "installed_on", "source_id"),
                    "contracts": ("tenant_id", "contract_id", "starts_on", "ends_on", "onsite", "currency", "source_id"),
                    "invoices": ("tenant_id", "invoice_id", "asset_id", "issued_on", "amount_cents", "kind", "status", "currency", "source_id"),
                    "aliases": ("tenant_id", "alias", "alias_norm", "asset_id", "source_id"),
                }
                for table in TABLES:
                    rows = src.execute(f"SELECT * FROM {table}").fetchall()
                    report["raw_counts"][table] = len(rows)
                    accepted = 0
                    for ordinal, raw in enumerate(rows, 1):
                        row = dict(raw)
                        try:
                            row = _validate_row(table, row)
                            keys = columns[table]
                            db.execute(f"INSERT INTO {table} ({','.join(keys)}) VALUES ({','.join('?' for _ in keys)})",
                                       tuple(row[key] for key in keys))
                            accepted += 1
                        except (ValueError, TypeError, sqlite3.IntegrityError) as exc:
                            quarantine.append({"source": f"structured/source.sqlite:{table}:{ordinal}",
                                               "source_id": row.get("source_id"), "reason": str(exc), "row": row})
                    report["accepted_counts"][table] = accepted
            finally:
                src.close()
            for table, parent, child in (("assets", "contracts", "contract_id"),
                                         ("invoices", "assets", "asset_id"),
                                         ("aliases", "assets", "asset_id")):
                key = "contract_id" if parent == "contracts" else "asset_id"
                rows = db.execute(f"SELECT rowid,* FROM {table} WHERE NOT EXISTS "
                                  f"(SELECT 1 FROM {parent} p WHERE p.tenant_id={table}.tenant_id "
                                  f"AND p.{key}={table}.{child})").fetchall()
                for row in rows:
                    db.execute(f"DELETE FROM {table} WHERE rowid=?", (row[0],))
                    quarantine.append({"source": f"structured/source.sqlite:{table}",
                                       "source_id": row[-1], "reason": f"orphan {parent}"})
                report["accepted_counts"][table] -= len(rows)
            event_groups = defaultdict(list)
            raw_events = 0
            for line_no, line in enumerate(telemetry.read_text(encoding="utf-8").splitlines(), 1):
                raw_events += 1
                try:
                    row = _validate_event(json.loads(line))
                    exists = db.execute("SELECT 1 FROM assets WHERE tenant_id=? AND asset_id=?",
                                        (row["tenant_id"], row["asset_id"])).fetchone()
                    if not exists:
                        raise ValueError("orphan asset")
                    event_groups[(row["tenant_id"], row["event_id"], row["revision"])].append((line_no, row))
                except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
                    quarantine.append({"source": f"events/telemetry.jsonl:{line_no}",
                                       "reason": str(exc), "line": line})
            report["raw_counts"]["events"] = raw_events
            duplicates = 0
            conflicts = 0
            event_fields = ("tenant_id", "event_id", "revision", "asset_id", "event_time",
                            "recorded_at", "event_type", "fault_code", "status", "source_id")
            for group in event_groups.values():
                unique = {}
                for line_no, row in group:
                    unique.setdefault(json.dumps(row, sort_keys=True), []).append((line_no, row))
                duplicates += sum(len(items) - 1 for items in unique.values())
                if len(unique) > 1:
                    conflicts += 1
                    for line_no, row in group:
                        db.execute("INSERT INTO event_conflicts VALUES (?,?,?,?,?,?,?,?)",
                                   (row["tenant_id"], row["event_id"], row["revision"], row["asset_id"],
                                    row["event_time"], row["recorded_at"], row["source_id"], line_no))
                        quarantine.append({"source": f"events/telemetry.jsonl:{line_no}",
                                           "source_id": row["source_id"], "reason": "same-key/same-revision conflict", "row": row})
                else:
                    row = next(iter(unique.values()))[0][1]
                    db.execute(f"INSERT INTO events ({','.join(event_fields)}) VALUES ({','.join('?' for _ in event_fields)})",
                               tuple(row[key] for key in event_fields))
            report["accepted_counts"]["events"] = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            report["duplicate_counts"]["events"] = duplicates
            report["conflicting_event_keys"] = conflicts
            docs = json.loads(doc_manifest.read_text(encoding="utf-8"))
            shared = json.loads(representation_manifest.read_text(encoding="utf-8"))
            for item in shared:
                docs.append({"doc_id": item["logical_id"], "tenant_id": item["tenant_id"],
                             "kind": "manual", "title": item["logical_id"],
                             "effective_from": item["effective_from"], "effective_to": item["effective_to"],
                             "recorded_at": item["recorded_at"], "authority": item["authority"],
                             "scope": item["scope"], "supersedes": "", "path": item["representations"][1]})
            report["raw_counts"]["documents"] = len(docs)
            for item in docs:
                try:
                    if item["tenant_id"] not in TENANTS | {"shared"}:
                        raise ValueError("invalid document tenant")
                    if item["authority"] not in {"normative", "informational", "draft", "untrusted"}:
                        raise ValueError("invalid authority")
                    iso_date(item["effective_from"])
                    if item["effective_to"]:
                        iso_date(item["effective_to"])
                        if item["effective_to"] <= item["effective_from"]:
                            raise ValueError("invalid document interval")
                    utc_timestamp(item["recorded_at"])
                    path = (data_dir / item["path"]).resolve()
                    if not path.is_relative_to(data_dir) or not path.is_file():
                        raise ValueError("invalid document path")
                    content = path.read_text(encoding="utf-8")
                    keys = ("doc_id", "tenant_id", "kind", "title", "effective_from", "effective_to",
                            "recorded_at", "authority", "scope", "supersedes", "path")
                    db.execute(f"INSERT INTO documents ({','.join(keys)},content,content_sha256) "
                               f"VALUES ({','.join('?' for _ in keys)},?,?)",
                               tuple(item[key] for key in keys) + (content, sha256(path)))
                except (ValueError, KeyError, sqlite3.IntegrityError) as exc:
                    quarantine.append({"source": "document_manifest.json", "source_id": item.get("doc_id"),
                                       "reason": str(exc), "row": item})
            report["accepted_counts"]["documents"] = db.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            db.commit()
        finally:
            db.close()
        os.replace(temp_path, out_dir / "evidence.sqlite")
        temp_path = None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    report["quarantine_counts"] = dict(sorted(Counter(x["source"].split(":")[0] for x in quarantine).items()))
    report["quarantined_records"] = len(quarantine)
    (out_dir / "ingestion_report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out_dir / "quarantine.json").write_text(json.dumps(quarantine, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report
