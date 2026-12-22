"""Invented places and answers. Nothing here was measured; screens built from it carry the band."""
import json
import os

from pipeline import collect, genrank, join

WEEK = "2026-12-27"


def row(i, name, door="N", toilet="N", parking="N", sido="부산광역시", gu="가짜구", lat=35.1, lon=129.0, cat="박물관",
        branch="", phone="051-000-0000"):
    return {"id": str(i), "name": name, "branch": branch, "cat2": cat, "cat3": cat, "sido": sido, "sigungu": gu,
            "lat": str(lat), "lon": str(lon), "address": f"{sido} {gu} 가짜길 {i}", "phone": phone, "door": door,
            "toilet": toilet, "parking": parking, "rental": "N", "date": "2022-11-25"}


ROWS = [
    row(1, "가짜전시관", "Y", "Y", "Y"),
    row(2, "가짜수목원", "N", "Y", "N", lat=35.11),
    row(3, "가짜전망대"),
    row(4, "가짜공원", "Y"), row(5, "가짜공원", "N"),
    row(6, "가짜해수욕장", "Y"), row(7, "가짜해수욕장", "Y", sido="강원도", gu="다른시", lat=37.7, lon=128.9),
    row(8, "대신갈박물관", "Y", "Y", "Y", lat=35.12),
    row(9, "대신갈미술관", "Y", "Y", "Y", lat=35.101, cat="미술관"),
    row(10, "먼박물관", "Y", "Y", "Y", lat=35.2),
    row(11, "가짜식물원", "Y", sido="제주특별자치도", gu="가짜시", lat=33.4, lon=126.5),
    row(12, "홀로해수욕장", "Y", lat=35.3),
    dict(row("o1", "부산 가짜숲길"), date="", lat="", lon="", door="", toilet="", parking="", rental=""),
]
HAND = [{"entity_id": "e-area", "name": "가짜지역", "kind": "area"},
        {"entity_id": "e-app", "name": "가짜예약앱", "kind": "other"},
        {"entity_id": "e-none", "name": "가짜동굴", "kind": "place", "sido": "부산광역시"}]
NAMES = ["가짜전시관", "가짜수목원", "가짜전망대", "가짜공원", "가짜해수욕장", "가짜식물원", "가짜숲길", "가짜동굴",
         "가짜지역", "가짜예약앱", "<script>alert(1)</script>", "처음 보는 가짜"]
IDS = {"가짜지역": "e-area", "가짜예약앱": "e-app", "가짜동굴": "e-none"}


def records():
    hand = HAND + [{"entity_id": "e-10", "name": "<script>alert(1)</script>", "kind": "place"}]
    return join.Records(ROWS, hand)


def entity(name, n):
    return {"id": IDS.get(name, f"e-{n}"), "slug": name.replace(" ", "-").replace("/", ""), "name": name, "rank": 1}


def results(week=WEEK, names=NAMES):
    ents = [entity(n, i) for i, n in enumerate(names)]

    def answer(model, status, text, picked):
        return {"model_id": model, "status": status, "response_text": text, "entities": picked, "week_start": week}

    def question(slug, text, picked):
        return {"question": {"slug": slug, "text": text}, "week_start": week, "methodology_version": "4.0",
                "models": [], "entities": picked, "responses": [
                    answer("m/one", "ok", "비밀 답 원문입니다. 휠체어로 갈 수 있습니다", picked),
                    answer("m/two", "ok", "계단식 논이 좋습니다", picked[:2]),
                    answer("m/three", "failed", "턱", picked), answer("m/four", "empty", "", [])]}

    return [question("fx-rain", "비 오는 날 가볼 만한 가짜 실내 명소", ents[:6]),
            question("fx-sea", "가짜 바다 여행지 추천", ents[4:])]


class Fake:
    def __init__(self, week=WEEK, runs=None, names=NAMES, source="live", fail=None):
        self.week, self.names, self.source, self.fail = week, names, source, fail
        self.runs = runs or [{"week_start": week, "status": "completed"}]
        self.calls, self.stale_since = 0, None

    def get(self, path, **params):
        self.calls += 1
        if path == "/runs":
            return {"runs": self.runs}
        if self.fail:
            raise self.fail
        if path == "/questions/results":
            return {"results": results(self.week, self.names)}
        slug = path.split("/")[2]
        found = [r for r in results(params["week"], self.names) if r["question"]["slug"] == slug]
        if not found:
            raise genrank.ApiError(404, "NOT_FOUND")
        return found[0]


def config(**over):
    cfg = {"site_url": "https://example.invalid/ask/", "questions": [{"slug": "fx-rain"}, {"slug": "fx-sea"}],
           "first_week": "2026-12-06", "max_questions": 40, "indexnow_key": "", "verify": {}, "links": [],
           "word_ignore": ["계단식 논"], "show_findings": []}
    cfg.update(over)
    return cfg


def empty_data(folder):
    os.makedirs(os.path.join(folder, "weeks"), exist_ok=True)
    with open(os.path.join(folder, "index.json"), "w") as f:
        json.dump({"latest": None, "weeks": [], "last_run": None}, f)
    return folder


def week_data(folder, client=None, recs=None, cfg=None):
    data = empty_data(folder)
    collect.run(client or Fake(), cfg or config(), data, recs or records())
    return data
