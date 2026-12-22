"""GenRank.com API v2 reader. The key is read from the environment only."""
import hashlib
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://www.genrank.com/api/v2"
KEY_ENV = "GENRANK_API_KEY"
USER_AGENT = "ask-the-step/0.1"


class ApiError(Exception):
    def __init__(self, status, code, message=""):
        super().__init__(f"{status} {code} {message}".strip())
        self.status, self.code = status, code


class QuotaExceeded(ApiError):
    pass


class WeekNotMeasured(ApiError):
    pass


class Fatal(ApiError):
    pass


def _redact(text, key):
    text = str(text)
    if key:
        text = text.replace(key, "<key>")
    return re.sub(r"grk_[A-Za-z0-9_-]+", "<key>", text)


class Live:
    source = "live"
    RETRY_5XX = (5, 20, 60)

    def __init__(self, key=None, raw_dir=None, sleep=time.sleep, opener=None, timeout=30):
        key = key if key is not None else os.environ.get(KEY_ENV)
        if not key:
            raise SystemExit(f"{KEY_ENV} is not set (name only; no value is read or printed)")
        self._key = key
        self.raw_dir, self.sleep, self.timeout = raw_dir, sleep, timeout
        self._open = opener or self._default_open
        self.calls = 0
        self.quota_remaining = None
        self.quota_month_remaining = None
        self.stale_since = None

    def _default_open(self, req, timeout):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def _cache_path(self, url):
        if not self.raw_dir:
            return None
        os.makedirs(self.raw_dir, exist_ok=True)
        return os.path.join(self.raw_dir, hashlib.sha256(url.encode()).hexdigest() + ".json")

    def get(self, path, **params):
        params = {k: v for k, v in params.items() if v is not None}
        url = BASE + path + ("?" + urllib.parse.urlencode(params, safe=",") if params else "")
        cp = self._cache_path(url)
        if cp and os.path.exists(cp):
            with open(cp, encoding="utf8") as f:
                return json.load(f)
        data = self._request(url)
        if cp:
            with open(cp, "w", encoding="utf8") as f:
                json.dump(data, f, ensure_ascii=False)
        return data

    def _request(self, url):
        rate_tries = 0
        fail_tries = 0
        while True:
            req = urllib.request.Request(url, headers={
                "Authorization": "Bearer " + self._key, "Accept": "application/json", "User-Agent": USER_AGENT})
            try:
                status, headers, body = self._open(req, self.timeout)
            except (OSError, http.client.HTTPException) as e:
                status, headers, body = 0, {}, b""
                err = _redact(e, self._key)
            else:
                err = ""
            if status:
                self.calls += 1
            h = {k.lower(): v for k, v in headers.items()}
            if "x-quota-remaining" in h:
                try:
                    self.quota_remaining = int(h["x-quota-remaining"])
                except ValueError:
                    pass
            if "x-quota-month-remaining" in h:
                try:
                    self.quota_month_remaining = int(h["x-quota-month-remaining"])
                except ValueError:
                    pass
            if status == 200:
                if h.get("x-genrank-stale"):
                    self.stale_since = h["x-genrank-stale"]
                try:
                    return json.loads(body.decode("utf8"))
                except ValueError:
                    status, err = 0, "200 without JSON"  # retried like a server error
            try:
                payload = json.loads(body.decode("utf8")) if body else {}
            except ValueError:
                payload = {}
            code = payload.get("code", "") if isinstance(payload, dict) else ""
            msg = _redact(payload.get("error", "") if isinstance(payload, dict) else "", self._key)
            if status == 429 and code == "QUOTA_EXCEEDED":
                raise QuotaExceeded(status, code, msg)
            if status == 429:
                if rate_tries >= 3:
                    raise ApiError(status, code or "RATE_LIMITED", msg)
                rate_tries += 1
                wait = h.get("retry-after") or payload.get("retry_after_seconds") or 60
                self.sleep(min(float(wait), 120))
                continue
            if status in (0, 500, 503):
                if fail_tries >= len(self.RETRY_5XX):
                    raise ApiError(status, code or "UNAVAILABLE", msg or err)
                self.sleep(self.RETRY_5XX[fail_tries])
                fail_tries += 1
                continue
            if status == 404 and code == "WEEK_NOT_MEASURED":
                raise WeekNotMeasured(status, code, msg)
            if status in (401, 403, 410):
                raise Fatal(status, code, msg)
            raise ApiError(status, code, msg)
