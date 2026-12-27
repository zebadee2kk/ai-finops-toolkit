import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from unittest.mock import patch

from adapter_fixture import server
from ai_finops_toolkit.litellm_daily import fetch_daily, normalize_daily, main

WINDOW = {"start": "2026-01-01", "end": "2026-01-03", "currency": "GBP"}
ROW = {"date": "2026-01-02", "metrics": {"spend": -0.012345, "prompt_tokens": 10,
       "api_requests": 2}, "breakdown": {"api_keys": {"synthetic-private-identity": {}}}}


class DailyTest(unittest.TestCase):
    def test_http_aggregate_and_allowlist(self):
        with server({"results": [ROW]}) as (url, calls):
            result = fetch_daily(base_url=url, key="synthetic-test-key", **WINDOW)
        self.assertEqual(calls, [("/user/daily/activity/aggregated?start_date=2026-01-01&end_date=2026-01-03",
                                "Bearer synthetic-test-key")])
        self.assertEqual(result["days"][0]["spend"], "-0.012345")
        self.assertIsNone(result["days"][0]["completion_tokens"])
        self.assertEqual(result["missing_days_count"], 2)
        self.assertEqual(result["completeness"], "not_attested")
        self.assertNotIn("synthetic-private-identity", json.dumps(result))

    def test_decimal_precision_and_order(self):
        rows = [{"date": d, "metrics": {"spend": Decimal("0.000000000001")}}
                for d in ("2026-01-03", "2026-01-01")]
        result = normalize_daily({"results": rows}, **WINDOW)
        self.assertEqual([row["date"] for row in result["days"]], ["2026-01-01", "2026-01-03"])
        self.assertEqual(result["days"][0]["spend"], "0.000000000001")

    def test_reject_invalid_payloads(self):
        for bad in [
            {"results": [ROW, ROW]},
            {"results": [{**ROW, "date": "2026-01-04"}]},
            {"results": [ROW], "metadata": {"has_more": True}},
            {"results": [ROW], "metadata": {"total_pages": 2}},
            {"results": [{**ROW, "metrics": {"spend": True}}]},
            {"results": [{**ROW, "metrics": {"spend": Decimal("1e-100")}}]},
            {"results": [{**ROW, "metrics": {"api_requests": -1}}]},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                normalize_daily(bad, **WINDOW)

    def test_reject_bad_windows_and_remote(self):
        for base in ["http://example.invalid", "https://example.invalid", "http://user@example.invalid",
                     "http://127.0.0.1/path", "http://127.0.0.1?"]:
            with self.subTest(base=base), self.assertRaises(ValueError):
                fetch_daily(base_url=base, key="test", **WINDOW)
        with self.assertRaises(ValueError):
            normalize_daily({"results": []}, start="2026-01-01", end="2026-02-01", currency="GBP")

    def test_bad_http_response_is_not_exposed_or_followed(self):
        for payload, status in [(b"synthetic-private-response", 403),
                                (b"synthetic-private-response", 429),
                                (b"synthetic-private-response", 503),
                                (b"synthetic-private-response", 302),
                                (b'{"results":[],"results":[]}', 200),
                                (b'{"results":[],"x":NaN}', 200)]:
            with self.subTest(status=status), server(payload, status) as (url, calls):
                with self.assertRaises(ValueError) as error:
                    fetch_daily(base_url=url, key="synthetic-test-key", **WINDOW)
                self.assertNotIn("synthetic-private-response", str(error.exception))
                self.assertEqual(len(calls), 1)

    def test_wrong_arguments_are_not_repeated(self):
        for arguments in (["--key", "synthetic-secret"], ["synthetic-secret"]):
            out, err = io.StringIO(), io.StringIO()
            with self.subTest(arguments), redirect_stdout(out), redirect_stderr(err):
                with self.assertRaises(SystemExit) as stopped:
                    main(["--base-url", "http://127.0.0.1:1", "--start-date", WINDOW["start"],
                          "--end-date", WINDOW["end"], "--currency", "GBP", *arguments])
            self.assertEqual(stopped.exception.code, 2)
            self.assertEqual(out.getvalue() + err.getvalue(), "Invalid command arguments; use --help.\n")

    def test_cli_fixed_failure_and_missing_key(self):
        with server({"results": []}) as (url, calls), patch.dict(os.environ, {}, clear=True):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                result = main(["--base-url", url, "--start-date", WINDOW["start"],
                               "--end-date", WINDOW["end"], "--currency", "GBP"])
            self.assertEqual(result, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("failed", err.getvalue())
            self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
