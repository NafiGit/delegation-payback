import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path

import payback

HERE = Path(__file__).resolve().parent


def runs(strategy, time, cost, success=(1, 1, 1), task="t"):
    return [{"task": task, "strategy": strategy, "success": s,
             "time_seconds": time, "cost_usd": cost} for s in success]


def one(data, threshold=0.5):
    return payback.analyze(data, threshold)["t"]


def flagged(data, threshold=0.5):
    return [f["strategy"] for f in one(data, threshold)["flags"]]


class MissedSavingTests(unittest.TestCase):
    def test_flags_time_saving(self):
        data = runs("free-choice", 100, 1.0) + runs("parallel", 40, 1.0)
        self.assertEqual(flagged(data), ["parallel"])

    def test_flags_cost_saving(self):
        data = runs("free-choice", 100, 1.0) + runs("solo", 100, 0.4)
        self.assertEqual(flagged(data), ["solo"])

    def test_no_flag_when_other_metric_increases(self):
        self.assertEqual(flagged(runs("free-choice", 100, 1.0) + runs("parallel", 30, 1.01)), [])
        self.assertEqual(flagged(runs("free-choice", 100, 1.0) + runs("solo", 101, 0.2)), [])

    def test_no_flag_when_alternative_fails_a_run(self):
        data = runs("free-choice", 100, 1.0) + runs("solo", 10, 0.1, success=(1, 1, 0))
        self.assertEqual(flagged(data), [])

    def test_threshold(self):
        data = runs("free-choice", 100, 1.0) + runs("solo", 60, 1.0)
        self.assertEqual(flagged(data, 0.5), [])
        self.assertEqual(flagged(data, 0.4), ["solo"])  # exactly at the threshold
        self.assertEqual(flagged(data, 0.41), [])

    def test_baseline_without_free_choice_is_most_expensive_successful(self):
        data = (runs("solo", 100, 0.2) + runs("parallel", 100, 1.0))
        self.assertEqual(one(data)["baseline"], "parallel")
        self.assertEqual(flagged(data), ["solo"])
        data = runs("solo", 100, 0.2) + runs("parallel", 100, 1.0, success=(0, 0, 0))
        self.assertEqual(one(data)["baseline"], "solo")

    def test_float_noise_does_not_break_cost_ties(self):
        # Both costs average 0.4; the tie must fall through to the slower strategy.
        data = runs("solo", 10, 1.0, (1,)) + runs("solo", 10, 0.1, (1, 1)) + runs("parallel", 90, 0.4)
        self.assertEqual(one(data)["baseline"], "parallel")

    def test_no_successful_runs(self):
        result = one(runs("solo", 1, 1, success=(0,)) + runs("parallel", 2, 2, success=(0,)))
        self.assertIsNone(result["baseline"])
        self.assertIn("No strategy succeeded", result["advice"])


class InputTests(unittest.TestCase):
    HEADER = "task,strategy,success,time_seconds,cost_usd\n"

    def test_malformed_rows_raise_with_line_number(self):
        for row in ("t,solo,1,5", "t,team,1,5,1", "t,solo,yes,5,1", "t,solo,1,-5,1",
                    "t,solo,1,nan,1", "t,solo,1,5,", ",solo,1,5,1", 't,"solo,1,5,1'):
            with self.subTest(row=row):
                with self.assertRaisesRegex(payback.DataError, "line 2"):
                    payback.parse(io.StringIO(self.HEADER + row + "\n"))

    def test_bad_header_and_empty_input(self):
        for text in ("", self.HEADER, "a,b\n1,2\n"):
            with self.subTest(text=text), self.assertRaises(payback.DataError):
                payback.parse(io.StringIO(text))

    def test_cli_reports_errors_without_traceback(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "bad.csv"
            bad.write_text(self.HEADER + "t,solo,1,abc,1\n")
            for path in (bad, Path(folder) / "missing.csv"):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(payback.main([str(path)]), 2)
                self.assertTrue(err.getvalue().startswith("error:"))


class DemoTests(unittest.TestCase):
    def test_demo_shows_each_case(self):
        with open(HERE / "demo.csv", newline="") as handle:
            results = payback.analyze(payback.parse(handle))
        flags = {task: [f["strategy"] for f in r["flags"]] for task, r in results.items()}
        self.assertEqual(flags, {"audit-12-modules": ["parallel"], "rename-config-key": [],
                                 "fix-flaky-test": ["solo"], "migrate-schema": []})
        self.assertIn("lost on both", " ".join(results["rename-config-key"]["notes"]))

    def test_web_demo_matches_demo_csv(self):
        html = (HERE / "index.html").read_text()
        embedded = re.search(r'<script id="demo-data" type="text/csv">\n(.*?)</script>', html, re.S)
        self.assertEqual(embedded.group(1), (HERE / "demo.csv").read_text())


if __name__ == "__main__":
    unittest.main()
