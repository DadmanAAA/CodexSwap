import json
import unittest
from unittest.mock import patch

import quota
from tests.test_swap import auth
from codex_swap import Switcher


def report(short=20, week=30):
    return {"rate_limit": {
        "primary_window": {"used_percent": short, "limit_window_seconds": 18000},
        "secondary_window": {"used_percent": week, "limit_window_seconds": 604800},
    }}


class QuotaTests(unittest.TestCase):
    def test_scopes_and_reset(self):
        raw = report(0, 100)
        raw["rate_limit"]["primary_window"]["reset_after_seconds"] = 7200
        raw["rate_limit_reset_credits"] = {"available_count": 2}
        raw["additional_rate_limits"] = [None, {"limit_name": "Model", **report()}]
        with patch("quota.time.time", return_value=1000):
            r = quota.parse(raw)
        self.assertEqual(r["resets"], 2)
        self.assertEqual([w["remaining"] for w in r["windows"]], [100, 0, 80, 70])
        self.assertEqual(r["windows"][2]["scope"], "Model")
        self.assertIn(quota.tr("{}h {}min").format(2, 0), quota.reset_text(r["windows"][0]["reset"], 1000))
        self.assertEqual(quota.period(604800), quota.tr("Week"))

    def test_choose_by_bottleneck(self):
        records = {"A": quota.parse(report(0, 96)), "B": quota.parse(report(50, 50)),
                   "C": {"error": "offline"}, "D": quota.parse(report(None, 0))}
        self.assertEqual(quota.best(records), "B")
        records["B"]["blocked"] = True
        self.assertEqual(quota.best(records), "A")
        records["A"]["windows"][0]["reset"] = 1
        self.assertIsNone(quota.best(records))

    def test_current_credentials(self):
        state = Switcher.__new__(Switcher)
        state.active = "A"
        state.profiles = {"A": auth("A"), "B": auth("B")}
        state.current = auth("A")
        state.current["tokens"]["access_token"] = "new"
        self.assertIs(state.credentials()["A"], state.current)
        self.assertIs(state.credentials()["B"], state.profiles["B"])

    @patch("quota.http.client.HTTPSConnection")
    def test_fixed_origin_and_errors(self, connection):
        client = connection.return_value
        response = client.getresponse.return_value
        response.status = 302
        self.assertIn("error", quota.fetch(auth("A")))
        client.request.assert_called_once()
        connection.assert_called_once_with("chatgpt.com", timeout=8)
        self.assertNotIn("dummy-refresh", str(client.request.call_args))
        response.status = 200
        response.read.return_value = json.dumps(dict(report(), account_id="other"))
        self.assertIn("error", quota.fetch(auth("A")))
        response.read.return_value = json.dumps(report())
        self.assertEqual(quota.fetch(auth("A"))["windows"][0]["remaining"], 80)
        client.request.side_effect = TimeoutError("dummy-private")
        self.assertNotIn("dummy-private", str(quota.fetch(auth("B"))))

    @patch("quota.fetch")
    def test_independent_results(self, fetch):
        fetch.side_effect = lambda v: {"error": "offline"} if v == 1 else quota.parse(report())
        reports = quota.snapshots({"slow": 1, "other": 2})
        self.assertEqual(quota.best(reports), "other")
        self.assertIn("80%", next(quota.lines(reports["other"])))
