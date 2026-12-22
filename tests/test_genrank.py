import http.client
import json
import unittest

from pipeline import genrank

KEY = "grk_SECRETVALUE123"


def resp(status, body=None, headers=None):
    return status, headers or {}, json.dumps(body or {}).encode()


class Seq:
    def __init__(self, *items):
        self.items, self.n = list(items), 0

    def __call__(self, req, timeout):
        self.n += 1
        it = self.items.pop(0)
        if isinstance(it, Exception):
            raise it
        return it


def live(seq, sleeps):
    return genrank.Live(key=KEY, sleep=sleeps.append, opener=seq)


class Errors(unittest.TestCase):
    def test_rate_limited_waits_then_succeeds(self):
        s, sl = Seq(resp(429, {"code": "RATE_LIMITED"}, {"Retry-After": "7"}), resp(200, {"ok": 1})), []
        self.assertEqual(live(s, sl).get("/runs", language="ko"), {"ok": 1})
        self.assertEqual(sl, [7.0])

    def test_rate_limited_gives_up_after_three(self):
        s, sl = Seq(*[resp(429, {"code": "RATE_LIMITED"}, {"Retry-After": "1"})] * 4), []
        with self.assertRaises(genrank.ApiError):
            live(s, sl).get("/runs", language="ko")
        self.assertEqual(s.n, 4)

    def test_quota_exceeded_stops_at_once(self):
        s, sl = Seq(resp(429, {"code": "QUOTA_EXCEEDED", "error": "done"}, {"Retry-After": "999"})), []
        with self.assertRaises(genrank.QuotaExceeded):
            live(s, sl).get("/runs", language="ko")
        self.assertEqual((s.n, sl), (1, []))

    def test_broken_body_is_retried(self):
        s, sl = Seq((200, {}, b"<html>"), http.client.IncompleteRead(b""), resp(200, {"ok": 1})), []
        self.assertEqual(live(s, sl).get("/runs", language="ko"), {"ok": 1})
        self.assertEqual(sl, [5, 20])

    def test_503_retries_5_20_60(self):
        s, sl = Seq(resp(503), resp(503), resp(503), resp(200, {"ok": 1})), []
        live(s, sl).get("/runs", language="ko")
        self.assertEqual(sl, [5, 20, 60])
        s, sl = Seq(*[resp(503)] * 4), []
        with self.assertRaises(genrank.ApiError):
            live(s, sl).get("/runs", language="ko")

    def test_timeout_retried(self):
        s, sl = Seq(TimeoutError("slow"), resp(200, {"ok": 1})), []
        self.assertEqual(live(s, sl).get("/runs", language="ko"), {"ok": 1})

    def test_fatal_and_week_not_measured(self):
        for st in (401, 403, 410):
            with self.assertRaises(genrank.Fatal):
                live(Seq(resp(st, {"code": "X"})), []).get("/runs", language="ko")
        with self.assertRaises(genrank.WeekNotMeasured):
            live(Seq(resp(404, {"code": "WEEK_NOT_MEASURED"})), []).get("/runs", language="ko")

    def test_key_never_in_error_text(self):
        s = Seq(resp(500, {"code": "INTERNAL_ERROR", "error": f"bad {KEY}"}), *[resp(500, {"error": f"bad {KEY}"})] * 3)
        with self.assertRaises(genrank.ApiError) as c:
            live(s, []).get("/runs", language="ko")
        self.assertNotIn("SECRETVALUE", str(c.exception))
        s = Seq(resp(400, {"code": "VALIDATION_ERROR", "error": f"x {KEY}"}))
        with self.assertRaises(genrank.ApiError) as c:
            live(s, []).get("/runs", language="ko")
        self.assertNotIn("SECRETVALUE", str(c.exception))

    def test_missing_key_exits_without_value(self):
        import os
        old = os.environ.pop(genrank.KEY_ENV, None)
        try:
            with self.assertRaises(SystemExit) as c:
                genrank.Live()
            self.assertIn(genrank.KEY_ENV, str(c.exception))
        finally:
            if old:
                os.environ[genrank.KEY_ENV] = old

    def test_stale_and_quota_headers(self):
        s = Seq(resp(200, {"a": 1}, {"X-GenRank-Stale": "2026-12-27T00:00:00Z", "X-Quota-Remaining": "88",
                             "X-Quota-Month-Remaining": "900"}))
        c = live(s, [])
        c.get("/runs", language="ko")
        self.assertEqual((c.stale_since, c.quota_remaining, c.quota_month_remaining, c.calls),
                         ("2026-12-27T00:00:00Z", 88, 900, 1))

    def test_authorization_header_sent(self):
        seen = []

        def op(req, timeout):
            seen.append(req.get_header("Authorization"))
            return resp(200, {})
        genrank.Live(key=KEY, opener=op).get("/runs", language="ko")
        self.assertEqual(seen, ["Bearer " + KEY])


if __name__ == "__main__":
    unittest.main()
