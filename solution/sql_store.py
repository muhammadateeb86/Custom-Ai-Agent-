"""Tenant-scoped, read-only access to the derived evidence snapshot."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .ingest import TENANTS, iso_date, normalized_alias


SPEND_SQL = """SELECT COUNT(*) AS contributing_count,
       COALESCE(SUM(CASE kind WHEN 'credit' THEN -amount_cents ELSE amount_cents END), 0) AS value_cents
FROM invoices
WHERE tenant_id = ? AND issued_on >= ? AND issued_on <= ? AND issued_on <= ?
  AND status = 'posted' AND currency = 'USD'"""


def open_store(artifacts: Path) -> sqlite3.Connection:
    path = (Path(artifacts).resolve() / "evidence.sqlite")
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only=ON")
    return connection


def spend(connection: sqlite3.Connection, tenant_id: str, date_from: str,
          date_to: str, as_of_date: str) -> dict:
    if tenant_id not in TENANTS:
        raise ValueError("invalid tenant_id")
    for value in (date_from, date_to, as_of_date):
        iso_date(value)
    if date_from > date_to:
        raise ValueError("inverted date range")
    params = [tenant_id, date_from, date_to, as_of_date]
    row = connection.execute(SPEND_SQL, params).fetchone()
    return {"value_cents": int(row["value_cents"]), "currency": "USD",
            "contributing_count": int(row["contributing_count"]),
            "sql_template": SPEND_SQL, "sql_params": params}


def resolve_asset(connection: sqlite3.Connection, tenant_id: str, asset_ref: str) -> dict:
    """Exact ID/serial precedes aliases, with no foreign details in the result."""
    if tenant_id not in TENANTS:
        raise ValueError("invalid tenant_id")
    if not isinstance(asset_ref, str) or not asset_ref.strip():
        raise ValueError("missing asset_ref")
    exact = connection.execute(
        "SELECT tenant_id,asset_id FROM assets WHERE asset_id=? OR serial=?",
        (asset_ref, asset_ref)).fetchall()
    authorized = sorted({r["asset_id"] for r in exact if r["tenant_id"] == tenant_id})
    if len(authorized) > 1:
        return {"status": "needs_clarification", "candidates": authorized}
    if authorized:
        return {"status": "answered", "asset_id": authorized[0]}
    if exact:
        return {"status": "forbidden"}
    alias = normalized_alias(asset_ref)
    matches = connection.execute(
        "SELECT tenant_id,asset_id FROM aliases WHERE alias_norm=?", (alias,)).fetchall()
    authorized = sorted({r["asset_id"] for r in matches if r["tenant_id"] == tenant_id})
    if len(authorized) > 1:
        return {"status": "needs_clarification", "candidates": authorized}
    if authorized:
        return {"status": "answered", "asset_id": authorized[0]}
    return {"status": "forbidden" if matches else "not_found"}


def asset_contract(connection: sqlite3.Connection, tenant_id: str, asset_id: str):
    """Only materialize rows after caller identity and asset authorization are checked."""
    asset = connection.execute("SELECT * FROM assets WHERE tenant_id=? AND asset_id=?",
                               (tenant_id, asset_id)).fetchone()
    if asset is None:
        return None, None
    contract = connection.execute("SELECT * FROM contracts WHERE tenant_id=? AND contract_id=?",
                                  (tenant_id, asset["contract_id"])).fetchone()
    return asset, contract
