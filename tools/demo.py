"""Demo video, silent with captions, 1920 x 1080, 57 s (needs Playwright and ffmpeg). Design section 11.

usage: python3 tools/demo.py OUT.mp4 URL       the deployed site
       python3 tools/demo.py OUT.mp4 --fake    rehearsal on invented data; the band stays on screen
FFMPEG=/path picks another ffmpeg.
Numbers in captions are read from the page while recording. The answers pressed are for the demo (said on screen);
the blocked entrance is shown on an invented, hand-typed place so no real place gets a bad answer.
"""
import base64
import os
import subprocess
import sys
import tempfile
import time
from html import escape

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from pipeline import site  # noqa: E402
from tools import screenshots  # noqa: E402

STAGE = """<!doctype html><meta charset="utf-8"><style>%s
body{margin:0;width:1920px;height:1080px;overflow:hidden;background:#000;color:#fff;font:700 56px/1.45 "Plex KR",sans-serif;word-break:keep-all}
#screen{position:absolute;left:150px;top:18px;width:588px;height:1045px;overflow:hidden}
iframe{position:absolute;left:0;top:0;width:420px;height:746px;border:0;background:#fff;transform:scale(1.4);transform-origin:0 0}
#say{position:absolute;left:860px;right:90px;top:0;bottom:0;display:flex;flex-direction:column;justify-content:center;gap:48px}
p{margin:0;white-space:pre-line}#note{font-size:38px;line-height:1.5;color:#f2b705}
/* 0 to 5.8 s: large words first, small phone on the right */
.open{font-size:84px}.open #screen{left:1430px;top:167px;width:420px;height:746px}.open iframe{transform:none}
.open #say{left:90px;right:530px}
/* close-up: a crop of the same live screen, body text at 40 px */
.zoom{font-size:52px}.zoom #screen{left:20px;width:960px;height:1044px}.zoom iframe{transform:translate(-24px,-373px) scale(2.4)}
.zoom #say{left:1030px;right:50px}.zoom #note{font-size:34px}
.flip #screen{left:940px}.flip #say{left:50px;right:1030px}
/* last card: words over the dimmed phone */
.end{font-size:62px;text-align:center}.end #screen{left:666px;opacity:.18}.end #say{left:0;right:0;top:330px;bottom:330px;background:#000}
#fake{position:absolute;right:20px;top:10px;font-size:28px;color:#f2b705}
#tap{position:absolute;width:76px;height:76px;margin:-38px;border-radius:50%%;border:8px solid #f2b705;
background:rgba(242,183,5,.35);opacity:0;pointer-events:none}#tap.on{animation:tap .7s ease-out}
#tap.around{margin:0;border-radius:12px;background:none;opacity:1}
@keyframes tap{0%%{opacity:1;transform:scale(1.5)}60%%{opacity:1;transform:scale(.8)}100%%{opacity:0;transform:scale(1)}}</style>
<div id="screen"><iframe name="phone" src="%s"></iframe></div><div id="say"><p id="text"></p><p id="note"></p></div>
<b id="fake">%s</b><b id="tap"></b>"""
SHARE = "navigator.share = async (d) => { window.sent = d; };"


def faces():
    """The app's own OFL font for the captions, so the film does not depend on installed fonts."""
    out = []
    for weight, name in ((400, "Regular"), (700, "Bold")):
        with open(os.path.join(HERE, "static", f"plex-kr-{name}.woff2"), "rb") as f:
            data = base64.b64encode(f.read()).decode()
        out.append(f'@font-face{{font-family:"Plex KR";font-weight:{weight};src:url(data:font/woff2;base64,{data})}}')
    return "".join(out)


class Film:
    """Frames are taken in real time, so scrolling, taps and the line moving are in the film; page loads are not."""

    def __init__(self, page, folder):
        self.page, self.folder, self.frames, self.total, self.said = page, folder, [], 0.0, []

    def hold(self, seconds):
        end = self.total + seconds
        then = time.monotonic()
        while end - self.total > 0.02:
            f = os.path.join(self.folder, f"{len(self.frames):05d}.jpg")
            self.page.screenshot(path=f, type="jpeg", quality=95)
            now = time.monotonic()
            d = round(min(now - then, end - self.total), 3)
            then = now
            self.frames.append((f, d))
            self.total += d

    def layout(self, name=""):
        self.page.evaluate("n => { document.body.className = n }", name)

    def caption(self, text, note=""):
        """" / " in the text is a fixed line break; a part that wraps by itself is reported."""
        parts = text.split(" / ")
        lines = self.page.evaluate("""([t, n]) => { text.textContent = t; note.textContent = n;
            const r = document.createRange(); r.selectNodeContents(text);
            return new Set([...r.getClientRects()].map(x => Math.round(x.top))).size }""", ["\n".join(parts), note])
        if len(parts) > 1 and lines != len(parts):
            print(f"caption wraps at {self.total:.1f} s: {lines} lines for {len(parts)}: {text}", file=sys.stderr)
        self.said.append((self.total, text, note))

    def until(self, second):
        """Hold up to the given second of the film."""
        if self.total > second + 0.05:
            print(f"over time: {self.total:.1f} s at the {second} s mark", file=sys.stderr)
        self.hold(second - self.total)

    def save(self, out):
        listing = os.path.join(self.folder, "list.txt")
        with open(listing, "w") as f:
            f.write("ffconcat version 1.0\n" + "".join(f"file {os.path.basename(p)}\nduration {s}\n" for p, s in self.frames)
                    + f"file {os.path.basename(self.frames[-1][0])}\n")
        subprocess.run([os.environ.get("FFMPEG", "ffmpeg"), "-v", "error", "-y", "-f", "concat", "-i", listing,
                        "-vf", "fps=30,scale=out_range=tv,format=yuv420p", "-t", str(round(self.total, 2)), "-c:v", "libx264", "-crf", "18",
                        "-color_range", "tv", "-movflags", "+faststart", out], check=True)
        ends = [t for t, _, _ in self.said[1:]] + [self.total]
        with open(os.path.splitext(out)[0] + ".captions.txt", "w", encoding="utf8") as f:
            for (start, text, note), end in zip(self.said, ends):
                f.write(f"{start:04.1f}-{end:04.1f}\t{text}\t{note}\n".replace("해변을\n", "해변을 "))


def record(out, url):
    from playwright.sync_api import sync_playwright
    url = url.rstrip("/") + "/"
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, locale="ko-KR", timezone_id="Asia/Seoul")
        ctx.add_init_script(SHARE)
        page = ctx.new_page()
        page.set_content(STAGE % (faces(), escape(url), "시험용 가짜 자료" if "127.0.0.1" in url else ""))
        page.evaluate("document.fonts.ready")
        phone = page.frame(name="phone")
        film = Film(page, tmp)

        def ready():
            phone.wait_for_load_state("networkidle")
            phone.evaluate("document.fonts.ready")

        def go(path):
            phone.goto(url + path)
            ready()

        def scroll(selector, block="center", seconds=0.8):
            phone.locator(selector).first.evaluate(
                "(e, b) => e.scrollIntoView({block: b, behavior: 'smooth'})", block)
            film.hold(seconds)

        def tap(selector, around=False):
            """A ring on the button; `around` draws it outside, for a button of the ring's own colour."""
            box = phone.locator(selector).first.bounding_box()
            page.evaluate("""([b, around]) => { tap.className = ''; tap.removeAttribute('style');
                if (around) Object.assign(tap.style, {left: b.x - 12 + 'px', top: b.y - 12 + 'px',
                                                      width: b.width + 8 + 'px', height: b.height + 8 + 'px'});
                else Object.assign(tap.style, {left: b.x + b.width / 2 + 'px', top: b.y + b.height / 2 + 'px'});
                void tap.offsetWidth; tap.className = around ? 'around' : 'on' }""", [box, around])
            film.hold(0.35)

        def press(selector, seconds=1.0, to=None, around=False):
            scroll(selector, seconds=0.5)
            tap(selector, around)
            page.evaluate("tap.className = ''")  # the ring must not stay over the next screen
            phone.locator(selector).first.click()
            if to:  # a link: wait for the next page, or the frame is blank
                phone.wait_for_url(to)
                ready()
            film.hold(seconds)

        def glide(selector, seconds):
            """A slow scroll that takes the whole time, until the element is in the middle."""
            phone.locator(selector).first.evaluate("""(e, ms) => { const y0 = scrollY, t0 = performance.now(),
                y1 = y0 + e.getBoundingClientRect().top - innerHeight / 2;
                const step = (t) => { const k = Math.min(1, (t - t0) / ms);
                    scrollTo({top: y0 + (y1 - y0) * k, behavior: 'instant'}); if (k < 1) requestAnimationFrame(step) };
                requestAnimationFrame(step) }""", seconds * 1000)
            film.hold(seconds)

        ready()
        if not phone.locator(".split a.ask").count():
            raise SystemExit("아직 측정한 목록이 없어 찍을 화면이 없습니다")
        scope = phone.locator("main p", has_text="에서 센 것").first.inner_text()
        film.layout("open")
        film.caption("휠체어를 타는 어머니와 여행 갑니다. / AI가 권한 곳, / 들어갈 수 있을까요?", site.NAME)
        film.until(1.95)  # the press itself lands at 2.8 s

        area = ".areas a >> nth=0"
        name = phone.locator(area).inner_text()
        press(area, 0, to="**/area/**")
        up, down = (phone.locator(f'.split li[data-above="{a}"]').count() for a in (1, 0))
        film.until(5.8)
        film.layout()
        film.caption(f"{name}에서 출입문 기록이 있는 곳 {up}곳 / 전화로 물어볼 곳 {down}곳", scope.replace("해변을 ", "해변을\n"))
        film.until(7.0)
        scroll(".list.above > li", "start")
        film.until(8.8)
        film.layout("zoom")
        scroll(".list.above > li >> nth=-1")  # the end of the upper list, just above the thick line
        film.until(11.4)
        glide(".list.below > li >> nth=1", 2.4)
        film.until(14)

        film.layout()
        film.caption("기록이 없는 곳은 / 전화로 세 가지를 묻습니다")
        place = phone.locator(".list.below > li").first.get_attribute("data-id")
        press(".list.below a.ask", 0.3, to="**/place/**")
        phone.wait_for_selector(".panel")
        scroll(".panel", "start")
        film.until(16.3)
        film.layout("zoom")
        questions = phone.locator(".panel fieldset")
        for i, end in enumerate((18.2, 20.1, 22)):
            questions.nth(i).evaluate("""e => { e.parentElement.querySelectorAll('fieldset').forEach(x => x.style.outline = '');
                e.style.outline = '5px solid #f2b705'; e.scrollIntoView({block: 'center', behavior: 'smooth'}) }""")
            film.until(end)
        questions.evaluate_all("all => all.forEach(x => x.style.outline = '')")
        film.layout("zoom flip")

        demo = "시연용으로 누른 답. 실제 통화가 아닙니다"
        film.caption("통화하면서 누르면 됩니다", demo)
        for q in ("an", "by", "cy"):
            press(f'[data-q="{q}"]', 1.4)
        scroll('.panel [role="status"]', seconds=1.6)
        go(f"area/{name}/")
        film.caption("확인한 곳은 / 굵은 선 위로 올라갑니다", demo)
        moved = f'.list.above li[data-id="{place}"]'
        scroll(".step", "end", 1.0)  # the row and the thick line under it in one view
        # the app's own 0.3 s move, played again now that the row is in view
        phone.locator(moved).evaluate("e => { e.classList.remove('moved'); void e.offsetWidth; e.classList.add('moved') }")
        film.until(34)

        go("trip/")
        film.layout()
        film.caption(f"못 들어가면 / {name}에서 출입문 기록이 있는 곳을 / 다시 봅니다",
                     "시연용으로 누른 답. 예시 전시관은 지어낸 이름입니다")
        scroll("#direct", seconds=0.5)
        phone.locator("#direct [name=sido]").select_option(name)
        for i in range(1, len("예시 전시관") + 1):
            phone.fill("#direct [name=name]", "예시 전시관"[:i])
            film.hold(0.08)
        press("#direct button", 0.5)
        row = '.trip li:has-text("예시 전시관")'
        press(f'{row} button:has-text("답 적기")', 0.3)
        press('[data-q="ay"]', 0.4)
        press('[data-q="rn"]', 0.3)
        film.layout("zoom")
        scroll("h2:has-text('들어가기 어려운 곳')", "start", 1.0)
        scroll(f"{row} .panel > p a", seconds=0.6)
        press(f"{row} .panel > p a", 0.2, to="**/area/**")
        film.layout()
        scroll(".list.above > li", "start", 0.8)  # three or more recorded places on screen
        film.until(43)

        go("trip/")
        film.caption("확인한 표를 가족에게 보냅니다", demo)
        film.hold(0.8)
        press("button.send", 0.8, around=True)
        sent = phone.evaluate("window.sent.url")
        phone.goto("about:blank")
        phone.goto(sent)
        ready()
        phone.wait_for_selector(".trip li")
        film.until(45.5)
        film.layout("zoom")
        scroll(".trip li", seconds=2.0)
        glide(".step", 1.5)
        film.until(50)

        go("how/")
        weeks = phone.locator("main p", has_text="측정 주:").first.inner_text().split("측정 주: ")[1].split(". ")[0]
        film.layout("end")
        film.caption(f"GenRank.com API로 받은 여행지와 공공 기록을 이었습니다. / 출처: GenRank.com, {weeks} 측정",
                     "주소는 배포 뒤 표시" if "127.0.0.1" in url else url.split("//")[1].rstrip("/"))
        film.hold(1.5)
        scroll("main p:has-text('에서 센 것')", seconds=2.5)
        scroll("footer", "end", seconds=1.0)
        film.until(57)
        film.save(out)
        browser.close()
    print(f"{film.total:.1f} s, {len(film.frames)} frames: {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    if sys.argv[2] != "--fake":
        sys.exit(record(sys.argv[1], sys.argv[2]))
    with tempfile.TemporaryDirectory() as folder:
        server = screenshots.serve(screenshots.make_previews(folder)["fake"])
        record(sys.argv[1], f"http://127.0.0.1:{server.server_address[1]}/")
        server.shutdown()
