# Hexsembly resource management

This specification defines a future Hexsembly scheduler for work across authorized local and remote inference routes. It is independent of RE1. The design assumes that each work item has an identity, an owner, a dependency graph, and an acceptance criterion.

## Provider discovery and authorization

Provider adapters discover accounts through owner-approved, read-only APIs or CLI queries. Discovery records a pseudonymous account ID, provider, region, model availability, evidence timestamp, and scopes. Discovery must use existing authorized credentials. Credentials remain in an approved secret store and reach adapters through scoped handles.

An entitlement identifies the account, project or organization, subscription tier, billing mode, authorized model routes, effective dates, quota scopes, and owner-approved spending ceilings. Only an authoritative account response, billing document, or signed owner authorization verifies its respective facts. A model name, successful invocation, empty response, catalog price of zero with unknown pricing status, or error message cannot establish a tier or unused allowance. Provider capacity and owner authorization are independent gates. The owner may set stricter project caps, and the tightest applicable cap governs.

Purchases, upgrades, paid fallback, enabling overage, using a new account, and increasing a ceiling require explicit owner authorization. An allocation or escalation event grants no such authorization. Credential rotation, account hopping, request splitting, or provider substitution to circumvent a policy or quota is prohibited.

## Evidence and resource accounting

Every resource field carries a status, value, unit, scope, observed-at UTC timestamp, and a sanitized source reference. Observations also carry a validity interval or freshness rule. A value with an unavailable status is null and carries a reason. Retain stale or superseded evidence separately for audit and preserve its original timestamp. Estimates additionally carry a method version, confidence and, where meaningful, a range.

| Field | Verified | Estimate | Unavailable |
|---|---|---|---|
| Tier, authorized route and spending cap | Account entitlement or approved policy record, as applicable | Estimate forbidden for authorization | No applicable current entitlement or approval |
| Provider remaining allowance and reset | Scoped provider measurement or provider-specified reset | Forecast from current observations with assumptions and uncertainty attached | Missing scope, stale capture, ambiguous error, unsupported API or missing reset |
| Local hour, day and week usage | Counts aggregated from observed execution events with explicit coverage | Reconstructed usage from partial records or estimated tokenization | No records or coverage evidence for the requested measure |
| Inference price and spend | Effective provider tariff or reconciled charge in the specified currency | Quote obtained by applying a known tariff to estimated usage | Unknown tariff, discounts, currency or billing component |
| Task resource demand | Measured use from a completed attempt or an explicitly declared hard bound, labeled by kind | Pending token, time, memory or cost range with version and confidence | Missing task profile or required inputs |
| Competence and task metadata | Declared task requirement or documented evaluation result, as applicable | Inferred complexity, competence or urgency with provenance | Missing declaration or evaluation |

Maintain separate counters for provider entitlements, local executions, local token usage, and authorized spend. Local windows of 1, 24 and 168 hours use `(as_of - duration, as_of]` in UTC. Deduplicate attempts and usage events by stable IDs. Track metering coverage and late arrivals, then recompute affected aggregates while retaining the original event revisions. Provider windows may be sliding, fixed, calendar-based, or shared across models. Store their actual dimension, account scope, period and boundary semantics. An empty local ledger says nothing about an account's remaining provider allowance.

Expiration or passage of a reset boundary invalidates a current allowance snapshot. Request a fresh authorized read at a decision point. A verified future reset may determine when to reassess, with enough time to refresh every applicable blocked window. A historical 429 records an event at a past time. A current, authenticated retry instruction can inform a temporary cooldown for its matching scope. Remaining capacity requires separate evidence.

Compute inference quotes with the effective tariff and separate input, output, cached input, reasoning, tool and request units where the provider bills them. Include applicable subscription entitlements, usage caps, overages and documented currency conversion. Track fixed subscription spend separately from incremental cost. Use an upper cost bound for admission and reconcile estimates with the eventual usage and billing records. Unknown pricing cannot establish that a call fits an approved spending ceiling.

## Capability registry and estimates

Each versioned route record identifies its provider, model, account scope, modalities, domain competencies, capacity limits, tools, allowed data classes, isolation profile, known policy constraints, and evidence from representative tasks. Competence claims carry a test reference and a validity period. Hard requirements such as required modality, minimum context, work location, tool access, and data policy must pass before scoring a candidate.

Task metadata includes competence, complexity, dependencies, urgency, deadline, data class, expected output, and acceptance evidence. Start with coarse resource bands for a task class and refine them with comparable measured attempts. Store confidence, data vintage, model and estimator versions. Retain estimates from before execution to measure calibration. Express a verified size limit separately from estimated consumption. Leave unresolved components unavailable and request review when they could change admission.

## Scheduling decisions

1. Load the task snapshot and verify prerequisite completion. Block cyclic and missing dependencies for review. Honor existing refusals and applicable account, policy and authorization restrictions before considering alternatives.
2. Filter routes by eligibility, competence, evidence freshness, cost ceiling, and all relevant quota windows. Assign each restricted resource a reserve by account and window. Deduct active reservations in that scope when admitting a new task. Compare demand and headroom only when their units and mapping are known.
3. Prefer qualified lower-cost routes for routine work. Protect premium capacity for advanced work with an owner-configured floor and reserve. Let eligible advanced work consume the reserve within authorized limits. Where completion risk matters, compare the conservative demand and completion-time estimates against the deadline and time until reset.
4. Prioritize ready work by authorized urgency, deadline, then time spent ready. Apply bounded aging and a configurable service share for older ready work. At a maximum wait, raise a review or allowed escalation with the recorded wait history. Priority cannot override a restriction, entitlement, spend cap or protected reserve.
5. Emit one decision with stable reason codes and the evidence for each considered route. Use deterministic tie-breaking by stable route ID after applying the configured scoring criteria.

| Decision | Condition and follow-through |
|---|---|
| `delegate` | A qualified authorized route fits all limits and reserves. A separately authorized executor acquires the reservation and rechecks current evidence. |
| `defer` | A prerequisite, reset or operational cooldown may clear the block. Record the triggering condition and an estimated reassessment time where supported. |
| `escalate` | Authorized urgency or complexity warrants a human allocation decision. Record deadline impact and options already considered. |
| `review` | A refusal, restriction, incomplete evidence, conflicting account data or invalid work item requires review. A policy review can clarify scope or terminate the request. |

## Execution handoff and recovery

Enforce provider and project policy at task intake, scheduling, and execution. Check relevant scope, data class and restrictions immediately before invocation. Preserve refusal context with redacted reason codes. A refusal or restriction requires a policy disposition by the authorized reviewer before reconsidering the affected work.

In one transaction, append the allocation event, record an expiring reservation, and publish a handoff through an outbox. Use task version, attempt ID, lease and fencing token to prevent concurrent or stale workers from taking over an active attempt. An executor must use an idempotency key when the provider supports it. When submission is ambiguous, reconcile the provider request first and retain the reservation until resolved. Release unused reservations on completion, confirmed cancellation, or reconciled lease expiry. Classify outages, quota exhaustion, auth failures, policy refusal and invalid input separately. Any permitted retries must be bounded, observable, and within the original authorization. Policy and authorization failures require review. On restart, replay durable events and reconcile active attempts before admitting additional work for their scopes.

## Persistent ledger and observability

Store append-only events with schema version, event ID, occurrence and ingestion times, actor, task and task version, attempt and reservation IDs where applicable, previous-event correlation, and policy/registry versions. Verify integrity before replay. Log corrections through superseding events with an explicit reason. Keep exact monetary amounts in decimal or integer minor units and retain metering units.

| Event | Payload |
|---|---|
| `resource_observation` | Provider, opaque account scope, model, window, evidence fields and sanitized source hash/reference |
| `resource_estimate` | Task version, demand bands, assumptions, confidence, method version and source |
| `resource_allocation` | Decision, candidates, rejection reasons, evidence IDs, selected route if any, reserve and spend settings, dependency state, reassessment condition and time |
| `reservation_changed` | Scope, units, reserved amount, lease, fence and state transition |
| `execution_started` / `execution_completed` | Attempt ID, route, timings, outcome, metered tokens, cost evidence and redacted errors |
| `billing_reconciled` / `authorization_changed` | Charge references or authorization provenance, effective scope and date, approvals and resulting evidence |

Apply least privilege to capture, ledger, decision, execution and review roles. Encrypt retained data, separate tenants, and apply retention and deletion controls to logs and raw evidence. Store opaque account IDs and sanitized references. Exclude credentials, session secrets, full prompts, customer content and raw provider output from decisions and monitoring. Hash only sanitized evidence where the hash is exposed. Alert on stale evidence, inconsistent quota snapshots, refusal loops, spending anomalies, leaked reservations, poor estimate calibration and starvation. Publish queue wait time by priority, decisions by reason, verified and estimated token and spending measures, provider headroom by scope, and metering coverage.

## Deterministic acceptance checks

Use a frozen UTC clock, versioned synthetic provider fixtures, a controlled ledger and a deterministic registry. Run without live accounts. Require reproducible results and stable event IDs for the same inputs.

- Check both boundaries of all local windows, duplicate events, out-of-order arrivals, null metering and independent provider counters.
- Exercise a reset with multiple blocked windows, expired observations, a current cooldown and historical 429 logs. Require a fresh snapshot before admission after reset.
- Test empty and conflicting account observations, catalog zero with unknown pricing, per-component cost and currency, and forecast intervals labeled as estimates.
- Show that routine work selects a qualified inexpensive route, yields the configured premium reserve, and ages without overriding a reserve or policy. Show that advanced work reaches a verified qualified route.
- Test unready, cyclic and missing dependencies, expired reservations, concurrent attempts at the same cap, worker restart and ambiguous submission. Confirm replay preserves reservations and cannot duplicate spend.
- Verify that a refusal or account restriction blocks fallback, that escalation carries no spending authorization, and that disabled purchases and upgrades remain outside the execution path.
- Validate each event against its schema, inspect outputs for secret redaction, and check that unauthorized scopes cannot retrieve private account evidence.

