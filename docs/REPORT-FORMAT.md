# Report format

`report`, `report-inclusive` and `demo` print one JSON object, or plain text with `--format text`. Both hold the same figures. Programs should read the JSON; the text layout may change.

## JSON, schema version 1

| Field | Meaning |
| --- | --- |
| `schema_version` | `1` |
| `records` | Records counted, after duplicates are left out |
| `duplicate_records_skipped` | Exact duplicates left out |
| `usage.<unit>.sum` | Total of the known counts |
| `usage.<unit>.records_known`, `records_unknown` | How many records gave a count for this unit, and how many did not |
| `cost_by_currency.<code>.actual_total`, `actual_records` | Cost stated in the input |
| `cost_by_currency.<code>.estimated_total`, `estimated_records` | Cost worked out from the price list, only for records with no stated cost |
| `unknown_cost_records` | Records with neither a stated cost nor enough data for an estimate |
| `by_workload.<label>` | Only with `--workload`: the same fields for each approved label, plus `unattributed` |
| `explicit_window` | Only when the library is given a period: `start_inclusive`, `end_exclusive` |

The units are `input_tokens` (uncached), `output_tokens`, `cache_read_tokens` and `cache_write_tokens`. They do not overlap. Money is a decimal string, and currencies are never converted or added together.

## Reading the figures

- If `records_unknown` is above zero, `sum` is a minimum. The text report says "at least".
- `actual_total` and `estimated_total` cover different records. An estimate is not an invoice.
- With `--workload`, the groups add up to the totals. A record with no workload, or one you did not approve, counts as `unattributed`.

## What the report leaves out

Neither format shows a source, event, provider, model or file name. A workload name appears only if you approve it with `--workload`, so approve only names that are safe to share.
