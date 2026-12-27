# AI FinOps Toolkit

Read-only, metadata-only AI usage and cost reporting.

**Release candidate 1.0.0rc1; not a stable v1.0 release.** This is a minimal portable implementation; existing private infrastructure, data, accounts and configurations are not bundled.

## Tested environments

The [public RC CI](https://github.com/zebadee2kk/ai-finops-toolkit/actions/runs/50516156011) passed Ubuntu Python 3.11/3.12/3.13, macOS Python 3.12 and Windows Python 3.12. Other runtime/OS combinations are not qualified.

Optional: retrieve daily aggregate usage from your own LiteLLM gateway. See the [adapter guide](docs/LITELLM-DAILY.md).

## Quickstart
Python 3.11+ (author-verified locally on Python 3.12 and 3.13 Linux).
```bash
python -m pip install .
ai-finops-toolkit demo
ai-finops-toolkit report --input examples/usage.jsonl --prices examples/prices.json
```
Both use synthetic inputs; the included prices are invented, not current provider rates. Add `--workload synthetic-workload` only to show that approved group. No external billing/account API or live collection.

Add `--format text` for a report to read rather than process. JSON is the default. [Report format](docs/REPORT-FORMAT.md) describes both.

## Data contract
JSONL records use `schema_version: 1` and explicit source, event_id, timezone-aware timestamp, provider and model labels. Optional workload. Four non-overlapping token counters: input_tokens (uncached), output_tokens, cache_read_tokens, cache_write_tokens. A null/omitted count is unknown, not zero. For no usage of a category use 0. Values must be nonnegative integers, no booleans. Optional actual cost is a decimal string with paired three-character currency; no float money. Unknown fields/duplicate JSON keys rejected. Do not include content, identifiers that are sensitive, endpoints, account keys or raw logs.

Prices are a JSON array with provider/model, effective_at, currency, source_ref, and per-million rates for the **four disjoint counters** (decimal strings or null). Rate catalogues are operator-provided and must reflect actual billing units; unsupported units/currencies are not converted. Latest effective price at or before event time is used. No estimate when any counter is unknown or a nonzero category lacks a rate. The library's explicit `estimate_detail(record)` exposes the chosen effective date and source reference to the local caller; default aggregates omit those references.

## Function and limitations
- Deduplicates exact identical records by (source, event_id); conflicting duplicates fail. Input window [start,end) in API. Usage totals include known counts only, and unknown coverage is reported separately. **A `sum` of 0 does not prove zero use:** check `records_known` and `records_unknown` first ([report format](docs/REPORT-FORMAT.md)).
- Distinct reported actual costs from input versus estimated-only costs; aggregate separately per currency without exchange-rate conversion. Actual comparison requires complete comparable actual coverage and matching currency sets; empty reports are not reconciled. It is not invoice validation or financial advice.
- Default reports emit aggregate counts only, no source/event/provider/model/workload values or paths. Workload grouping is explicitly allowlisted, remaining events go to a fixed unattributed bucket; caller must confirm approved labels safe.
- JSONL collector uses explicit bounded immutable snapshots and checkpoint hash/index. If content changes, resume fails; start a new snapshot. Hash is a local integrity reference, not an anonymisation guarantee. Read-only retry for an explicitly transient read failure with bounded attempts. CLI limit 10,000 records, library bounded batch handling.
- No live host probing, credential access, billing mutation, automatic spend or routing changes; no dashboard service. JSON reports can be consumed by a dashboard.

- Accounting uses a fixed internal decimal context; conflicting duplicate IDs anywhere in the supplied batch fail even across the report window. Timestamps finer than microseconds are rejected. Price and usage inputs must be regular files, not pipes or symlinks.

### Report on inclusive prompt-token metadata exports

Use the [synthetic inclusive usage example](examples/inclusive-usage.jsonl) as a template for **operator-selected metadata**, not raw trace or spend-log files:

```sh
ai-finops-toolkit report-inclusive --input examples/inclusive-usage.jsonl --prices examples/prices.json
```

This separate version-1 JSONL envelope uses the usual source, event_id, timestamp, provider, model labels, plus prompt_tokens (total including cache reads), completion_tokens and optional cached_prompt_tokens, cache_write_tokens, workload and paired actual_cost/actual_currency. The caller must verify that the upstream counters have precisely these meanings; this is not a direct vendor log format. If cached count is known, uncached input is total minus cached. Missing cache accounting is unknown, not zero; cache creation greater than zero is refused because it needs the disjoint v1 schema. Unknown fields (including messages, raw traces or credentials), impossible subsets and duplicate keys are rejected. The adapter reuses normal deduplication, pricing and aggregate reporting. No server, billing API, filesystem discovery or live collection occurs. Use safe labels and prepare metadata-only exports on an authorised source; do not feed conversation logs into this tool.

## Development and release

Run the standard-library test suite: `PYTHONPATH=src python -m unittest discover -s tests -v` on POSIX shells, or install the package then run `python -m unittest discover -s tests -v`. See [architecture](docs/ARCHITECTURE.md), [threat model](docs/THREAT-MODEL.md), [validation](docs/VALIDATION.md), [roadmap](ROADMAP.md), [security](SECURITY.md), [contributing](CONTRIBUTING.md) and [release checklist](docs/RELEASE-CHECKLIST.md). Stable release, supported environments and publication of package artifacts require final qualification.

## Licence

[MIT](LICENSE), copyright Richard Ham.
