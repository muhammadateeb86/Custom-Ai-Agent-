"""Materialized RDF relationships, SHACL validation, and scoped path queries."""

from __future__ import annotations

import hashlib
import json
from contextlib import closing
from datetime import datetime
from pathlib import Path

from rdflib import BNode, Graph, Literal, Namespace, RDF, URIRef
from rdflib.namespace import XSD
from pyshacl import validate

from .sql_store import open_store


EX = Namespace("https://example.invalid/service#")
SH = Namespace("http://www.w3.org/ns/shacl#")
ROOT = Path(__file__).resolve().parents[1]


def uri(kind: str, tenant: str, identifier: str) -> URIRef:
    return URIRef(f"urn:service:{kind}:{tenant}:{identifier}")


def _literal_date(value: str) -> Literal:
    return Literal(value, datatype=XSD.date)


def _literal_time(value: str) -> Literal:
    return Literal(value, datatype=XSD.dateTime)


def _assertion(graph: Graph, subject: URIRef, predicate: URIRef, obj: URIRef,
               source_id: str) -> None:
    graph.add((subject, predicate, obj))
    canonical = f"{subject}|{predicate}|{obj}|{source_id}".encode()
    claim = URIRef("urn:service:assertion:" + hashlib.sha256(canonical).hexdigest())
    graph.add((claim, RDF.type, EX.Assertion))
    graph.add((claim, EX.assertionSubject, subject))
    graph.add((claim, EX.assertionPredicate, predicate))
    graph.add((claim, EX.assertionObject, obj))
    graph.add((claim, EX.sourceId, Literal(source_id)))


def build_graph(artifacts: Path, ontology_dir: Path | None = None) -> dict:
    artifacts = Path(artifacts)
    ontology_dir = Path(ontology_dir or ROOT / "ontology")
    graph = Graph()
    graph.bind("ex", EX)
    graph.parse(ontology_dir / "seed_vocabulary.ttl", format="turtle")
    with closing(open_store(artifacts)) as db:
        assets = [dict(row) for row in db.execute("SELECT * FROM assets ORDER BY tenant_id,asset_id")]
        contracts = [dict(row) for row in db.execute("SELECT * FROM contracts ORDER BY tenant_id,contract_id")]
        docs = [dict(row) for row in db.execute("SELECT * FROM documents ORDER BY tenant_id,doc_id")]
        events = [dict(row) for row in db.execute("SELECT * FROM events ORDER BY tenant_id,event_id,revision")]
    for row in contracts:
        node = uri("contract", row["tenant_id"], row["contract_id"])
        graph.add((node, RDF.type, EX.Contract))
        graph.add((node, EX.tenantId, Literal(row["tenant_id"])))
        graph.add((node, EX.sourceId, Literal(row["source_id"])))
    for row in docs:
        node = uri("document", row["tenant_id"], row["doc_id"])
        graph.add((node, RDF.type, EX.Document))
        if row["kind"] == "policy":
            graph.add((node, RDF.type, EX.Policy))
        if row["kind"] == "safety":
            graph.add((node, RDF.type, EX.SafetyNotice))
        for prop, field in ((EX.tenantId, "tenant_id"), (EX.sourceId, "doc_id"),
                            (EX.contentHash, "content_sha256"), (EX.authority, "authority"),
                            (EX.scope, "scope")):
            graph.add((node, prop, Literal(row[field])))
        graph.add((node, EX.effectiveFrom, _literal_date(row["effective_from"])))
        if row["effective_to"]:
            graph.add((node, EX.effectiveTo, _literal_date(row["effective_to"])))
        graph.add((node, EX.recordedAt, _literal_time(row["recorded_at"])))
    for row in assets:
        node = uri("asset", row["tenant_id"], row["asset_id"])
        contract = uri("contract", row["tenant_id"], row["contract_id"])
        graph.add((node, RDF.type, EX.Asset))
        graph.add((node, EX.tenantId, Literal(row["tenant_id"])))
        graph.add((node, EX.sourceId, Literal(row["source_id"])))
        _assertion(graph, node, EX.hasContract, contract, row["source_id"])
        for doc in docs:
            if (doc["tenant_id"] == row["tenant_id"] and doc["kind"] == "safety"
                    and doc["authority"] == "normative" and
                    _scope_matches(doc["scope"], row)):
                notice = uri("document", doc["tenant_id"], doc["doc_id"])
                _assertion(graph, node, EX.subjectToSafetyNotice, notice, doc["doc_id"])
    for row in contracts:
        contract = uri("contract", row["tenant_id"], row["contract_id"])
        for doc in docs:
            if (doc["tenant_id"] == row["tenant_id"] and doc["kind"] == "policy"
                    and doc["authority"] == "normative" and doc["scope"] == "coverage"):
                policy = uri("document", doc["tenant_id"], doc["doc_id"])
                _assertion(graph, contract, EX.coveredByPolicy, policy, doc["doc_id"])
    for row in events:
        node = uri("event", row["tenant_id"], f"{row['event_id']}:r{row['revision']}")
        asset = uri("asset", row["tenant_id"], row["asset_id"])
        graph.add((node, RDF.type, EX.TelemetryEvent))
        graph.add((node, EX.tenantId, Literal(row["tenant_id"])))
        graph.add((node, EX.sourceId, Literal(row["source_id"])))
        graph.add((node, EX.eventTime, _literal_time(row["event_time"])))
        graph.add((node, EX.recordedAt, _literal_time(row["recorded_at"])))
        _assertion(graph, asset, EX.hasTelemetryEvent, node, row["source_id"])
    graph_path = artifacts / "evidence_graph.ttl"
    graph.serialize(destination=graph_path, format="turtle")
    shapes = Graph().parse(ontology_dir / "seed_shapes.ttl", format="turtle")
    validation = validation_summary(graph, shapes)
    (artifacts / "graph_validation.json").write_text(json.dumps(validation, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    fixtures = {name: validation_summary(Graph().parse(ontology_dir / f"{name}_fixture.ttl", format="turtle"), shapes)
                for name in ("valid", "invalid")}
    (artifacts / "fixture_validation.json").write_text(json.dumps(fixtures, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report = {"triples": len(graph), "assets": len(assets), "contracts": len(contracts),
              "documents": len(docs), "events": len(events), "validation_conforms": validation["conforms"]}
    (artifacts / "graph_report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if not validation["conforms"]:
        raise ValueError("Materialized graph failed SHACL validation")
    return report


def _scope_matches(scope: str, asset: dict) -> bool:
    parts = dict(part.split("=", 1) for part in scope.split(";") if "=" in part)
    return bool(parts) and all(asset.get(key) == value for key, value in parts.items())


def validation_summary(graph: Graph, shapes: Graph) -> dict:
    conforms, results, _ = validate(graph, shacl_graph=shapes, inference="none", advanced=True)
    findings = []
    for item in results.subjects(RDF.type, SH.ValidationResult):
        shape = results.value(item, SH.sourceShape)
        findings.append({
            "focus_node": str(results.value(item, SH.focusNode) or ""),
            "message": str(results.value(item, SH.resultMessage) or ""),
            "source_shape": str(shape) if shape and not isinstance(shape, BNode) else "property_constraint",
            "constraint": str(results.value(item, SH.sourceConstraintComponent) or "").rsplit("#", 1)[-1],
        })
    return {"conforms": bool(conforms), "violations": sorted(findings, key=lambda x: (x["focus_node"], x["message"]))}


def load_graph(artifacts: Path) -> Graph:
    return Graph().parse(Path(artifacts) / "evidence_graph.ttl", format="turtle")


def _assertion_source(graph: Graph, subject: URIRef, predicate: URIRef, obj: URIRef) -> str | None:
    for claim in graph.subjects(EX.assertionSubject, subject):
        if (claim, EX.assertionPredicate, predicate) in graph and (claim, EX.assertionObject, obj) in graph:
            source = graph.value(claim, EX.sourceId)
            if source:
                return str(source)
    return None


def policy_paths(graph: Graph, tenant_id: str, asset_id: str, as_of_date: str,
                 known_at: str) -> list[dict]:
    """Query stored triples and return only policy paths visible to the caller at both clocks."""
    if tenant_id not in {"aster", "boreal"}:
        return []
    asset = uri("asset", tenant_id, asset_id)
    if (asset, EX.tenantId, Literal(tenant_id)) not in graph:
        return []
    paths = []
    query = """PREFIX ex: <https://example.invalid/service#>
      SELECT ?contract ?policy ?start ?end ?recorded WHERE {
        ?asset ex:hasContract ?contract . ?contract ex:coveredByPolicy ?policy .
        ?contract ex:tenantId ?tenant . ?policy ex:tenantId ?tenant ;
          ex:authority "normative" ; ex:scope "coverage" ;
          ex:effectiveFrom ?start ; ex:recordedAt ?recorded .
        OPTIONAL { ?policy ex:effectiveTo ?end }
      }"""
    for contract, policy, start, end, recorded in graph.query(query, initBindings={"asset": asset, "tenant": Literal(tenant_id)}):
        recorded_time = datetime.fromisoformat(str(recorded).replace("Z", "+00:00"))
        known_time = datetime.fromisoformat(known_at.replace("Z", "+00:00"))
        if not (str(start) <= as_of_date and (end is None or as_of_date < str(end))
                and recorded_time <= known_time):
            continue
        asset_source = _assertion_source(graph, asset, EX.hasContract, contract)
        policy_source = _assertion_source(graph, contract, EX.coveredByPolicy, policy)
        if not asset_source or not policy_source:
            continue
        paths.append({
            "nodes": [str(asset), str(contract), str(policy)],
            "edges": [
                {"type": "hasContract", "from": str(asset), "to": str(contract), "source_id": asset_source},
                {"type": "coveredByPolicy", "from": str(contract), "to": str(policy), "source_id": policy_source},
            ],
            "policy_source_id": str(graph.value(policy, EX.sourceId)),
        })
    return sorted(paths, key=lambda x: x["policy_source_id"])
