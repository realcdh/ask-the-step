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

    def test_an_answer_in_the_trip_does_not_move_the_screen(self):
        self.place("가짜전망대")
        self.press("an")
        self.page.goto(self.url + "trip/")
        self.page.set_viewport_size({"width": 360, "height": 400})
        self.page.click("li button[aria-expanded]")
        for q in ("au", "ay", "rn", "by", "cn"):
            button = self.page.locator(f'li [data-q="{q}"]')
            button.evaluate("e => e.scrollIntoView({block: 'center', behavior: 'instant'})")
            top = button.bounding_box()["y"]
            button.click()
            self.assertAlmostEqual(button.bounding_box()["y"], top, delta=2, msg=q)

    def test_three_answers_move_up_and_travel_in_a_link(self):
        self.place("가짜전망대")
        for q in ("an", "by", "cy"):
            self.press(q)
        self.assertIn("전화로 확인: 턱 없음", self.page.locator(".result").first.inner_text())
        self.page.goto(self.url + "area/부산/")
        self.assertEqual(self.page.locator('.list.above li[data-name="가짜전망대"]').count(), 1)
        self.page.goto(self.url + "trip/")
        self.assertIn("가짜전망대", self.page.inner_text(".trip.up"))
        self.page.evaluate("""() => { navigator.share = async (d) => { window.sent = d }; }""")
        self.page.click("button.send")
        sent = self.page.evaluate("window.sent")
        self.assertRegex(sent["text"], r"^출입문 기록이 있거나 전화로 확인한 곳: 가짜전망대\(\d+월 \d+일 전화, 턱 없음, 휠체어 화장실 있음, 주차칸에서 턱 없이 갈 수 있음\)$")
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
        self.assertIn("2022-11-25 기록", alt)
        self.assertIn("가기 전에 전화로 확인하세요", alt)

    def test_place_heard_to_have_a_step_is_not_offered(self):
        for name in ("가짜전시관", "가짜전망대"):
            self.place(name)
            self.press("ay")
            self.press("rn")
        self.assertNotIn("가짜전시관", self.page.inner_text(".alt"))

    def test_step_without_ramp_leaves_the_list_and_comes_back(self):
        self.place("가짜전망대")
        self.press("ay")
        self.press("rn")
        self.page.goto(self.url + "area/부산/")
        row = 'li[data-name="가짜전망대"]'
        self.assertEqual(self.page.locator(".list.hard " + row).count(), 1)
        self.assertEqual(self.page.locator(".list.below " + row).count(), 0)
        self.assertEqual(self.page.locator(".hard-box .swap").count(), 1)
        self.place("가짜전망대")
        self.press("an")
        self.page.goto(self.url + "area/부산/")
        self.assertEqual(self.page.locator(".list.above " + row).count(), 1)
        self.assertFalse(self.page.locator(".hard-box").is_visible())

    def test_message_headings_are_the_screen_headings(self):
        self.place("가짜전망대")
        self.press("ay")
        self.press("rn")
        self.page.goto(self.url + "trip/")
        self.type_in("대신갈박물관")
        self.type_in("없는 이름")
        heads = self.page.locator("#trip h2").all_inner_texts()
        self.page.evaluate("""() => { navigator.share = async (d) => { window.sent = d }; }""")
        self.page.click("button.send")
        lines = self.page.evaluate("window.sent.text").split("\n")
        self.assertEqual([x.split(": ")[0] for x in lines], heads)
        self.assertEqual(len(heads), 3)

    def test_kept_for_a_call_later(self):
        self.place("가짜전망대")
        self.page.click("button.later")
        self.page.goto(self.url + "trip/")
        self.page.evaluate("""() => { navigator.share = async (d) => { window.sent = d }; }""")
        self.assertIn("가짜전망대", self.page.inner_text(".trip.down"))
        self.page.click("button.send")
        self.assertEqual(self.page.evaluate("window.sent.text"), "전화로 물어볼 곳: 가짜전망대(아직 전화 안 함)")

    def test_received_list_does_not_undo_a_later_call(self):
        def saved(date):
            self.page.goto("about:blank")
            self.page.goto(self.url + "trip/" + link([["", "n", "", "", "", date, "곳"]]))
            self.page.click("text=내 기기에 저장")
            self.page.wait_for_selector("text=내 기기에 저장", state="detached")
            return json.loads(self.page.evaluate("localStorage.getItem('ask-the-step')"))[0]["d"]
        self.assertEqual(saved("2026-12-20"), "2026-12-20")
        self.assertEqual(saved("2026-12-10"), "2026-12-20")
        self.assertEqual(saved("2026-12-22"), "2026-12-22")

    def test_names_file_missing(self):
        self.page.route("**/places.json", lambda r: r.abort())
        self.page.goto(self.url + "trip/" + link([["e-1", "n", "", "", "", "2026-12-20", ""]]))
        self.page.wait_for_selector(".broken")
        self.assertNotIn("비어 있습니다", self.page.inner_text("main"))

    def type_in(self, name, sido="부산"):
        n = self.page.locator(".trip > li").count()
        self.page.select_option("#direct [name=sido]", sido)
        self.page.fill("#direct [name=name]", name)
        self.page.click("#direct button")
        self.page.wait_for_function("(n) => document.querySelectorAll('.trip > li').length > n "
                                    "|| document.querySelector('#direct .msg').textContent", arg=n)

    def test_direct_entry_and_twelve_at_most(self):
        self.page.goto(self.url + "trip/")
        for i in range(13):
            self.type_in(f"직접 {i}")
        self.assertEqual(self.page.locator(".trip > li").count(), 12)
        self.assertIn("12곳까지", self.page.inner_text("#direct .msg"))

    def test_typed_name_is_found_in_the_records(self):
        self.page.goto(self.url + "trip/")
        self.type_in("대신갈 박물관")  # on no weekly list
        self.type_in("없는 이름")
        up = self.page.inner_text(".trip.up")
        self.assertIn("장애인용 출입문 있음 (2022-11-25 기록)", up)
        self.assertIn("기록에 적힌 주소: 부산광역시 가짜구 가짜길 8", up)
        self.assertIn("전화 051-000-0000", up)
        self.assertIn("공공 기록에서 같은 이름을 찾지 못했습니다", self.page.inner_text(".trip.down"))
        self.page.locator(".trip.up button", has_text="답 적기").click()
        self.press("ay")
        self.press("rn")
        self.assertIn("가짜전시관", self.page.inner_text(".alt"))
        self.page.evaluate("""() => { navigator.share = async (d) => { window.sent = d }; }""")
        self.page.click("button.send")
        url = self.page.evaluate("window.sent.url")
        other = self.browser.new_context()
        self.addCleanup(other.close)
        page = other.new_page()
        page.goto(url)
        page.wait_for_selector(".trip.hard > li")
        self.assertIn("대신갈박물관", page.inner_text(".trip.hard"))
        self.assertIn("입구에 턱이 있고 경사로가 없다고 들음", page.inner_text(".trip.hard"))
        self.assertIn("가짜전시관", page.inner_text(".trip.hard .alt"))

    def test_typed_name_on_the_weekly_list_keeps_its_page(self):
        self.page.goto(self.url + "trip/")
        self.type_in("가짜 전시관")
        self.assertEqual(self.page.locator('.trip.up h3 a[href*="/place/"]').count(), 1)

    def test_records_file_missing(self):
        self.page.route("**/records/*.json", lambda r: r.abort())
        self.page.goto(self.url + "trip/")
        self.type_in("대신갈박물관")
        self.assertIn("공공 기록을 불러오지 못했습니다", self.page.inner_text("#direct .msg"))
        self.assertEqual(self.page.locator(".trip > li").count(), 0)

    def test_two_names_of_one_record_are_one_line(self):
        self.page.goto(self.url + "trip/")
        self.type_in("홀로해변")
        self.page.fill("#direct [name=name]", "홀로해수욕장")
        self.page.click("#direct button")
        self.page.wait_for_function("document.querySelector('#direct [name=name]').value === ''")
        self.assertEqual(self.page.locator(".trip > li").count(), 1)
        self.assertIn("입구에 턱이 있을 수 있습니다", self.page.inner_text("#trip"))

    def test_received_list_without_the_records_keeps_names_and_answers(self):
        self.page.route("**/records/*.json", lambda r: r.abort())
        self.page.goto(self.url + "trip/" + link([["r:부산:대신갈박물관", "n", "", "", "", "2026-12-20", "대신갈박물관"],
                                                  ["e-gone", "", "", "", "", "", "떠난 곳"]]))
        self.page.wait_for_selector(".trip.up li")
        self.assertIn("대신갈박물관", self.page.inner_text(".trip.up"))
        self.assertIn("공공 기록을 불러오지 못했습니다", self.page.inner_text(".trip.up"))
        self.assertIn("떠난 곳", self.page.inner_text(".trip.down"))

    def test_long_name_travels_in_a_link(self):
        name = "Sounds Forest (The Hyundai Seoul)"
        def longer(route):
            got = route.fetch()
            route.fulfill(response=got, body=got.text().replace('"name": "가짜전망대"', f'"name": "{name}"'))
        self.ctx.route("**/places.json", longer)
        self.place("가짜전망대")
        self.press("an")
        self.page.goto(self.url + "trip/")
        self.page.evaluate("""() => { navigator.share = async (d) => { window.sent = d }; }""")
        self.page.click("button.send")
        url = self.page.evaluate("window.sent.url")
        self.page.goto("about:blank")
        self.page.goto(url)
        self.page.wait_for_selector("text=받은 여행표")
        self.assertIn(name, self.page.inner_text(".trip.up"))

    def test_bad_links_are_refused(self):
        row = ["", "", "", "", "", "", "곳"]
        for bad in ("#t=!!!!", "#t=" + "A" * 4100, link([row] * 13), link({"a": 1}),
                    link([["", "x", "", "", "", "", "곳"]]), link([["", "", "", "", "", "", "가" * 31]]),
                    link([["", "n", "", "", "", "", "곳"]]), link([["", "n", "", "", "", "2026-00-00", "곳"]])):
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
