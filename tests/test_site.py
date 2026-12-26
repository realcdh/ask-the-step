import json
import os
import re
import tempfile
import unittest

from pipeline import join, site
from tests import helpers as h

SHOWN = re.compile(r"<head>.*?</head>|<[^>]+>", re.S)


def pages(root):
    for folder, _, files in os.walk(root):
        for f in files:
            if f.endswith(".html"):
                with open(os.path.join(folder, f), encoding="utf8") as fh:
                    yield os.path.relpath(os.path.join(folder, f), root), fh.read()


class PreKey(unittest.TestCase):
    def test_no_numbers_no_places(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "public")
            site.build(h.empty_data(os.path.join(tmp, "data")), out, h.config(), records=h.records())
            got = dict(pages(out))
            self.assertEqual(set(got), {"index.html", "404.html", "how/index.html", "trip/index.html"})
            home = got["index.html"]
            self.assertIn(site.PREKEY, home)
            main = re.search(r"<main>(.*)</main>", home, re.S)[1]
            self.assertNotRegex(SHOWN.sub("", main), r"\d")
            with open(os.path.join(out, "records", "부산.json"), encoding="utf8") as f:
                near = json.load(f)["near"]
            self.assertEqual({r[3] for r in near.values()}, {None})  # nobody can say yet what an AI named


class Built(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = h.week_data(os.path.join(cls.tmp.name, "data"))
        cls.out = os.path.join(cls.tmp.name, "public")
        site.build(cls.data, cls.out, h.config(), records=h.records())
        cls.pages = dict(pages(cls.out))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_not_live_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = h.week_data(os.path.join(tmp, "d"), h.Fake(source="fixture"))
            with self.assertRaises(SystemExit):
                site.build(data, os.path.join(tmp, "p"), h.config(), records=h.records())
            site.build(data, os.path.join(tmp, "p"), h.config(), preview=True, records=h.records())
            for name, html in pages(os.path.join(tmp, "p")):
                self.assertIn("시험용 가짜 자료", html, name)

    def test_head_differs_per_page(self):
        indexed = [v for k, v in self.pages.items() if 'rel="canonical"' in v]
        for pattern in (r"<title>(.*?)</title>", r'name="description" content="(.*?)"', r'rel="canonical" href="(.*?)"'):
            values = [re.search(pattern, v)[1] for v in indexed]
            self.assertEqual(len(values), len(set(values)), pattern)
        self.assertTrue(all('property="og:image"' in v for v in self.pages.values()))

    def test_genrank_values_carry_source_link_and_week(self):
        for name, html in self.pages.items():
            if re.match(r"(area|when|place)/", name) or name == "index.html":
                self.assertIn("출처: GenRank.com", html, name)
                self.assertIn('href="https://www.genrank.com/ko-kr', html, name)
                self.assertIn("12월 27일 주", html, name)
            self.assertIn(site.NOTE, html, name)

    def test_site_path_appears_once_in_addresses(self):
        for name in ("sitemap.xml", "robots.txt", "index.html"):
            with open(os.path.join(self.out, name), encoding="utf8") as f:
                text = f.read()
            self.assertIn("https://example.invalid/ask/", text)
            self.assertNotIn("/ask/ask/", text)

    def test_sitemap_count(self):
        with open(os.path.join(self.out, "sitemap.xml"), encoding="utf8") as f:
            n = f.read().count("<loc>")
        indexed = [k for k in self.pages if k not in ("404.html", "trip/index.html")]
        self.assertEqual(n, len(indexed))

    def test_script_name_is_text(self):
        for name, html in self.pages.items():
            self.assertNotIn("<script>alert", html, name)
        self.assertTrue(any("&lt;script&gt;alert" in v for v in self.pages.values()))

    def test_record_date_on_every_place(self):
        for name, html in self.pages.items():
            if name.startswith("place/") and 'class="items"' in html:
                self.assertIn("2022-11-25 기록", html, name)

    def test_hidden_names(self):
        everything = "".join(self.pages.values())
        for name in ("가짜예약앱", "처음 보는 가짜", "비밀 답"):
            self.assertNotIn(name, everything)

    def test_places_json(self):
        with open(os.path.join(self.out, "places.json"), encoding="utf8") as f:
            places = json.load(f)
        alt = next(p for p in places.values() if p["name"] == "가짜전망대")["alt"]
        self.assertEqual(len(alt), 3)
        self.assertEqual(alt[0]["name"], "가짜전시관")
        self.assertTrue(alt[0]["ai"])
        self.assertFalse(alt[1]["ai"])

    def test_names_of_one_place_count_once(self):
        r = join.Records(h.ROWS, [{"entity_id": "b", "name": "가짜 전시장", "kind": "place", "register_ids": "1"},
                                  {"entity_id": "c", "name": "가짜몰", "kind": "place"},
                                  {"entity_id": "d", "name": "가짜몰", "kind": "place"}])
        names = {"a": "가짜전시관", "b": "가짜 전시장", "c": "가짜몰", "d": "가짜 쇼핑몰"}
        places = {k: join.judge(r, k, n) for k, n in names.items()}
        c = site.counts(places, {"ok": 1, "with_word": 0})
        self.assertEqual((c["places"], c["door"]), (2, 1))

    def test_scope_stands_next_to_the_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            site.build(self.data, tmp + "/p", dict(h.config(), show_findings=["a"], scope="질문 2개에서 센 것"), records=h.records())
            got = dict(pages(tmp + "/p"))
            self.assertIn("질문 2개에서 센 것", got["how/index.html"])
            self.assertNotIn("질문 2개에서 센 것", got["trip/index.html"])

    def test_findings_off_until_switched_on(self):
        c = {"ok": 100, "with_word": 3, "places": 120, "door": 40}
        self.assertEqual(site.findings(c, []), [])
        self.assertEqual(len(site.findings(c, ["a", "b"])), 2)
        self.assertEqual(site.findings(dict(c, with_word=20, places=99), ["a", "b"]), [])

    def test_folded_names_stay_in_the_page(self):
        b = site.Builder(os.path.join(self.tmp.name, "f"), h.config(), self.data, False, h.records())
        places = [{"id": f"i{n}", "name": f"곳{n}", "dir": f"d{n}", "slug": f"s{n}", "week": "2026-12-27", "above": False,
                   "rows": [], "sentence": "공공 기록에서 찾지 못했습니다"} for n in range(5)]
        html = b.split(places)
        outside, inside = html.split('<details class="more">')
        self.assertEqual([n for n in range(5) if f">곳{n}</a>" in outside], [0, 1, 2])
        self.assertEqual([n for n in range(5) if f">곳{n}</a>" in inside], [3, 4])
        self.assertIn("나머지 2곳 보기", inside)

    def test_kinds_count_one_place_once(self):
        r = join.Records(h.ROWS, [{"entity_id": "b", "name": "가짜 전시장", "kind": "place", "register_ids": "1"}])
        places = {k: dict(join.judge(r, k, n), questions={q}) for k, n, q in (
            ("a", "가짜전시관", "x"), ("b", "가짜 전시장", "y"), ("c", "가짜전망대", "z"))}
        cfg = {"questions": [{"slug": s, "kind": k} for s, k in (("x", "가"), ("y", "가"), ("z", "나"))]}
        self.assertEqual([(k, n["places"], n["door"]) for k, n in site.kinds(places, cfg)], [("가", 1, 1), ("나", 1, 0)])
        self.assertEqual(site.no_phone(places), 0)

    def test_late_week_banner(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = h.week_data(os.path.join(tmp, "d"))
            from pipeline import collect
            collect.run(h.Fake("2027-01-03", runs=[{"week_start": "2027-01-03", "status": "running"}]),
                        h.config(), data)
            site.build(data, os.path.join(tmp, "p"), h.config(), records=h.records())
            home = dict(pages(os.path.join(tmp, "p")))["index.html"]
            self.assertLess(home.index('class="split"'), home.index("이번 주 목록은 아직 없습니다. 12월 27일 주 목록입니다"))


if __name__ == "__main__":
    unittest.main()
