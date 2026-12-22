"""The trip in a real browser. Skipped where Playwright or its Chromium is missing."""
import base64
import json
import os
import tempfile
import unittest

from pipeline import site
from tests import helpers as h
from tools import screenshots

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


def link(rows):
    return "#t=" + base64.urlsafe_b64encode(json.dumps(rows, ensure_ascii=False).encode()).decode().rstrip("=")


@unittest.skipUnless(sync_playwright, "Playwright is not installed")
class Trip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        data = h.week_data(os.path.join(cls.tmp.name, "data"))
        out = os.path.join(cls.tmp.name, "public")
        site.build(data, out, h.config(site_url="<preview>"), records=h.records())
        cls.server = screenshots.serve(out)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/"
        cls.p = sync_playwright().start()
        try:
            cls.browser = cls.p.chromium.launch()
        except Exception as err:
            cls.p.stop()
            raise unittest.SkipTest(f"no Chromium: {type(err).__name__}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.p.stop()
        cls.server.shutdown()
        cls.tmp.cleanup()

    def setUp(self):
        self.ctx = self.browser.new_context(viewport={"width": 360, "height": 740})
        self.addCleanup(self.ctx.close)
        self.page = self.ctx.new_page()
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def place(self, name):
        self.page.goto(self.url + "place/" + name + "/")
        self.page.wait_for_selector(".panel")

    def press(self, q):
        self.page.click(f'[data-q="{q}"]')

    def test_three_answers_move_up_and_travel_in_a_link(self):
        self.place("가짜전망대")
        for q in ("an", "by", "cy"):
            self.press(q)
        self.assertIn("전화로 확인", self.page.inner_text(".result"))
        self.page.goto(self.url + "area/부산/")
        self.assertEqual(self.page.locator('.list.above li[data-name="가짜전망대"]').count(), 1)
        self.page.goto(self.url + "trip/")
        self.assertIn("가짜전망대", self.page.inner_text(".trip.up"))
        self.page.evaluate("""() => { navigator.share = async (d) => { window.sent = d }; }""")
        self.page.click("button.send")
        sent = self.page.evaluate("window.sent")
        self.assertRegex(sent["text"], r"^확인한 곳: 가짜전망대\(\d+월 \d+일 전화, 턱 없음\)$")
        other = self.browser.new_context()
        self.addCleanup(other.close)
        page = other.new_page()
        page.goto(sent["url"])
        page.wait_for_selector(".trip.up li")
        self.assertIn("받은 여행표", page.inner_text("main"))
        self.assertIn("가짜전망대", page.inner_text(".trip.up"))
        self.assertEqual(page.evaluate("localStorage.getItem('ask-the-step')"), None)
        page.click("text=내 기기에 저장")
        page.wait_for_url(self.url + "trip/")
        page.wait_for_selector(".trip.up li")
        self.assertIn("가짜전망대", page.evaluate("localStorage.getItem('ask-the-step')"))

    def test_step_without_ramp_offers_alternatives(self):
        self.place("가짜전망대")
        self.press("ay")
        self.press("rn")
        self.assertIn("입구에 턱이 있고 경사로가 없다고 들음", self.page.inner_text(".panel"))
        alt = self.page.inner_text(".alt")
        self.assertIn("가짜전시관", alt)
        self.assertIn("AI가 권한 곳은 아닙니다", alt)

    def test_direct_entry_and_twelve_at_most(self):
        self.page.goto(self.url + "trip/")
        for i in range(13):
            self.page.fill("#direct [name=name]", f"직접 {i}")
            self.page.select_option("#direct [name=sido]", "부산")
            self.page.click("#direct button")
        self.assertEqual(self.page.locator(".trip > li").count(), 12)
        self.assertIn("12곳까지", self.page.inner_text("#direct .msg"))

    def test_bad_links_are_refused(self):
        row = ["", "", "", "", "", "", "곳"]
        for bad in ("#t=!!!!", "#t=" + "A" * 4100, link([row] * 13), link({"a": 1}),
                    link([["", "x", "", "", "", "", "곳"]]), link([["", "", "", "", "", "", "가" * 31]])):
            self.page.goto("about:blank")  # the app reloads itself on a hash change
            self.page.goto(self.url + "trip/" + bad)
            self.page.wait_for_selector("#trip .banner")
        self.page.goto("about:blank")
        self.page.goto(self.url + "trip/" + link([["unknown-id", "", "", "", "", "", ""],
                                                  ["", "", "", "", "", "", "<b>x</b>"]]))
        self.page.wait_for_selector(".trip li")
        self.assertEqual(self.page.locator(".trip li").count(), 1)
        self.assertIn("<b>x</b>", self.page.inner_text(".trip li h3"))

    def test_blocked_storage(self):
        self.ctx.add_init_script("Object.defineProperty(window, 'localStorage', {get() { throw new Error('no') }})")
        self.page.goto(self.url + "trip/")
        self.assertIn("이 브라우저에는 저장되지 않습니다", self.page.inner_text(".blocked"))


if __name__ == "__main__":
    unittest.main()
