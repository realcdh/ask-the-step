"""Tell search engines that the pages changed (IndexNow, https://www.indexnow.org/documentation).

usage: python3 -m pipeline.notify             after a deploy that carried a new week; sends nothing before one
       python3 -m pipeline.notify --dry-run   print what would be sent

config.json "indexnow_key" is public by design: pipeline.site serves it as <key>.txt next to the pages, which is what
proves that the sender owns them. An empty key turns this off.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

from pipeline import collect

ENDPOINT = "https://api.indexnow.org/indexnow"


def body(cfg, sitemap):
    site = cfg["site_url"].rstrip("/") + "/"
    key = cfg["indexnow_key"]
    if not re.fullmatch(r"[A-Za-z0-9-]{8,128}", key):
        raise SystemExit("config.json: indexnow_key는 영문·숫자·- 8~128자")
    return {"host": urllib.parse.urlsplit(site).netloc, "key": key, "keyLocation": f"{site}{key}.txt",
            "urlList": re.findall(r"<loc>(.*?)</loc>", sitemap)}


def deployed(payload, opener=urllib.request.urlopen):
    """The key file answers on the live site, so these addresses exist and are ours."""
    try:
        with opener(payload["keyLocation"], timeout=30) as r:
            return r.read(200).decode("utf8", "replace").strip() == payload["key"]
    except OSError:
        return False


def send(payload, opener=urllib.request.urlopen):
    req = urllib.request.Request(ENDPOINT, json.dumps(payload).encode(),
                                 {"Content-Type": "application/json; charset=utf-8"}, method="POST")
    try:
        with opener(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as err:
        return err.code
    except OSError:
        return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv not in ([], ["--dry-run"]):
        raise SystemExit(__doc__)
    cfg = collect.read_json(os.path.join(collect.ROOT, "config.json"))
    path = os.path.join(collect.ROOT, "public", "sitemap.xml")
    if not cfg.get("indexnow_key") or cfg["site_url"].startswith("<") or not os.path.exists(path):
        print("nothing to send")
        return 0
    with open(path, encoding="utf8") as f:
        payload = body(cfg, f.read())
    if argv:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
        return 0
    if not deployed(payload):
        print("key file is not on the live site yet, nothing sent")
        return 0
    status = send(payload)
    print(f"{len(payload['urlList'])} addresses, HTTP {status}")
    if status not in (200, 202):
        print("::warning::IndexNow did not take the list; the pages themselves are not affected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
