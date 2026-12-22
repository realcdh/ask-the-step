"""Demo video, silent with captions, 1920 x 1080, 57 s (needs Playwright and ffmpeg). Design section 11.

usage: python3 tools/demo.py OUT.mp4 URL       the deployed site
       python3 tools/demo.py OUT.mp4 --fake    rehearsal on invented data; the band stays on screen
FFMPEG=/path picks another ffmpeg.
Numbers in captions are read from the page while recording. The answers pressed are for the demo (said on screen);
the blocked entrance is shown on an invented, hand-typed place so no real place gets a bad answer.
"""
import os
import subprocess
import sys
import tempfile
from html import escape

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from pipeline import site  # noqa: E402
from tools import screenshots  # noqa: E402

STAGE = """<!doctype html><meta charset="utf-8"><style>body{margin:0;width:1920px;height:1080px;overflow:hidden;
background:#000;color:#fff;font:700 52px/1.45 "IBM Plex Sans KR","Apple SD Gothic Neo",sans-serif;word-break:keep-all}
iframe{position:absolute;left:150px;top:18px;width:420px;height:746px;border:0;background:#fff;transform:scale(1.4);
transform-origin:0 0}div{position:absolute;left:860px;right:90px;top:0;bottom:0;display:flex;flex-direction:column;
justify-content:center;gap:48px}#note{font-size:34px;color:#f2b705}</style>
<iframe name="phone" src="%s"></iframe><div><p id="text"></p><p id="note"></p></div>"""
SHARE = "navigator.share = async (d) => { window.sent = d; };"


class Film:
    def __init__(self, page, folder):
        self.page, self.folder, self.frames = page, folder, []

    def shot(self, seconds):
        f = os.path.join(self.folder, f"{len(self.frames):04d}.png")
        self.page.screenshot(path=f)
        self.frames.append((f, seconds))

    def caption(self, text, note=""):
        self.page.evaluate("([t, n]) => { text.textContent = t; note.textContent = n }", [text, note])

    def until(self, second):
        """Hold the current screen up to the given second of the film."""
        self.shot(round(second - sum(s for _, s in self.frames), 2))

    def save(self, out):
        listing = os.path.join(self.folder, "list.txt")
        with open(listing, "w") as f:
            f.write("ffconcat version 1.0\n" + "".join(f"file {os.path.basename(p)}\nduration {s}\n" for p, s in self.frames)
                    + f"file {os.path.basename(self.frames[-1][0])}\n")
        subprocess.run([os.environ.get("FFMPEG", "ffmpeg"), "-v", "error", "-y", "-f", "concat", "-i", listing, "-vf", "fps=30,format=yuv420p",
                        "-t", str(round(sum(s for _, s in self.frames), 2)), "-c:v", "libx264", "-crf", "18",
                        "-movflags", "+faststart", out], check=True)


def record(out, url):
    from playwright.sync_api import sync_playwright
    url = url.rstrip("/") + "/"
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce")
        ctx.add_init_script(SHARE)
        page = ctx.new_page()
        page.set_content(STAGE % escape(url))
        phone = page.frame(name="phone")

        def go(path):
            phone.goto(url + path)
            phone.wait_for_load_state("networkidle")

        def center(selector):
            phone.locator(selector).first.evaluate("e => e.scrollIntoView({block: 'center'})")

        def press(selector, seconds=1.2, to=None):
            center(selector)
            film.shot(0.4)
            phone.click(selector)
            if to:  # a link: wait for the next page, or the frame is blank
                phone.wait_for_url(to)
                phone.wait_for_load_state("networkidle")
            film.shot(seconds)

        phone.wait_for_load_state("networkidle")
        if not phone.locator(".split a.ask").count():
            raise SystemExit("아직 측정한 목록이 없어 찍을 화면이 없습니다")
        film = Film(page, tmp)
        film.caption("휠체어를 타는 어머니와 여행 갑니다. AI가 권한 곳, 들어갈 수 있을까요?", site.NAME)
        film.until(5)

        area = phone.locator(".areas a").first
        name = area.inner_text()
        area.click()
        phone.wait_for_url("**/area/**")
        phone.wait_for_load_state("networkidle")
        up, down = (phone.locator(f".list.{c} > li").count() for c in ("above", "below"))
        film.caption(f"{name}에서 기록이 있는 곳 {up}곳, 물어볼 곳 {down}곳")
        film.shot(4)
        center(".step")
        film.until(14)

        film.caption("기록이 없는 곳은 전화로 세 가지를 묻습니다")
        press(".list.below a.ask", 2, to="**/place/**")
        phone.wait_for_selector(".panel")
        center(".panel")
        film.until(22)

        demo = "시연용으로 누른 답"
        film.caption("통화하면서 누르면 됩니다", demo)
        for q in ("an", "by", "cy"):
            press(f'[data-q="{q}"]', 1.6)
        go("trip/")
        film.until(34)

        film.caption("못 들어가면 가까운 곳으로 바꿉니다", demo)
        center("#direct")
        phone.fill("#direct [name=name]", "예시 전시관")
        phone.select_option("#direct [name=sido]", name if name in site.SIDOS else site.SIDOS[0])
        press("#direct button", 0.8)
        row = '.trip li:has-text("예시 전시관")'
        press(f'{row} button:has-text("답 적기")', 0.6)
        press('[data-q="ay"]', 0.8)
        press('[data-q="rn"]', 1.2)
        press(f'{row} .panel > p a', 1, to="**/area/**")
        film.until(42)

        film.caption("확인한 표를 가족에게 보냅니다", demo)
        go("trip/")
        press("button.send", 1.5)
        sent = phone.evaluate("window.sent.url")
        phone.goto("about:blank")
        phone.goto(sent)
        phone.wait_for_selector(".trip li")
        film.until(50)

        go("how/")
        week = phone.inner_text("footer").split("측정 주: ")[1].split(" 주")[0] + " 주"
        film.caption(f"GenRank.com API로 받은 여행지와 공공 기록을 이었습니다. 출처: GenRank.com, {week} 측정",
                     "주소는 배포 뒤 표시" if "127.0.0.1" in url else url)
        film.until(57)
        film.save(out)
        browser.close()
    print(f"{sum(s for _, s in film.frames):.1f} s, {len(film.frames)} frames: {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    if sys.argv[2] != "--fake":
        sys.exit(record(sys.argv[1], sys.argv[2]))
    with tempfile.TemporaryDirectory() as folder:
        server = screenshots.serve(screenshots.make_previews(folder)["fake"])
        record(sys.argv[1], f"http://127.0.0.1:{server.server_address[1]}/")
        server.shutdown()
