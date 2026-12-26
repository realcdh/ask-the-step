"""Development screens in preview/ (not committed, band on every page) and their pictures at 360 and 1280 px.

usage: python3 tools/screenshots.py OUT_DIR     both preview sites, layout / target size / console / JS-off checks
       python3 tools/screenshots.py --og        redraw static/og.png (no data on it)
preview/fake: invented places. preview/korea100: the 2025-2026 Korea Tourism 100 names, a matching test only.
"""
import functools
import http.server
import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from pipeline import collect, join, site  # noqa: E402


def serve(root):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send_error(self, code, *a, **k):  # what GitHub Pages does with 404.html
            if code != 404:
                return super().send_error(code, *a, **k)
            with open(os.path.join(root, "404.html"), "rb") as f:
                body = f.read()
            self.send_response(404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=root))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def make_previews(tmp):
    """-> {name: folder}."""
    from tests import helpers as h
    with open(os.path.join(HERE, "tests", "fixtures", "names_100.txt"), encoding="utf8") as f:
        names = [line.strip().split("|")[2] for line in f if "|" in line and not line.startswith("#")]
    out = {}
    for name, client, records, cfg in (
            ("fake", h.Fake(source="fixture"), h.records(), h.config(site_url="<preview>")),
            ("korea100", h.Fake(source="match100", names=names), join.Records.load(), h.config(site_url="<preview>"))):
        data = h.week_data(os.path.join(tmp, name), client, records, cfg)
        out[name] = os.path.join(HERE, "preview", name)
        site.build(data, out[name], cfg, preview=True, records=records)
    out["prekey"] = os.path.join(HERE, "preview", "prekey")  # the real data/ and config, as it would deploy today
    site.build(os.path.join(HERE, "data"), out["prekey"], dict(collect.read_json(os.path.join(HERE, "config.json")), site_url="<preview>"))
    return out


def og():
    from playwright.sync_api import sync_playwright
    font = "file://" + os.path.join(HERE, "static", "plex-kr-Bold.woff2")
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        page = os.path.join(tmp, "og.html")
        with open(page, "w", encoding="utf8") as f:
            f.write(f"""<meta charset="utf-8"><style>@font-face{{font-family:P;src:url({font})}}
body{{margin:0;width:1200px;height:630px;background:#fff;color:#000;font-family:P;position:relative}}
h1{{position:absolute;left:90px;bottom:330px;font-size:100px;margin:0}}p{{position:absolute;left:90px;right:90px;top:400px;
font-size:38px;word-break:keep-all}}i{{position:absolute;left:0;right:0;top:330px;height:24px;background:#000}}
b{{position:absolute;left:0;top:290px;width:200px;height:40px;background:#000}}</style>
<h1>{site.NAME}</h1><b></b><i></i><p>{site.LEAD}</p>""")
        b = p.chromium.launch(args=["--allow-file-access-from-files"])
        pg = b.new_page(viewport={"width": 1200, "height": 630})
        pg.goto("file://" + page)
        pg.evaluate("document.fonts.ready")
        pg.screenshot(path=os.path.join(HERE, "static", "og.png"))
        b.close()


CHECK = """() => ({
  overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  small: [...document.querySelectorAll('a,button,input,select,summary')]
    .map(e => [e.getBoundingClientRect(), e.textContent.trim().slice(0, 20)])
    .filter(([r]) => r.height > 0 && r.height < 47.5).map(([r, t]) => `${t}:${Math.round(r.height)}`)
})"""


def main(out):
    from playwright.sync_api import sync_playwright
    os.makedirs(out, exist_ok=True)
    problems, count = [], 0

    def answered(pg):
        pg.click('[data-q="ay"]')
        pg.click('[data-q="rn"]')

    def trip(pg):
        for name, sido in (("예시 전시관", "부산"), ("예시 공원", "제주")):
            add(pg, name, sido)

    def add(pg, name, sido):
        n = pg.locator(".trip > li").count()
        pg.select_option("#direct [name=sido]", sido)
        pg.fill("#direct [name=name]", name)
        pg.click("#direct button")
        pg.wait_for_function("(n) => document.querySelectorAll('.trip > li').length > n", arg=n)

    def real(pg):  # real records, no answer pressed: nobody has called these places
        for name, sido in (("경복궁", "서울"), ("해운대해수욕장", "부산"), ("성산일출봉", "제주"), ("전주 한옥마을", "전북"),
                           ("감천문화마을", "부산")):
            add(pg, name, sido)
        pg.locator(".trip.down li", has_text="성산일출봉").locator("button", has_text="답 적기").click()

    shots = [("01_home", "fake", "", None), ("02_area", "fake", "area/부산/", None),
             ("03_question", "fake", "when/fx-rain/", None), ("04_place_door", "fake", "place/가짜전시관/", None),
             ("05_place_blocked", "fake", "place/가짜전망대/", answered), ("06_trip_empty", "fake", "trip/", None),
             ("07_trip", "fake", "trip/", trip), ("08_how", "fake", "how/", None),
             ("09_not_found", "fake", "nope/x", None), ("10_before_key", "prekey", "", None),
             ("14_before_key_trip", "prekey", "trip/", real),
             ("15_before_key_how", "prekey", "how/", None),
             ("11_korea100_home", "korea100", "", None), ("12_korea100_area", "korea100", "area/서울/", None)]
    with tempfile.TemporaryDirectory() as tmp:
        servers = {k: serve(v) for k, v in make_previews(tmp).items()}
        url = lambda k, path="": f"http://127.0.0.1:{servers[k].server_address[1]}/{path}"
        with sync_playwright() as p:
            b = p.chromium.launch()
            for width, height in ((360, 740), (1280, 900)):
                for name, key, path, act in shots:
                    ctx = b.new_context(viewport={"width": width, "height": height}, reduced_motion="reduce")
                    pg = ctx.new_page()
                    errors = []
                    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
                    pg.on("pageerror", lambda x: errors.append(str(x)))
                    pg.goto(url(key, path))
                    pg.wait_for_load_state("networkidle")
                    if act:
                        act(pg)
                    pg.evaluate("document.fonts.ready")
                    r = pg.evaluate(CHECK)
                    errors = [x for x in errors if not (name == "09_not_found" and "404" in x)]
                    if r["overflow"] > 0 or r["small"] or errors:
                        problems.append(f"{name}@{width}: {r} {errors}")
                    pg.screenshot(path=os.path.join(out, f"{name}_{width}.png"), full_page=True)
                    count += 1
                    ctx.close()
                ctx = b.new_context(viewport={"width": width, "height": height}, java_script_enabled=False)
                pg = ctx.new_page()
                pg.goto(url("fake", "place/가짜전시관/"))
                if not (pg.is_visible(".items") and "자바스크립트가 필요합니다" in pg.inner_text("main")):
                    problems.append(f"no-js@{width}")
                pg.screenshot(path=os.path.join(out, f"13_no_js_{width}.png"), full_page=True)
                count += 1
                pg.goto(url("fake"))
                pg.keyboard.press("Tab")
                if pg.evaluate("document.activeElement.tagName") != "A":
                    problems.append(f"keyboard@{width}")
                ctx.close()
            b.close()
        for s in servers.values():
            s.shutdown()
    print(f"{count} screenshots in {out}")
    print("\n".join(problems) or "checks: overflow 0, targets >= 48 px, no console errors, JS-off ok")
    return 1 if problems else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--og"]:
        sys.exit(og())
    if len(args) != 1 or args[0].startswith("-"):
        sys.exit(__doc__)
    sys.exit(main(args[0]))
