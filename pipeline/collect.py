"""Fetch the newest completed week and write data/weeks/<week>.json: names, and whether an answer had one of the
words. The answer text is counted and dropped; it is never stored.

usage: python3 -m pipeline.collect              needs GENRANK_API_KEY
       python3 -m pipeline.collect --backfill   once, after the first run: the weeks from first_week on
"""
import argparse
import datetime
import json
import os
import re
import sys

from pipeline import genrank, join

ROOT = join.ROOT
WORDS = re.compile(r"턱|계단|경사로|휠체어|엘리베이터|장애인\s*화장실")  # 문턱 is inside 턱


def read_json(path):
    with open(path, encoding="utf8") as f:
        return json.load(f)


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(path + ".tmp", path)


def now():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec="seconds")


def has_word(text, ignore=()):
    """ignore: uses a person read and found to be about something else (config "word_ignore")."""
    text = text or ""
    for phrase in ignore:
        text = text.replace(phrase, "")
    return bool(WORDS.search(text))


def slugs_of(cfg):
    return [q["slug"] for q in cfg["questions"]]


def check_config(cfg):
    """Stops before any API call."""
    slugs = slugs_of(cfg)
    if not slugs or any(s.startswith("<") for s in slugs):
        raise SystemExit("config.json: questions[].slug를 채워야 합니다")
    if len(slugs) > min(cfg["max_questions"], 40):
        raise SystemExit(f"config.json: 질문 {len(slugs)}개, 상한 {min(cfg['max_questions'], 40)}개")


def newest_results(client, slugs, week):
    """One request for all (at most 40 of the 50 it takes)."""
    got = client.get("/questions/results", slugs=",".join(slugs), language="ko")["results"]
    if got and all(r["week_start"] != week for r in got):
        raise genrank.ApiError(0, "OLD_RESULTS", f"no result for {week} yet")
    return [r for r in got if r["week_start"] == week]


def past_results(client, slugs, week):
    """The bulk route has no week, so a past week is one call per question."""
    out = []
    for slug in slugs:
        try:
            r = client.get(f"/questions/{slug}/results", language="ko", week=week)
        except genrank.ApiError as e:
            if e.status != 404:
                raise
        else:
            if r["week_start"] == week:
                out.append(r)
    return out


def build_week(client, cfg, week, fetch=newest_results, records=None):
    results = fetch(client, slugs_of(cfg), week)
    if not results:  # keep the last week rather than publish an empty one
        raise genrank.ApiError(0, "NO_RESULTS", "no question returned")
    records = records or join.Records.load()
    ok = with_word = 0
    questions, unsorted = {}, set()
    for r in results:
        ids = {e["slug"]: e["id"] for e in r.get("entities") or []}
        places = {}
        for x in r.get("responses") or []:
            if x.get("status") != "ok":
                continue
            ok += 1
            with_word += has_word(x.get("response_text"), cfg.get("word_ignore", ()))
            for e in x.get("entities") or []:
                key = e.get("id") or ids.get(e.get("slug")) or e["name"]
                p = places.setdefault(key, {"entity_id": key, "slug": e.get("slug") or e["name"], "name": e["name"],
                                            "named_by": []})
                if x["model_id"] not in p["named_by"]:
                    p["named_by"].append(x["model_id"])
        for p in places.values():
            if p["entity_id"] not in unsorted and join.judge(records, p["entity_id"], p["name"]) is None:
                unsorted.add(p["entity_id"])
                print(f"unsorted: {p['name']} ({p['entity_id']}) candidates={records.similar(p['name'])}")
        questions[r["question"]["slug"]] = {"text": r["question"]["text"],
                                            "places": sorted(places.values(), key=lambda p: p["name"])}
    return {"week_start": week, "methodology_version": results[0].get("methodology_version", ""),
            "source": client.source, "collected_at": now(), "stale_since": client.stale_since,
            "answers": {"ok": ok, "with_word": with_word}, "questions": questions, "unsorted": len(unsorted)}


def store(data, week_file, newest=True):
    path = os.path.join(data, "index.json")
    idx = read_json(path) if os.path.exists(path) else {"latest": None, "weeks": [], "last_run": None}
    w = week_file["week_start"]
    write_json(os.path.join(data, "weeks", w + ".json"), week_file)
    idx["weeks"] = sorted(set(idx["weeks"]) | {w})
    idx["latest"] = idx["weeks"][-1]
    if newest:
        idx["last_run"] = {"at": now(), "result": "ok", "week": w}
    write_json(path, idx)


def backfill(client, cfg, data, records=None):
    """Weeks not stored yet, latest first. A week is written only when complete, so the same command goes on later."""
    check_config(cfg)
    idx = read_json(os.path.join(data, "index.json"))
    if not idx["latest"]:
        raise SystemExit("최신 주가 아직 없습니다. 먼저 python3 -m pipeline.collect")
    day = datetime.date.fromisoformat(idx["latest"])
    done = []
    while (day := day - datetime.timedelta(days=7)).isoformat() >= cfg["first_week"]:
        week = day.isoformat()
        if week not in idx["weeks"]:
            store(data, build_week(client, cfg, week, past_results, records), newest=False)
            done.append(week)
            print(f"stored {week}")
    return done


def run(client, cfg, data, records=None):
    """-> result string. The week file is written only when every request succeeded."""
    check_config(cfg)
    path = os.path.join(data, "index.json")
    idx = read_json(path)
    result, week = "ok", idx["latest"]
    try:
        runs = [r for r in client.get("/runs", language="ko", scope="national")["runs"]
                if r.get("scope", "national") == "national"]
        done = max((r["week_start"] for r in runs if r["status"] == "completed"), default=None)
        newest = max((r["week_start"] for r in runs), default=None)
        if done and done >= cfg["first_week"] and done > (idx["latest"] or ""):
            store(data, build_week(client, cfg, done, records=records))
            return "ok"
        if newest and newest > (idx["latest"] or ""):
            result, week = "waiting", newest
    except genrank.QuotaExceeded as e:
        result = "quota"
        print(f"::warning::{e}")
    except genrank.Fatal as e:
        result = "fatal"
        print(f"::error::{e}")
    except genrank.ApiError as e:
        result = "error"
        print(f"::warning::{e}")
    idx["last_run"] = {"at": now(), "result": result, "week": week}
    write_json(path, idx)
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--backfill", action="store_true", help="past weeks, one call per question and week")
    a = p.parse_args(argv)
    cfg = read_json(os.path.join(ROOT, "config.json"))
    check_config(cfg)
    data = os.path.join(ROOT, "data")
    if a.backfill:  # past answers do not change, so raw/ (not committed) saves a second call for the same one
        client = genrank.Live(raw_dir=os.path.join(ROOT, "raw"))
        try:
            backfill(client, cfg, data)
            result = "ok"
        except genrank.ApiError as err:
            print(err)
            result = "stopped"
    else:
        client = genrank.Live()
        result = run(client, cfg, data)
    print(f"result={result} calls={client.calls} quota_left={client.quota_remaining} month_left={client.quota_month_remaining}")
    return 1 if result in ("fatal", "stopped") else 0


if __name__ == "__main__":
    sys.exit(main())
