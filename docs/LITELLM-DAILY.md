# Optional LiteLLM daily aggregate adapter

Use this when your own LiteLLM deployment exposes the documented
[spend-tracking daily aggregate endpoint](https://docs.litellm.ai/docs/proxy/cost_tracking).
No LiteLLM dependency, daemon, or provider subscription is installed by this package.
This is an independent read-only integration, not a raw-event collector or a billing
reconciliation guarantee.

## Run

In a trusted shell, inject a dedicated, service-authorized read credential into
`AI_FINOPS_LITELLM_KEY` using your secret manager. Do not paste a real key into
the command line, repository, screenshots or CI logs. Grant only the daily-report
access required by your deployment; if such authorization is unavailable, do not
use a broad administrative key merely to make the example work.

```sh
python -m ai_finops_toolkit.litellm_daily \
  --base-url http://127.0.0.1:4000 \
  --start-date 2026-01-01 --end-date 2026-01-07 --currency USD
```

Use the currency documented/configured by your gateway; this option does not
convert or independently verify monetary units. The adapter sends an explicit GET
to `/user/daily/activity/aggregated` with the requested start and end dates.
Remote HTTPS origins require `--allow-remote` and normal TLS verification; HTTP
is permitted only on a numeric loopback address. No proxy discovery or redirects.
Choose only a trusted endpoint: this is an operator-facing client, not a general
SSRF firewall or permission broker.

## Output and limitations

One versioned JSON report on stdout, with only date, signed exact-decimal spend
(as strings), prompt/completion/total token counters, and logged request counts
per returned day. Unknown metrics are null. Missing dates are counted, not treated
as zero. The report does not attest completeness, coverage, privileges, currency,
time zone, or invoice totals. Logged upstream attempts are not equivalent to
all client requests. The gateway supplies dates and measurements; no breakdowns
are summed or reconciled, no extra guardrail costs are added, and known pagination
is rejected. No raw individual logs are requested. The aggregate response may
contain identifiers in breakdowns; they are received in process memory but not
included in reporting output or written to disk by the adapter. Treat even
aggregate totals as sensitive operational data.

Requests are limited to 1–31 calendar days, at most 2 MiB of response body,
a 10-second socket timeout (not a total wall-clock deadline), and no retries.
Duplicate JSON members, malformed values, negative counters, duplicate/out-of-
window dates, and unexpected response formats fail closed. Run under external
resource/time limits if the server cannot be trusted. This output is an aggregate
contract, **not** the toolkit's per-event input schema.

## Evidence and status

New portable implementation written against the linked API documentation; no
private source, configuration or data imported. The synthetic local HTTP fixture
tests request shape, decimal conversion, unknown values, output allowlisting,
malformed data, redirects, failure-output redaction and absent credentials.
Run `python -m unittest discover -s tests -v` after installing the package.
No actual gateway, deployed version, authorization profile or invoice has been
verified. Independent review and live, permission-scoped compatibility testing
remain release prerequisites.
