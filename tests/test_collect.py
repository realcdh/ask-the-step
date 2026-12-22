import json
import os
import tempfile
import unittest

from pipeline import collect, genrank
from tests import helpers as h


class Collect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = h.empty_data(self.tmp.name)

    def run_(self, client, cfg=None):
        return collect.run(client, cfg or h.config(), self.data, h.records())

    def index(self):
        return collect.read_json(os.path.join(self.data, "index.json"))

    def week(self, w=h.WEEK):
        with open(os.path.join(self.data, "weeks", w + ".json"), encoding="utf8") as f:
            return f.read()

    def test_over_40_or_placeholder_calls_nothing(self):
        for qs in ([{"slug": f"q{i}"} for i in range(41)], [{"slug": "<slug>"}], []):
            client = h.Fake()
            with self.assertRaises(SystemExit):
                self.run_(client, h.config(questions=qs))
            self.assertEqual(client.calls, 0)

    def test_failures_write_no_week_and_keep_the_last(self):
        self.assertEqual(self.run_(h.Fake()), "ok")
        for err, result in ((genrank.QuotaExceeded(429, "QUOTA_EXCEEDED"), "quota"),
                            (genrank.ApiError(429, "RATE_LIMITED"), "error"),
                            (genrank.ApiError(503, "UNAVAILABLE"), "error")):
            self.assertEqual(self.run_(h.Fake("2027-01-03", fail=err)), result)
            idx = self.index()
            self.assertEqual((idx["latest"], idx["weeks"], idx["last_run"]["result"]), (h.WEEK, [h.WEEK], result))
            self.assertFalse(os.path.exists(os.path.join(self.data, "weeks", "2027-01-03.json")))

    def test_no_new_week_is_one_call(self):
        self.run_(h.Fake())
        client = h.Fake()
        self.assertEqual(self.run_(client), "ok")
        self.assertEqual(client.calls, 1)

    def test_a_week_is_two_calls(self):
        client = h.Fake()
        self.run_(client)
        self.assertEqual(client.calls, 2)

    def test_week_file_holds_no_answer_text_and_counts_ok_only(self):
        self.run_(h.Fake())
        text = self.week()
        for secret in ("비밀 답", "계단식", "response_text", "rank"):
            self.assertNotIn(secret, text)
        week = json.loads(text)
        self.assertEqual(week["answers"], {"ok": 4, "with_word": 2})  # failed and empty are not counted
        self.assertEqual(week["unsorted"], 1)

    def test_words(self):
        for t in ("문턱", "턱이", "계단", "경사로", "휠체어", "엘리베이터", "장애인화장실", "장애인 화장실"):
            self.assertTrue(collect.has_word(t), t)
        self.assertFalse(collect.has_word("화장실"))
        self.assertFalse(collect.has_word("천국의 계단", ["천국의 계단"]))

    def test_backfill_stops_at_first_week(self):
        self.run_(h.Fake())
        done = collect.backfill(h.Fake(), h.config(), self.data, h.records())
        self.assertEqual(done, ["2026-12-20", "2026-12-13", "2026-12-06"])
        self.assertEqual(self.index()["latest"], h.WEEK)


if __name__ == "__main__":
    unittest.main()
