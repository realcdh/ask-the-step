import os
import unittest

from pipeline import join
from tests import helpers as h

HERE = os.path.dirname(os.path.abspath(__file__))


class States(unittest.TestCase):
    def judge(self, name, key="x"):
        return join.judge(h.records(), key, name)

    def test_eight_states(self):
        got = {self.judge(n, h.IDS.get(n, "x"))["state"] for n in
               ("가짜지역", "가짜해수욕장", "가짜공원", "가짜전시관", "가짜수목원", "가짜전망대", "가짜숲길", "가짜동굴")}
        self.assertEqual(got, {"area", "ambiguous", "conflict", "door", "partial", "blank", "opened", "none"})

    def test_only_a_door_record_goes_above(self):
        self.assertTrue(self.judge("가짜전시관")["above"])
        for n in ("가짜수목원", "가짜공원", "가짜해수욕장", "가짜전망대"):
            self.assertFalse(self.judge(n)["above"], n)

    def test_partial_names_what_is_recorded(self):
        self.assertEqual(self.judge("가짜수목원")["sentence"], "출입문 기록은 없고 화장실 기록만 있습니다")

    def test_no_sentence_says_none_or_cannot_go(self):
        rows = [h.row(1, "가", "N", "Y", "Y")]
        for state in ("area", "ambiguous", "conflict", "door", "partial", "blank", "opened", "none"):
            text = join.sentence(state, rows)
            self.assertNotIn("없음", text)
            self.assertNotIn("못 감", text)

    def test_beach_alias_and_region_prefix(self):
        r = join.Records([h.row(1, "해운대블루라인파크", gu="해운대구"), h.row(2, "가짜해변")])
        self.assertEqual([x["id"] for x in r.find("해운대 블루라인파크")], ["1"])
        self.assertEqual([x["id"] for x in r.find("블루라인파크")], ["1"])
        self.assertEqual([x["id"] for x in r.find("가짜 해수욕장(부산)")], ["2"])

    def test_similar_name_is_not_a_match(self):
        self.assertIsNone(self.judge("가짜전시"))
        self.assertIn("가짜전시관", h.records().similar("가짜전시"))

    def test_hand_table_wins(self):
        r = join.Records(h.ROWS, [{"entity_id": "x", "name": "가짜해수욕장", "kind": "place", "register_ids": "7",
                                   "phone": "033-1", "source_url": "https://example.invalid"}])
        p = join.judge(r, "x", "가짜해수욕장")
        self.assertEqual((p["state"], p["sido"], p["phone"]), ("door", "강원", "033-1"))

    def test_dash_means_no_record(self):
        r = join.Records(h.ROWS, [{"entity_id": "x", "name": "가짜전시관", "kind": "place", "register_ids": "-"}])
        self.assertEqual(join.judge(r, "x", "가짜전시관")["state"], "none")

    def test_unsorted_new_name(self):
        self.assertIsNone(self.judge("처음 보는 가짜"))

    def test_alternatives(self):
        r = h.records()
        got = join.alternatives(r, join.judge(r, "x", "가짜전망대"))
        self.assertEqual([a["row"]["name"] for a in got], ["가짜전시관", "대신갈박물관", "먼박물관"])


class Closed(unittest.TestCase):
    """data/closed.csv as committed."""

    def setUp(self):
        self.r = join.Records.load()
        self.shut = join.read_csv(os.path.join(join.ROOT, "data", "closed.csv"))

    def test_ids_still_name_the_same_records(self):
        for c in self.shut:
            self.assertEqual(self.r.rows[c["register_id"]]["name"], c["name"])
            self.assertTrue(c["note"] and c["source_url"].startswith("https://"))

    def test_closed_places_are_never_alternatives(self):
        ids = {c["register_id"] for c in self.shut}
        for sido, gu in {(join.short_sido(self.r.rows[i]["sido"]), self.r.rows[i]["sigungu"]) for i in ids}:
            place = {"sido": sido, "sigungu": gu, "rows": []}
            got = {a["row"]["id"] for a in join.alternatives(self.r, place, limit=9999)}
            self.assertTrue(got)
            self.assertFalse(got & ids)

    def test_closed_is_said_and_the_door_record_stays(self):
        p = join.judge(self.r, "", "국립중앙박물관국립한글박물관")
        self.assertEqual(p["state"], "door")
        self.assertRegex(p["sentence"], r"^휴관 중, .*\. 장애인용 출입문 있음")
        rows = [x for x in self.r.rows.values() if x["sido"] == "서울특별시"]
        names, places = join.lookup(rows)
        self.assertIn("운영 종료", places[names["t팩토리"]]["sentence"])


class RealRecords(unittest.TestCase):
    """data/register.csv as committed."""

    @classmethod
    def setUpClass(cls):
        cls.rows = join.read_csv(os.path.join(join.ROOT, "data", "register.csv"))

    def test_same_name_far_apart_is_ambiguous(self):
        r = join.Records(self.rows)
        for name in ("국립민속박물관", "송정해수욕장"):
            self.assertEqual(join.judge(r, "x", name)["state"], "ambiguous", name)

    def test_tour_100_names_without_region(self):
        """130 names of the 2025-2026 Korea Tourism 100 against 15111386 alone."""
        r = join.Records([x for x in self.rows if not x["id"].startswith("o")])
        with open(os.path.join(HERE, "fixtures", "names_100.txt"), encoding="utf8") as f:
            names = [line.strip().split("|")[2] for line in f if "|" in line and not line.startswith("#")]
        found = [r.find(n) for n in names]
        one = sum(1 for f_ in found if f_ and not join.apart(f_))
        many = sum(1 for f_ in found if f_ and join.apart(f_))
        self.assertEqual((len(names), one, many), (130, 57, 2))

    def test_tour_100_names_by_region(self):
        """The numbers written on /how/, in the README and in the entry text."""
        by, got = {}, {}
        for r in self.rows:
            by.setdefault(join.short_sido(r["sido"]), []).append(r)
        look = {s: join.lookup(rows) for s, rows in by.items()}
        with open(os.path.join(HERE, "fixtures", "names_100.txt"), encoding="utf8") as f:
            for line in f:
                if "|" in line and not line.startswith("#"):
                    sido, _, name = line.strip().split("|")
                    names, places = look[join.short_sido(sido + "도" if len(sido) == 3 else sido)]
                    at = names.get(join.norm(name))
                    state = "none" if at is None else places[at]["state"]
                    got[state] = got.get(state, 0) + 1
        self.assertEqual(got, {"door": 43, "partial": 8, "blank": 8, "opened": 4, "none": 67})


class Lookup(unittest.TestCase):
    def test_same_answer_as_judge(self):
        rows = [r for r in h.ROWS if r["sido"] == "부산광역시"]
        names, places = join.lookup(rows)
        for name in ("가짜전시관", "가짜수목원", "가짜전망대", "가짜공원", "가짜숲길"):
            want = join.judge(join.Records(rows), "", name)
            got = places[names[join.norm(name)]]
            self.assertEqual((got["state"], got["sentence"], got["phone"]), (want["state"], want["sentence"], want["phone"]))
        self.assertNotIn("가짜전시", names)
        self.assertTrue(places[names["가짜전시관"]]["address"])

    def test_undecided_place_shows_no_branch(self):
        names, places = join.lookup([h.row(1, "가짜체육관", branch="동점"), h.row(2, "가짜체육관", branch="서점", lat=35.9)])
        got = places[names["가짜체육관"]]
        self.assertEqual((got["state"], got["name"]), ("ambiguous", "가짜체육관"))


if __name__ == "__main__":
    unittest.main()
