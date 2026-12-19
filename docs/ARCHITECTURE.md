# Architecture

Explicit immutable JSONL snapshot → strict versioned Usage records → stable exact dedup → effective-date PriceCatalogue lookup → separate actual/estimated currency totals and coverage → aggregate-only report. Optional caller-approved workload grouping. No provider account interaction.

## Boundaries

- Python standard-library runtime with explicit inputs and interfaces; no operation against private systems.
- Synthetic examples and tests; no automatic integration discovery.
- Prefer explicit safe defaults, bounded resource use, deterministic behavior, and boring JSON/Python interfaces.
- Supported public capabilities and limits are defined in README; future work requires a separate reviewed change.
