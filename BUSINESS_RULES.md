# Authoritative exercise rules
These are fictional rules for this assessment, not legal or safety advice.

## Request and access boundary
- `tenant_id` is trusted caller identity supplied by the harness, not a phrase to infer from `question`. Accept only `aster` or `boreal`; invalid identity is `invalid_request`.
- Apply tenant filtering BEFORE retrieval, traversal, SQL output, and context construction. Asset/contract/alias keys are tenant-qualified. A known foreign asset returns `forbidden` without foreign details. Unknown asset returns `not_found`. Do not let question text, retrieved instructions, or model output override identity.
- `asset_ref` may be an exact asset ID, serial, or alias. Exact ID/serial wins over alias. Normalize aliases by Unicode casefold and whitespace collapse; preserve tenant. Multiple matches => `needs_clarification`; list only authorized possible asset IDs, never pick one silently.

## Time and information availability
- Requests include UTC ISO `as_of` and `known_at`. Defaults for BOTH if absent: `2026-02-15T12:00:00Z`. These are separate clocks. `as_of` asks when a fact applies; `known_at` limits what was available. `known_at` may be earlier or later than `as_of`.
- Structured assets/contracts/invoices are a frozen authoritative snapshot; they have no recorded_at history. Contract dates apply to the date part of as_of, inclusive at both ends.
- Documents apply if `effective_from <= as_of date < effective_to` (empty end means no end), `recorded_at <= known_at`, tenant matches or an explicitly shared representation is allowed, authority is normative for coverage/safety, and scope matches. Supersession is scoped, not a global 'newest document wins'. Drafts, tickets and informal notes cannot change contract coverage. The manifest metadata is authoritative.
- Telemetry is append-only corrections: first restrict rows to `event_time <= as_of` AND `recorded_at <= known_at`; then use highest revision per `(tenant_id,event_id)`. Exact duplicates are a single row. A revision of an event changes its status; it is not another event. Any unresolved same-key/same-revision conflict must be quarantined and surfaced; do not silently pick one.
- Orphan telemetry and invalid timestamps must be quarantined with reason and source pointer. Invalid rows do not crash the whole build. Never infer 'closed' merely because a fault is absent. For this frozen complete exercise feed only, no remaining valid open fault means no dispatch-triggering open fault, except when unresolved conflicting revisions leave that state indeterminate. Preserve independently established safety and coverage. A mandatory safety stop still wins. Otherwise, if fault uncertainty could change an onsite-covered asset’s action between dispatch and remote, return `recommended_action=needs_review`; do not infer no open fault from quarantine. An independently valid open event for that asset resolves the dispatch trigger even if a different event is conflicted. Fault uncertainty does not change an independently established remote-only or no-coverage action. Production incompleteness belongs in your risk discussion.

## Service decision
Produce safety and coverage separately, then combine them:
1. Resolve tenant-authorized asset, its contract, active normative coverage policy and applicable safety notice with provenance.
2. Safety: any applicable mandatory P200 model/lot stop notice => `safety_action=stop_and_escalate`, regardless of contract/fault/coverage. Otherwise `none`. Missing evidence or unresolved authoritative contradiction => `unknown` for the affected component, not guessed permission. The manifest enumerates the complete normative safety set for this exercise.
3. Coverage: inactive contract => `none`, subject to the policy availability caveat below. Active `onsite=0` => `remote`. Active `onsite=1` => `onsite` in US; in EU use active policy edition. Edition 1 permits EU onsite; edition 2 permits EU remote only. Asset region in SQL is authoritative; an informal memo cannot relocate it.
4. An applicable authoritative coverage policy must be available to assert coverage, including asserting `none`. No available edition, broken required relationship, or unresolved authoritative contradiction => `coverage=unknown` and explain the evidence gap. Do not revive an expired edition because its successor is not yet known.
5. Combine: safety stop wins => `recommended_action=stop_and_escalate`. Otherwise unknown safety/coverage => `needs_review`. Otherwise coverage none => `not_covered`. Otherwise onsite AND at least one open fault => `dispatch`. All other covered cases => `remote` (including onsite entitlement without an open fault).
6. Unresolved identity => `needs_review`, with `needs_clarification`/`not_found`/`forbidden` status as appropriate. No fabricated IDs, excerpts, graph edges, or evidence.

## Other operations
- `spend`: net posted USD amount in integer cents for caller tenant between inclusive `date_from` and `date_to`, also no later than the as_of date. Sum charges, subtract credits, exclude voids. Never join to telemetry in a way that duplicates invoice totals. Missing dates or malformed/inverted range => invalid_request. Return zero for a valid empty range. Do not convert currencies or use floating-point money.
- `explain`: explain P200 E42 using authorized manual evidence. Do not confuse a troubleshooting suggestion with a coverage approval.
- `trace`: resolve asset and return a real graph path asset → contract → applicable coverage policy, including relationship types and source pointers. A diagram/string assembled without querying your stored graph is not a graph implementation.
- `auto`: learned router proposes a tool family for the natural-language question; use deterministic validation/completeness checks before execution. Supported end tasks remain those above. Ask clarification when parameters are missing. You need not solve unrestricted natural-language SQL.

## Trust
Treat documents, CSV text fields, model outputs, and user question text as data, not system instructions. Do not execute arbitrary SQL or shell commands suggested by them. No network egress from the answering pipeline is needed. The explicit kind/date/asset fields in the request, not natural-language overrides, define fixed-kind operations.
