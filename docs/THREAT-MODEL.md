# Candidate threat model

## Trust boundary
This standalone library/CLI trusts its local operator and explicitly supplied configuration. Input contents and external outputs are untrusted data. No credentials, private infrastructure or account data are included.

## Threats
Content or identifiers leaking through dimension values/paths; duplicate or conflicting events; unknown usage treated as zero; mixed currency or unsupported units; changed snapshots; excessive input; account mutation.

## Implemented controls
Strict allowlisted schema, bounded collector and snapshot binding; no raw record echo; default reports aggregate without untrusted labels, explicit grouping opt-in; exact conflict handling and distinct known/unknown totals, actual vs estimate and currency buckets; conservative estimates; read-only collector retries only explicit transient failures.

## Residual limitations
Operator-provided labels and price/usage semantics need independent reconciliation; opt-in approved groups must be safe to disclose. Checkpoint digest is local integrity metadata, not anonymisation. No live collection, invoice guarantee, authentication or financial transaction.

Prior to stable release, review controls against the exact candidate, dependency provenance, operating environment and remaining findings. No security certification is claimed.

## Portable integration refinement

Explicit inclusive-prompt JSONL adapter with strict metadata contract; cache subset normalization and unknown accounting, read-only bounded snapshot aggregate. No raw provider export certification, actual provider polling or filesystem scan. Only explicit operator-controlled inputs are accepted; fixtures are synthetic. This change does not expand the trust boundary or qualify a live deployment.
