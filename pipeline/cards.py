"""Share pictures for each place and area: the name above or below the threshold line, 1200 x 630.

usage: python3 -m pipeline.cards     data/ -> cards/*.png (not committed; pipeline.site picks them up)

Drawn by an installed Chrome (GitHub's ubuntu runner has one; else set CHROME=/path). Without Chrome nothing is
drawn and every page keeps the common og.png.
"""
import base64
import concurrent.futures
import os
import shutil
import subprocess
import sys
import tempfile
from html import escape

from pipeline import collect, join, site

ROOT = join.ROOT
NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
STYLE = """*{box-sizing:border-box}body{margin:0;width:1200px;height:630px;background:#fff;color:#000;word-break:keep-all;
font:700 30px/1.4 P,sans-serif;display:flex;flex-direction:column;justify-content:space-between;padding:40px 64px}
h1{font-size:52px;margin:0;max-height:146px;overflow:hidden}
.up,.down{height:121px;overflow:hidden}.step{height:34px;border-bottom:14px solid #000;position:relative}
.step:before{content:'';position:absolute;left:0;bottom:0;width:120px;height:20px;background:#000}
p{margin:0;font-weight:400;font-size:26px}"""


def markup(title, above, below, week, font="", band=""):
    face = f"@font-face{{font-family:P;src:url(data:font/woff2;base64,{font})}}" if font else ""
    side = lambda title, names: f"<p>{title}</p>{escape(' · '.join(names[:8]))}" if names else ""
    return (f'<!doctype html><html lang="ko"><meta charset="utf-8"><style>{face}{STYLE}</style>'
            f'<h1>{escape(title)}</h1><div class="up">{side("출입문 기록이 있는 곳", above)}</div><div class="step"></div>'
            f'<div class="down">{side("전화로 물어볼 곳", below)}</div>'
            f'<p>{escape(band)} {site.label(week)} · 출처: GenRank.com · {site.NAME}</p></html>')


def draw(binary, page, png):
    with tempfile.TemporaryDirectory() as profile:
        source = os.path.join(profile, "card.html")
        with open(source, "w", encoding="utf8") as f:
            f.write(page)
        subprocess.run([binary, "--headless", "--hide-scrollbars", "--no-first-run", f"--user-data-dir={profile}/p",
                        "--window-size=1200,630", f"--screenshot={png}", "file://" + source],
                       check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(png, "rb") as f:
        head = f.read(24)
    if (int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")) != (1200, 630):
        raise ValueError(f"{png}: not 1200 x 630")


def main():
    if sys.argv[1:]:
        raise SystemExit(__doc__)
    idx, week, entities, _ = site.merged(os.path.join(ROOT, "data"))
    binary = os.environ.get("CHROME") or next(filter(None, map(shutil.which, NAMES)), None)
    if not week or not binary:
        print("no measured week yet" if not week else "no Chrome: pages keep og.png")
        return 0
    places, _ = site.places_of(join.Records.load(), entities)
    areas = {}
    jobs = {}
    for p in places.values():
        jobs["place-" + p["dir"]] = (p["name"], [p["name"]] * p["above"], [p["name"]] * (not p["above"]))
        if p["state"] != "area":
            a = areas.setdefault(p["sido"] or "other", ([], []))
            a[not p["above"]].append(p["name"])
    for sido, (up, down) in areas.items():
        jobs["area-" + sido] = ("지역을 정하지 못한 곳" if sido == "other" else sido, sorted(up), sorted(down))
    out = os.path.join(ROOT, "cards")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    with open(os.path.join(ROOT, "static", "plex-kr-Bold.woff2"), "rb") as f:
        font = base64.b64encode(f.read()).decode()

    def one(item):
        png = os.path.join(out, item[0] + ".png")
        try:
            draw(binary, markup(*item[1], week["week_start"], font), png)
            return 1
        except (OSError, ValueError, subprocess.SubprocessError) as err:  # that page keeps og.png
            print(f"::warning::card: {type(err).__name__}")
            if os.path.exists(png):
                os.remove(png)
            return 0

    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        n = sum(pool.map(one, jobs.items()))
    print(f"{n} of {len(jobs)} cards in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
