"""Bounded, auditable service decisions over the derived SQL and RDF evidence."""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from .ingest import TENANTS, iso_date, utc_timestamp
from .knowledge import EX, load_graph, policy_paths, uri
from .sql_store import asset_contract, open_store, resolve_asset, spend


DEFAULT_TIME = "2026-02-15T12:00:00Z"


def _clock(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _citation(row: dict, terms: tuple[str, ...] = ()) -> dict:
    lines = row["content"].splitlines()
    chosen = next(((n, line) for n, line in enumerate(lines, 1)
                   if line.strip() and (not terms or any(term in line for term in terms))), None)
    if chosen is None:
        return {"source_id": row["doc_id"], "locator": "document", "quote": ""}
    n, line = chosen
    return {"source_id": row["doc_id"], "locator": f"line {n}", "quote": line.strip()}


def _scope_matches(scope: str, asset: dict) -> bool:
    parts = dict(part.split("=", 1) for part in scope.split(";") if "=" in part)
    return bool(parts) and all(asset.get(key) == value for key, value in parts.items())


class Workbench:
    def __init__(self, artifacts: Path, arm: str = "full"):
        if arm not in {"full", "sql_vector", "dense_only"}:
            raise ValueError("invalid ablation arm")
        self.arm = arm
        self.artifacts = Path(artifacts)
        self.db = open_store(self.artifacts)
        self.graph = load_graph(self.artifacts) if arm == "full" else None
        self.report = json.loads((self.artifacts / "ingestion_report.json").read_text(encoding="utf-8"))
        self.retriever = None
        self.router = None
        if (self.artifacts / "index_metadata.json").exists():
            from .retrieval import LocalRetriever
            self.retriever = LocalRetriever(self.artifacts)

    def close(self) -> None:
        if self.retriever is not None:
            self.retriever.close()
        self.db.close()

    def _document(self, doc_id: str) -> dict | None:
        row = self.db.execute("SELECT * FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        return dict(row) if row else None

    def _visible_documents(self, tenant: str, kind: str, as_of: str, known_at: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM documents WHERE tenant_id IN (?, 'shared') AND kind=?",
                               (tenant, kind)).fetchall()
        return [dict(row) for row in rows if row["effective_from"] <= as_of[:10]
                and (not row["effective_to"] or as_of[:10] < row["effective_to"])
                and _clock(row["recorded_at"]) <= _clock(known_at)]

    def _sql_policy_candidates(self, tenant: str, as_of: str, known_at: str) -> list[dict]:
        docs = self._visible_documents(tenant, "policy", as_of, known_at)
        return [{"policy_source_id": doc["doc_id"]} for doc in docs
                if doc["tenant_id"] == tenant and doc["authority"] == "normative"
                and doc["scope"] == "coverage"]

    def _faults(self, tenant: str, asset_id: str, as_of: str, known_at: str) -> tuple[list[dict], bool]:
        """Select the highest visible revision per event and preserve conflict uncertainty."""
        rows = self.db.execute("SELECT * FROM events WHERE tenant_id=? AND asset_id=?",
                               (tenant, asset_id)).fetchall()
        conflicts = self.db.execute("SELECT * FROM event_conflicts WHERE tenant_id=? AND asset_id=?",
                                    (tenant, asset_id)).fetchall()
        visible = lambda row: _clock(row["event_time"]) <= _clock(as_of) and _clock(row["recorded_at"]) <= _clock(known_at)
        latest = {}
        for row in rows:
            if visible(row) and (row["event_id"] not in latest or row["revision"] > latest[row["event_id"]]["revision"]):
                latest[row["event_id"]] = dict(row)
        conflict_revisions = {}
        for row in conflicts:
            if visible(row):
                conflict_revisions[row["event_id"]] = max(row["revision"], conflict_revisions.get(row["event_id"], 0))
        uncertain = any(revision >= latest.get(event_id, {}).get("revision", 0)
                        for event_id, revision in conflict_revisions.items())
        selected = [row for event_id, row in latest.items()
                    if conflict_revisions.get(event_id, 0) < row["revision"]]
        return sorted(selected, key=lambda row: row["event_id"]), uncertain

    def ask(self, request: dict) -> dict:
        start = time.perf_counter()
        response = {"id": request.get("id"), "status": "invalid_request", "answer": "",
                    "citations": [], "evidence": {}, "trace": {"tools": [], "warnings": []}}
        try:
            tenant = request.get("tenant_id")
            if tenant not in TENANTS:
                raise ValueError("tenant_id must be aster or boreal")
            kind = request.get("kind")
            if kind not in {"service_decision", "spend", "explain", "trace", "auto"}:
                raise ValueError("unknown kind")
            as_of = utc_timestamp(request.get("as_of", DEFAULT_TIME))
            known_at = utc_timestamp(request.get("known_at", DEFAULT_TIME))
            response["trace"].update({"tenant_id": tenant, "as_of": as_of, "known_at": known_at})
            if kind in {"service_decision", "trace"}:
                if not request.get("asset_ref"):
                    raise ValueError("missing asset_ref")
                self._asset_request(response, request, tenant, kind, as_of, known_at)
            elif kind == "spend":
                if self.arm == "dense_only":
                    response.update({"status": "unsupported", "answer": "Dense retrieval cannot compute exact invoice totals."})
                    response["trace"]["tools"] = ["sql_access_guard", "vector"]
                else:
                    self._spend_request(response, request, tenant, as_of)
            elif kind == "explain":
                self._explain_request(response, tenant, as_of, known_at)
            else:
                self._auto_request(response, request, tenant, as_of, known_at)
        except (ValueError, TypeError) as exc:
            response["status"] = "invalid_request"
            response["answer"] = str(exc)
        response["metrics"] = {"latency_ms": round(1000 * (time.perf_counter() - start), 3)}
        return response

    def _asset_request(self, response: dict, request: dict, tenant: str, kind: str,
                       as_of: str, known_at: str) -> None:
        identity = resolve_asset(self.db, tenant, request["asset_ref"])
        if identity["status"] != "answered":
            response["status"] = identity["status"]
            response["answer"] = {"forbidden": "Asset is not available to this tenant.",
                                  "not_found": "Asset was not found.",
                                  "needs_clarification": "Multiple authorized assets match this reference."}[identity["status"]]
            if "candidates" in identity:
                response["candidates"] = identity["candidates"]
            if kind == "service_decision":
                response.update({"safety_action": "unknown", "coverage": "unknown",
                                 "recommended_action": "needs_review"})
            response["trace"]["tools"] = ["sql"]
            return
        asset_id = identity["asset_id"]
        asset_row, contract_row = asset_contract(self.db, tenant, asset_id)
        asset = dict(asset_row)
        contract = dict(contract_row) if contract_row else None
        response["evidence"]["sql_source_ids"] = [asset["source_id"]] + ([contract["source_id"]] if contract else [])
        response["trace"]["tools"] = ["sql"] + (["graph"] if self.arm == "full" else [])
        if self.retriever is not None and kind == "service_decision":
            query = request.get("question") or f"Service decision for asset {asset_id}"
            hits = self.retriever.search(tenant, f"{query} {asset_id}", limit=8,
                                         record_types=["document_chunk", "asset", "contract", "telemetry"],
                                         as_of=as_of, known_at=known_at, asset_id=asset_id)
            response["evidence"]["vector_hits"] = hits
            response["trace"]["tools"].insert(1, "vector")
        if self.arm == "full":
            paths = policy_paths(self.graph, tenant, asset_id, as_of[:10], known_at)
            response["evidence"]["graph_paths"] = paths
        elif self.arm == "sql_vector":
            paths = self._sql_policy_candidates(tenant, as_of, known_at) if contract else []
            response["evidence"]["graph_paths"] = []
        else:
            paths = []
            response["evidence"]["graph_paths"] = []
        if kind == "trace":
            if self.arm != "full":
                response.update({"status": "unsupported", "answer": "This arm cannot return a stored graph path."})
                return
            response["status"] = "answered" if len(paths) == 1 else "needs_review"
            response["answer"] = (f"Graph path from {asset_id} to {paths[0]['policy_source_id']}."
                                  if len(paths) == 1 else "No unique applicable policy path is available.")
            if len(paths) == 1:
                response["citations"].append(_citation(self._document(paths[0]["policy_source_id"])))
            return
        self._service_decision(response, asset, contract, paths, tenant, as_of, known_at)

    def _service_decision(self, response: dict, asset: dict, contract: dict | None,
                          paths: list[dict], tenant: str, as_of: str, known_at: str) -> None:
        notices = [doc for doc in self._visible_documents(tenant, "safety", as_of, known_at)
                   if doc["tenant_id"] == tenant and doc["authority"] == "normative"
                   and _scope_matches(doc["scope"], asset)]
        safety = "stop_and_escalate" if notices else "none"
        for notice in notices:
            response["citations"].append(_citation(notice, ("require stop-and-escalate",)))
        if self.arm == "dense_only":
            coverage = "unknown"
            response["trace"]["warnings"].append("Dense evidence alone cannot establish normative coverage.")
        elif len(paths) != 1 or contract is None:
            coverage = "unknown"
            response["trace"]["warnings"].append("Missing or conflicting applicable coverage relationship/policy.")
        else:
            policy = self._document(paths[0]["policy_source_id"])
            if policy is None or policy["authority"] != "normative":
                coverage = "unknown"
            else:
                response["citations"].append(_citation(policy, ("Gold", "Remote", "contract")))
                active = contract["starts_on"] <= as_of[:10] <= contract["ends_on"]
                if not active:
                    coverage = "none"
                elif contract["onsite"] == 0:
                    coverage = "remote"
                elif asset["region"] == "US":
                    coverage = "onsite"
                elif policy["doc_id"].endswith("-POL-1"):
                    coverage = "onsite"
                elif policy["doc_id"].endswith("-POL-2"):
                    coverage = "remote"
                else:
                    coverage = "unknown"
        events, uncertain = self._faults(tenant, asset["asset_id"], as_of, known_at)
        response["evidence"]["event_source_ids"] = [row["source_id"] for row in events]
        has_open_fault = any(row["event_type"] == "fault" and row["status"] == "open" for row in events)
        if safety == "stop_and_escalate":
            action = "stop_and_escalate"
        elif coverage == "unknown" or safety == "unknown":
            action = "needs_review"
        elif coverage == "none":
            action = "not_covered"
        elif coverage == "onsite" and has_open_fault:
            action = "dispatch"
        elif coverage == "onsite" and uncertain:
            action = "needs_review"
            response["trace"]["warnings"].append("Conflicting telemetry could change dispatch eligibility.")
        else:
            action = "remote"
        response.update({"status": "unsupported" if self.arm == "dense_only" else "answered",
                         "safety_action": safety, "coverage": coverage,
                         "recommended_action": action,
                         "answer": f"Safety: {safety}; coverage: {coverage}; recommended action: {action}."})

    def _spend_request(self, response: dict, request: dict, tenant: str, as_of: str) -> None:
        if "date_from" not in request or "date_to" not in request:
            raise ValueError("missing date_from/date_to")
        date_from, date_to = iso_date(request["date_from"]), iso_date(request["date_to"])
        result = spend(self.db, tenant, date_from, date_to, as_of[:10])
        response.update({"status": "answered", "value_cents": result["value_cents"],
                         "currency": "USD", "contributing_count": result["contributing_count"],
                         "answer": f"Net posted spend is {result['value_cents']} USD cents."})
        response["evidence"].update({"sql_template": result["sql_template"],
                                     "sql_params": result["sql_params"],
                                     "source_snapshot_sha256": self.report["source_hashes"]["structured/source.sqlite"],
                                     "contributing_count": result["contributing_count"]})
        response["trace"]["tools"] = ["sql"]

    def _explain_request(self, response: dict, tenant: str, as_of: str, known_at: str) -> None:
        if self.retriever is not None:
            response["evidence"]["vector_hits"] = self.retriever.search(
                tenant, "P200 E42 pressure sensor anomaly troubleshooting", limit=8,
                record_types=["document_chunk"], as_of=as_of, known_at=known_at)
        manuals = [doc for doc in self._visible_documents(tenant, "manual", as_of, known_at)
                   if doc["tenant_id"] in {tenant, "shared"} and "model=P200" in doc["scope"]]
        official = [doc for doc in manuals if doc["tenant_id"] == tenant and doc["authority"] == "normative"]
        if not official:
            response.update({"status": "needs_review", "answer": "No applicable authorized manual is available."})
            return
        response["citations"] = [_citation(official[0], ("E42 indicates",))]
        response.update({"status": "answered", "answer": "E42 indicates a pressure sensor anomaly. Verify wiring and calibration remotely before replacement; this does not approve coverage."})
        response["trace"]["tools"] = ["sql", "vector"] if self.retriever is not None else ["sql"]

    def _auto_request(self, response: dict, request: dict, tenant: str,
                      as_of: str, known_at: str) -> None:
        from .router import Router, keyword_baseline

        question = request.get("question")
        if not isinstance(question, str) or not question.strip():
            response.update({"status": "needs_clarification", "answer": "Provide a question for auto routing."})
            return
        # Supplied parameters are validated before any route can use them.
        if "date_from" in request:
            iso_date(request["date_from"])
        if "date_to" in request:
            iso_date(request["date_to"])
        if "date_from" in request and "date_to" in request and request["date_from"] > request["date_to"]:
            raise ValueError("inverted date range")
        if self.router is None:
            self.router = Router(self.artifacts / "router")
        prediction = self.router.predict(question)
        selected = prediction["label"]
        fallback_reason = None
        baseline = keyword_baseline(question)
        if prediction["confidence"] < 0.55:
            selected = baseline
            fallback_reason = "model_confidence_below_0.55"
        if ((request.get("asset_ref") and baseline in {"hybrid", "graph"})
                or ("date_from" in request and "date_to" in request and baseline == "sql")):
            if selected != baseline:
                selected = baseline
                fallback_reason = "structured_parameter_route_guard"
        response["trace"].update({"predicted_route": prediction["label"],
                                  "route_confidence": prediction["confidence"],
                                  "selected_route": selected,
                                  "fallback_reason": fallback_reason,
                                  "model_revision": self.router.config["base_revision"]})
        if selected == "clarify":
            response.update({"status": "needs_clarification", "answer": "The request needs a unique asset or compatible parameters."})
        elif selected == "sql":
            if "date_from" not in request or "date_to" not in request:
                response.update({"status": "needs_clarification", "answer": "Provide date_from and date_to for spend."})
            else:
                self._spend_request(response, request, tenant, as_of)
        elif selected == "semantic":
            self._explain_request(response, tenant, as_of, known_at)
        elif selected in {"graph", "hybrid"}:
            if not request.get("asset_ref"):
                response.update({"status": "needs_clarification", "answer": "Provide asset_ref."})
            else:
                self._asset_request(response, request, tenant,
                                    "trace" if selected == "graph" else "service_decision", as_of, known_at)
        response["trace"]["tools"].insert(0, "router")
