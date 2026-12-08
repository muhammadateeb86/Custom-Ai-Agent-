"""Guided terminal interface for the bounded service workbench."""

from __future__ import annotations

import json
from pathlib import Path

from .decision import DEFAULT_TIME, Workbench


KINDS = {
    "service": "service_decision",
    "spend": "spend",
    "explain": "explain",
    "trace": "trace",
    "auto": "auto",
}


def _prompt(label: str) -> str:
    return input(label).strip()


def _print_response(response: dict, full: bool) -> None:
    if full:
        print(json.dumps(response, indent=2, ensure_ascii=False))
        return
    print(f"\nStatus: {response['status']}")
    print(f"Answer: {response['answer']}")
    if "value_cents" in response:
        print(f"Amount: {response['value_cents']} {response['currency']} cents")
    if response.get("candidates"):
        print("Possible assets: " + ", ".join(response["candidates"]))
    if response.get("citations"):
        print("Citations: " + ", ".join(
            f"{item['source_id']} ({item['locator']})" for item in response["citations"]))
    evidence = response.get("evidence", {})
    for label, key in (("SQL sources", "sql_source_ids"), ("Event sources", "event_source_ids")):
        if evidence.get(key):
            print(f"{label}: " + ", ".join(evidence[key]))
    paths = evidence.get("graph_paths", [])
    if paths:
        print("Graph policy: " + ", ".join(path["policy_source_id"] for path in paths))
    print("Tools: " + ", ".join(response.get("trace", {}).get("tools", [])))
    print()


def chat(artifacts: Path, tenant: str, *, full: bool = False) -> None:
    """Ask repeatedly without creating request files; keep required fields explicit."""
    print(f"Service workbench | tenant: {tenant} | default time: {DEFAULT_TIME}")
    print("Tasks: service, spend, explain (P200 E42), trace, auto; type quit to exit.")
    with_workbench = Workbench(artifacts)
    try:
        number = 0
        while True:
            try:
                choice = _prompt("\nTask: ").casefold()
                if choice in {"quit", "exit", "q"}:
                    break
                if choice not in KINDS:
                    print("Choose service, spend, explain, trace, auto, or quit.")
                    continue
                number += 1
                request = {"id": f"interactive-{number}", "tenant_id": tenant,
                           "kind": KINDS[choice]}
                question = _prompt("Question (optional for fixed tasks): ")
                if question:
                    request["question"] = question
                if choice in {"service", "trace", "auto"}:
                    asset = _prompt("Asset ID, serial, or alias (Enter if unavailable): ")
                    if asset:
                        request["asset_ref"] = asset
                if choice in {"spend", "auto"}:
                    start = _prompt("Date from YYYY-MM-DD (Enter if not needed): ")
                    end = _prompt("Date to YYYY-MM-DD (Enter if not needed): ")
                    if start:
                        request["date_from"] = start
                    if end:
                        request["date_to"] = end
                as_of = _prompt(f"As of UTC [{DEFAULT_TIME}]: ")
                known_at = _prompt(f"Known at UTC [{DEFAULT_TIME}]: ")
                if as_of:
                    request["as_of"] = as_of
                if known_at:
                    request["known_at"] = known_at
                _print_response(with_workbench.ask(request), full)
            except (EOFError, KeyboardInterrupt):
                print("\nSession ended.")
                break
    finally:
        with_workbench.close()
