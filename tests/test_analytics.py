import json
import unittest

import pandas as pd

from analytics_tools import compare, summarize


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.spend = pd.DataFrame({
            "date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-02-01", "2024-02-01", "2024-02-29"]),
            "group": ["餐饮", "房租", "餐饮", "交通", "餐饮"],
            "amount": [100, 400, 0.1, 20, 0.2],
        })

    def test_calendar_and_category_changes(self):
        before = summarize(self.spend, "amount", "2024-01", [], [])
        current = summarize(self.spend, "amount", "2024-02", [], [])
        self.assertEqual(current["total"], 20.3)
        self.assertEqual(current["count"], 3)
        self.assertEqual(current["groups"][0], {"name": "交通", "value": 20, "count": 1})
        self.assertEqual(len(current["daily"]), 29)
        self.assertEqual(current["daily"][0]["value"], 20.1)
        self.assertIsNone(current["daily"][1]["value"])
        self.assertEqual(current["daily"][-1], {"date": "2024-02-29", "value": 0.2})
        diff = compare(current, before)
        self.assertEqual(diff["delta"], -479.7)
        self.assertEqual(diff["pct"], -95.94)
        self.assertEqual(diff["changes"], [
            {"name": "房租", "delta": -400},
            {"name": "餐饮", "delta": -99.7},
            {"name": "交通", "delta": 20},
        ])
        json.dumps([current, diff], allow_nan=False)

    def test_include_exclude_and_no_records(self):
        filtered = summarize(self.spend, "count", "2024-02", ["餐饮", "交通"], ["交通"])
        self.assertEqual(filtered["total"], 2)
        self.assertEqual(filtered["groups"], [{"name": "餐饮", "value": 2, "count": 2}])
        missing = summarize(self.spend, "count", "2025-02", [], [])
        self.assertIsNone(missing["total"])
        self.assertEqual(missing["count"], 0)
        self.assertEqual(missing["groups"], [])
        self.assertEqual(missing["daily"], [])
        self.assertEqual(compare(filtered, missing), {"delta": None, "pct": None, "changes": []})

    def test_pace_is_weighted_by_distance(self):
        runs = pd.DataFrame({
            "date": pd.to_datetime(["2026-05-03", "2026-06-01", "2026-06-01", "2026-06-03"]),
            "group": ["慢跑", "慢跑", "慢跑", "间歇跑"],
            "minutes": [12, 5, 24, 8],
            "distance": [2, 1, 4, 2],
        })
        current = summarize(runs, "pace", "2026-06", [], [])
        previous = summarize(runs, "pace", "2026-05", [], [])
        self.assertEqual(current["total"], 5.2857)
        self.assertEqual(current["daily"][0]["value"], 5.8)
        self.assertEqual(current["groups"][0]["name"], "间歇跑")
        self.assertEqual(compare(current, previous)["changes"], [{"name": "慢跑", "delta": -0.2}])

    def test_zero_baseline_and_tokens(self):
        usage = pd.DataFrame({
            "date": pd.to_datetime(["2026-04-01", "2026-05-01"]),
            "group": ["GPT", "GPT"], "cost": [0, 28.57], "tokens": [300, 400],
        })
        zero = summarize(usage, "cost", "2026-04", [], [])
        current = summarize(usage, "cost", "2026-05", [], [])
        self.assertEqual(zero["daily"][0]["value"], 0)
        self.assertIsNone(compare(current, zero)["pct"])
        tokens = summarize(usage, "tokens", "2026-05", [], [])
        self.assertEqual(tokens["total"], 400)
        json.dumps(tokens, allow_nan=False)
        with self.assertRaises(ValueError):
            compare(current, tokens)
        with self.assertRaises(ValueError):
            summarize(usage, "pace", "2026-05", [], [])
