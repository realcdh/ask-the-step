"""data/ -> public/: static pages, places.json, sitemap.xml.

usage: python3 -m pipeline.site
Refuses data that was not measured by this service (source != live). Development screens are built with
tools/screenshots.py into preview/ and carry a band that cannot be switched off.
"""
import datetime
import json
import os
import shutil
import string
import sys
import urllib.parse
from html import escape as e

from pipeline import collect, join

ROOT = join.ROOT
NAME = "턱부터 묻는 여행"
LEAD = "AI가 권한 여행지, 휠체어로 들어갈 수 있는지 가기 전에 확인하세요"
PREKEY = "AI가 권한 여행지 목록은 GenRank.com 측정값을 받은 뒤 열립니다"
BANDS = {"fixture": "시험용 가짜 자료", "match100": "한국관광 100선으로 하는 맞춤 시험. AI 추천 아님"}
GENRANK = "https://www.genrank.com/ko-kr"
DATASETS = ("https://www.data.go.kr/data/15111386/fileData.do", "https://www.data.go.kr/data/15105717/fileData.do")
SIDOS = "서울 부산 대구 인천 광주 대전 울산 세종 경기 강원 충북 충남 전북 전남 경북 경남 제주".split()
NOTE = ("위아래로 나눈 기준은 이 서비스가 정했습니다. AI가 권했다고 품질이 좋다는 뜻은 아닙니다. "
        "GenRank.com과 제휴하지 않았습니다.")

DOOR = "출입문 기록이 있어도 입구에 턱이 있을 수 있습니다. 가기 전에 전화로 확인하세요."

# the same rules on a public list of names, checked by tests/test_join.py; not an AI recommendation
TOUR100 = ("이름 맞춤 규칙을 문화체육관광부 「2025~2026 한국관광 100선」의 이름 130개에 시도별로 적용했습니다. "
           "장애인용 출입문 기록이 있는 곳은 43곳, 이름은 있지만 출입문 기록이 없거나 항목이 없는 곳은 20곳, "
           "기록에서 찾지 못한 곳은 67곳입니다. 이 목록은 AI가 권한 곳이 아닙니다.")


def label(week):
    d = datetime.date.fromisoformat(week)
    return f"{d.month}월 {d.day}일 주"


def span(first, last):
    return f"{label(first)}부터 {label(last)}까지" if first != last else label(last)


def safe(slug):
    """A GenRank slug becomes a folder name, so nothing that could leave the folder."""
    out = "".join("-" if c in "/\\\0?#%" else c for c in slug).strip(". ")[:80]
    return out or "x"


def quote(text):
    return urllib.parse.quote(text, safe="")


def merged(data):
    """-> (index, latest week file, entities, questions) over the weeks measured the same way as the latest
    (same major methodology version: the API says those are comparable)."""
    idx = collect.read_json(os.path.join(data, "index.json"))
    if not idx["latest"]:
        return idx, None, {}, {}
    weeks = [collect.read_json(os.path.join(data, "weeks", w + ".json")) for w in sorted(idx["weeks"])]
    last = weeks[-1]
    major = lambda w: str(w.get("methodology_version", "")).split(".")[0]
    weeks = [w for w in weeks if major(w) == major(last)]
    entities, questions = {}, {}
    for w in weeks:
        for slug, q in w["questions"].items():
            item = questions.setdefault(slug, {"ids": set()})
            item["text"] = q["text"]
            for p in q["places"]:
                item["ids"].add(p["entity_id"])
                ent = entities.setdefault(p["entity_id"], {"questions": set()})
                ent.update(name=p["name"], slug=p["slug"], week=w["week_start"])
                ent["questions"].add(slug)
    last = dict(last, answers={k: sum(w["answers"][k] for w in weeks) for k in ("ok", "with_word")},
                first=weeks[0]["week_start"])
    return idx, last, entities, questions


def places_of(records, entities):
    """-> ({id: place} shown on screens, number of names no person has sorted yet)."""
    places, unsorted = {}, 0
    for key, ent in entities.items():
        p = join.judge(records, key, ent["name"])
        if p is None:
            unsorted += 1
        elif p["state"] != "other":
            places[key] = dict(p, id=key, name=ent["name"], slug=ent["slug"], dir=safe(ent["slug"]),
                               week=ent["week"], questions=ent["questions"])
    return places, unsorted


def counts(places, answers):
    concrete = {p["same"]: p["state"] for p in places.values() if p["state"] != "area"}  # names of one place count once
    return {"places": len(concrete), "door": sum(s == "door" for s in concrete.values()),
            "ok": answers["ok"], "with_word": answers["with_word"]}


def kinds(places, cfg):
    """[(kind, counts)] by the kind of question a place came up in, highest share of door records first."""
    by = {}
    for q in cfg.get("questions", []):
        if q.get("kind"):
            by.setdefault(q["kind"], set()).add(q["slug"])
    none = {"ok": 0, "with_word": 0}
    out = [(k, counts({i: p for i, p in places.items() if p["questions"] & slugs}, none)) for k, slugs in by.items()]
    return sorted((x for x in out if x[1]["places"]), key=lambda x: -x[1]["door"] / x[1]["places"])


def no_phone(places):
    """Places to ask about (no door record) for which no name carries a phone number."""
    seen = {}
    for p in places.values():
        if p["state"] not in ("area", "door"):
            seen[p["same"]] = seen.get(p["same"], False) or bool(p["phone"])
    return sum(not v for v in seen.values())


def has(p, item):
    return any(r[item] == "Y" for r in p["rows"])


def noted(p):
    what = ", ".join(w for k, w in (("toilet", "화장실"), ("parking", "주차장")) if has(p, k))
    return f"{what} 기록 있음" if what else "화장실, 주차장은 있다는 기록 없음"


def findings(c, show):
    """Only what config "show_findings" names (set by hand after the first-day experiment), within design section 4."""
    out = []
    if "a" in show and c["ok"] and c["with_word"] / c["ok"] < 0.2:
        out.append(f"여행지를 권한 AI 답 {c['ok']}편 가운데 턱, 계단, 휠체어를 말한 답은 {c['with_word']}편입니다")
    if "b" in show and c["places"] >= 100:
        out.append(f"AI가 권한 여행지 {c['places']}곳 가운데 장애인용 출입문 기록이 있는 곳은 {c['door']}곳, "
                   f"나머지 {c['places'] - c['door']}곳은 물어봐야 합니다")
    return out


class Builder:
    def __init__(self, out, cfg, data, preview, records=None):
        self.out, self.cfg = out, cfg
        self.records = records or join.Records.load()
        self.idx, self.week, entities, self.questions = merged(data)
        source = self.week["source"] if self.week else "live"
        if source != "live" and not preview:
            raise SystemExit(f"data/ holds a week that is not measured (source={source}); nothing built")
        self.band = BANDS.get(source, BANDS["fixture"]) if preview and source != "live" else ""
        self.places, self.unsorted = places_of(self.records, entities)
        url = cfg["site_url"]
        parts = urllib.parse.urlsplit("" if url.startswith("<") else url)
        self.origin = f"{parts.scheme}://{parts.netloc}" if parts.netloc else ""  # href() already carries the path
        self.root = parts.path.rstrip("/") + "/"
        self.urls = []
        self.areas = {}
        for p in self.places.values():
            if p["state"] != "area":
                self.areas.setdefault(p["sido"] or "other", []).append(p)
        with open(os.path.join(ROOT, "templates", "base.html"), encoding="utf8") as f:
            self.base = string.Template(f.read())

    def href(self, path=""):
        return self.root + "/".join(quote(x) for x in path.split("/"))

    def card(self, path):
        """Share picture drawn by pipeline.cards, else the common one."""
        name = path.strip("/").replace("/", "-")
        source = os.path.join(os.path.dirname(self.out), "cards", name + ".png")
        if name.startswith(("area-", "place-")) and os.path.exists(source):
            os.makedirs(os.path.join(self.out, "cards"), exist_ok=True)
            shutil.copy(source, os.path.join(self.out, "cards", name + ".png"))
            return "cards/" + name + ".png"
        return "og.png"

    def footer(self, source):
        week = f" · 측정 주: {label(self.week['week_start'])}" if self.week else ""
        links = "".join(f' · <a href="{e(x["url"])}">{e(x["text"])}</a>' for x in self.cfg.get("links", []))
        return (f'<p><a href="{e(source)}">출처: GenRank.com</a>{week} · 공공 기록: 한국문화정보원, '
                f'한국관광공사(공공데이터포털) · <a href="{self.href("how/")}">세는 법</a>{links}</p><p>{NOTE}</p>')

    def page(self, path, title, description, main, source=GENRANK, index=True, file=None):
        head = [f'<meta property="og:title" content="{e(title)}">',
                f'<meta property="og:description" content="{e(description)}">',
                f'<meta property="og:image" content="{e(self.origin + self.href(self.card(path)))}">']
        if not index:
            head.append('<meta name="robots" content="noindex">')
        elif file is None:
            head.append(f'<link rel="canonical" href="{e(self.origin + self.href(path))}">')
            self.urls.append(self.origin + self.href(path))
        if path == "":
            head += [f'<meta name="{e(k)}" content="{e(v)}">' for k, v in self.cfg.get("verify", {}).items() if v]
        target = os.path.join(self.out, file or os.path.join(path, "index.html"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        late = ""
        run = self.idx.get("last_run")
        if self.week and run and run["result"] != "ok":
            late = f'<p>이번 주 목록은 아직 없습니다. {label(self.week["week_start"])} 목록입니다</p>'
        stale = ""
        if self.week and self.week.get("stale_since"):
            stale = f'<p>GenRank.com이 {e(self.week["stale_since"][:10])}에 계산해 둔 응답입니다</p>'
        with open(target, "w", encoding="utf8") as f:
            f.write(self.base.substitute(
                title=e(title), description=e(description), head="\n".join(head), root=e(self.root), name=NAME,
                band=f'<p class="band">{e(self.band)}</p>' if self.band else "",
                main=main + late + stale, footer=self.footer(source)))

    def origin_line(self, source):
        return (f'<p class="source"><a href="{e(source)}">출처: GenRank.com</a> · '
                f'{span(self.week["first"], self.week["week_start"])}</p>')

    def row(self, p, dated=False):
        """dated: the heading above already says when the door records were written."""
        button = (f'<button type="button" class="add" data-id="{e(p["id"])}" hidden>내 여행에 넣기</button>'
                  if p["above"] else f'<a class="ask" href="{self.href("place/" + p["dir"] + "/")}#ask">물어보기</a>')
        week = label(p["week"])
        return (f'<li data-id="{e(p["id"])}" data-name="{e(p["name"])}" data-above="{int(p["above"])}">'
                f'<a class="place" href="{self.href("place/" + p["dir"] + "/")}">{e(p["name"])}</a>'
                f'<span class="state">{e(". ".join(filter(None, (join.closed_note(p["rows"]), noted(p)))) if dated else p["sentence"])}'
                f'<a href="{GENRANK}/e/{quote(p["slug"])}" aria-label="{e(p["name"])}, {week} 측정, GenRank.com에서 보기">'
                f'{week} GenRank.com</a></span>{button}</li>')

    def folded(self, cls, rows):
        more = (f'<details class="more"><summary>나머지 {len(rows) - 3}곳 보기</summary>'
                f'<ul class="list">{"".join(rows[3:])}</ul></details>' if len(rows) > 3 else "")
        return f'<ul class="list {cls}">{"".join(rows[:3])}</ul>{more}'

    def split(self, places):
        """The list on both sides of the threshold line."""
        places = sorted(places, key=lambda p: p["name"])
        up = sorted((p for p in places if p["above"]), key=lambda p: not (has(p, "toilet") and has(p, "parking")))
        days = {r["date"] for p in up for r in p["rows"] if r["door"] == "Y"}
        said, dated = DOOR, len(days) == 1
        if dated:
            d = datetime.date.fromisoformat(min(days))
            said = f"출입문 기록은 모두 {d.year}년 {d.month}월 {d.day}일 것입니다. {DOOR}"
        above = self.folded("above", [self.row(p, dated) for p in up])
        below = self.folded("below", [self.row(p) for p in places if not p["above"]])
        return (f'<div class="split"><h2>출입문 기록이 있거나 전화로 확인한 곳</h2>'
                f'<p>{said}</p>{above}'
                f'<div class="step" role="separator" aria-label="문턱"></div>'
                f'<h2>전화로 물어볼 곳</h2>{below}'
                f'<div class="hard-box" hidden><h2>들어가기 어려운 곳</h2><ul class="list hard"></ul></div></div>')

    def buttons(self):
        order = [s for s in SIDOS if s in self.areas] + ["other"] * ("other" in self.areas)
        return '<nav class="areas">' + "".join(
            f'<a href="{self.href("area/" + s + "/")}">{"지역을 정하지 못한 곳" if s == "other" else s}</a>'
            for s in order) + "</nav>"

    def direct_form(self):
        options = "".join(f"<option>{s}</option>" for s in SIDOS)
        title = "목록에 없는 곳 직접 적기" if self.week else "AI에게 받은 여행지 이름 적기"
        return (f'<section class="direct"><h2>{title}</h2>'
                '<p>같은 이름이 공공 기록에 있으면 출입문 기록과 전화번호를 찾아 옵니다</p>'
                '<noscript><p>답을 적으려면 자바스크립트가 필요합니다</p></noscript>'
                f'<form id="direct" hidden><label>시도<select name="sido" required><option value="">고르기</option>{options}'
                '</select></label><label>이름<input name="name" maxlength="30" list="names" autocomplete="off" required>'
                '</label><datalist id="names"></datalist>'
                '<button>내 여행에 넣기</button><p class="msg" role="status"></p></form></section>')

    def kinds_section(self, c):
        show, out = self.cfg.get("show_findings", []), ""
        if "c" in show and c["places"] >= 100:
            rows = "".join(
                f'<li>{e(k)} · {n["places"]}곳 가운데 {n["door"]}곳<span class="bar" aria-hidden="true">'
                f'<i style="width:{100 * n["door"] / n["places"]:.0f}%"></i></span></li>'
                for k, n in kinds(self.places, self.cfg))
            if rows:
                out = f"<h2>여행지 종류별 출입문 기록</h2><ul>{rows}</ul><p>여러 질문에 나온 곳은 종류마다 집계했습니다.</p>"
        bare = no_phone(self.places)
        if "d" in show and bare:
            out += (f"<p>물어봐야 할 {c['places'] - c['door']}곳 가운데 {bare}곳은 공공 기록에 전화번호도 없습니다. "
                    "이런 곳에는 관광안내 1330 단추와 지도 검색을 붙였습니다.</p>")
        return f'<section class="kinds">{out}<p><a href="{self.href("how/")}">세는 법</a></p></section>' if out else ""

    def home(self):
        body = [f"<h1>{NAME}</h1><p>{LEAD}</p>"]
        if self.week:
            body.append(self.buttons())
            c = counts(self.places, self.week["answers"])
            said = findings(c, self.cfg.get("show_findings", []))
            if said:
                body.append("".join(f"<p>{s}</p>" for s in said) + self.scope())
            ranked = sorted((s for s in self.areas if s != "other"), key=lambda s: (-len(self.areas[s]), SIDOS.index(s)))
            if ranked:
                body.append(f"<section><h2 class=\"area-name\">{ranked[0]}</h2>{self.origin_line(GENRANK)}"
                            f"{self.split(self.areas[ranked[0]])}</section>")
            body.append(self.kinds_section(c))
        body.append(self.direct_form())
        if not self.week:
            body.append(f"<p>{PREKEY}</p>")
        self.page("", NAME, LEAD, "".join(body))

    def scope(self):
        return f"<p>{e(self.cfg['scope'])}</p>" if self.cfg.get("scope") else ""

    def areas_pages(self):
        for sido, places in self.areas.items():
            title = ("지역을 정하지 못한 곳" if sido == "other"
                     else f"{sido}에서 AI가 권한 여행지와 휠체어 접근 기록")
            above = sum(p["above"] for p in places)
            names = {s for p in places for s in p["questions"]}
            said = sorted(p["name"] for p in self.places.values() if p["state"] == "area" and p["questions"] & names)
            tail = f"<p>지역 이름만 말한 답: {e(', '.join(said))}</p>" if said else ""
            self.page(f"area/{sido}/", f"{title} | {NAME}",
                      f"{title}. 출입문 기록이 있는 곳 {above}곳, 전화로 물어볼 곳 {len(places) - above}곳",
                      f"<h1>{title}</h1>{self.buttons()}{self.origin_line(GENRANK)}{self.split(places)}{tail}")

    def question_pages(self):
        for slug, q in self.questions.items():
            here = [self.places[i] for i in q["ids"] if i in self.places]
            link = f"{GENRANK}/q/{quote(slug)}"
            said = sorted(p["name"] for p in here if p["state"] == "area")
            tail = f"<p>지역 이름만 말한 답: {e(', '.join(said))}</p>" if said else ""
            self.page(f"when/{safe(slug)}/", f"{q['text']} 휠체어 접근 기록 | {NAME}", f"「{q['text']}」에 AI가 권한 곳과 휠체어 접근 기록",
                      f"<h1>{e(q['text'])}</h1>{self.origin_line(link)}"
                      f"{self.split([p for p in here if p['state'] != 'area'])}{tail}", source=link)

    def items(self, p):
        out = []
        for r in p["rows"]:
            if r["id"].startswith("o"):
                out.append(f"<h3>{e(r['name'])}</h3><p>열린관광지 목록(15105717) · {e(r['address'])}</p>")
                continue
            lines = "".join(f"<li><b>{col}</b> {'있음' if r[k] == 'Y' else '있다는 기록 없음'}"
                            f"<small>{e(r['date'])} 기록</small></li>" for k, col in join.ITEMS)
            shut = f'<p><a href="{e(r["closed_url"])}">{e(r["closed"])}</a></p>' if r.get("closed") else ""
            out.append(f"<h3>{e(r['name'] + ' ' + r['branch']).strip()}</h3>{shut}<ul class=\"items\">{lines}</ul>"
                       f"<p>{e(r['address'])}</p>")
        if p["rows"]:
            used = {r["id"].startswith("o") for r in p["rows"]}
            out.append("".join(f'<p><a href="{DATASETS[o]}">원본 자료 {DATASETS[o].split("/")[4]}</a></p>' for o in used))
        if p["source_url"]:
            out.append(f'<p><a href="{e(p["source_url"])}">번호를 확인한 공식 페이지</a></p>')
        return "".join(out)

    def place_pages(self):
        for p in self.places.values():
            link = f"{GENRANK}/e/{quote(p['slug'])}"
            qs = "".join(f'<li><a href="{self.href("when/" + safe(s) + "/")}">{e(self.questions[s]["text"])}</a> · '
                         f'<a href="{GENRANK}/q/{quote(s)}">GenRank.com에서 보기</a></li>'
                         for s in sorted(p["questions"]))
            main = [f"<h1>{e(p['name'])}</h1><p class=\"now\">{e(p['sentence'])}</p>"]
            if p["above"]:
                main.append(f"<p>{DOOR}</p>")
            if p["state"] != "area":
                main.append(f'<section id="ask" data-id="{e(p["id"])}"><noscript>'
                            '<p>답을 적으려면 자바스크립트가 필요합니다</p></noscript></section>')
            main.append(self.items(p))
            main.append(f'<h2>이 이름이 나온 질문</h2><ul class="links">{qs}</ul>'
                        f'<p><a href="{link}">GenRank.com에서 보기</a> · 마지막으로 나온 측정 주: {label(p["week"])}</p>')
            dates = sorted({r["date"] for r in p["rows"] if r["date"]})
            when = f" 공공 기록 {dates[-1]}." if dates and dates[-1] not in p["sentence"] else ""
            self.page(f"place/{p['dir']}/", f"{p['name']} 휠체어로 들어갈 수 있나요 | {NAME}",
                      f"{p['name']}: {p['sentence']}.{when}", "".join(main), source=link)

    def recorded(self):
        rows = [r for r in self.records.rows.values() if not r["id"].startswith("o")]
        door = sum(r["door"] == "Y" for r in rows)
        full = sum(r["door"] == r["toilet"] == r["parking"] == "Y" for r in rows)
        return (f"첫 자료에 적힌 {len(rows):,}곳 가운데 장애인용 출입문이 있다고 적힌 곳은 {door:,}곳, "
                f"출입문과 화장실, 주차장이 모두 있다고 적힌 곳은 {full:,}곳입니다.")

    def how(self):
        if self.week:
            c = counts(self.places, self.week["answers"])
            measured = self.scope() + (f"<p>측정 주: {span(self.week['first'], self.week['week_start'])}. "
                        f"분류 전 이름 {self.unsorted}개는 화면에 내지 않습니다.</p>"
                        f"<p>낱말이 든 답 {c['with_word']}편 / 답을 받은(ok) 답 {c['ok']}편. "
                        f"출입문 기록이 있는 장소 {c['door']}곳 / 겹침 없이 센 구체적 장소 {c['places']}곳.</p>")
        else:
            measured = f"<p>{PREKEY}</p>"
        if self.cfg.get("hand_check"):
            measured += f"<p>확인 결과: {e(self.cfg['hand_check'])}</p>"
        words = ", ".join(f"「{e(w)}」" for w in self.cfg.get("word_ignore", []))
        ignored = f" 뜻이 다른 {words}은 뺍니다." if words else ""
        main = f"""<h1>세는 법</h1>
<h2>이름 맞춤</h2>
<p>GenRank.com이 주는 이름에는 지역이 없어 전국에서 이름만으로 맞춥니다.</p>
<ol><li>양쪽 이름에서 괄호 안, 공백, 기호를 뗍니다.</li><li>같은 이름이면 맞습니다. 「해변」과 「해수욕장」만 같은 말로 봅니다.</li>
<li>기록 이름이 「시군구 또는 시도 약칭 + 이름」이면 맞습니다. 떼고 남은 글자가 2자 미만이면 맞추지 않습니다.</li>
<li>맞은 곳이 서로 2 km 넘게 떨어져 있으면 맞추지 않습니다.</li><li>비슷한 이름은 맞춘 것으로 세지 않습니다. Claude Code로 적어 고정한 표가 규칙보다 앞섭니다.</li></ol>
<h2>세는 대상</h2>
<p>미리 정해 둔 국내 여행지 질문에 대한 AI 답 가운데 응답을 받은 것을, {label(self.cfg["first_week"])}부터 셉니다.
낱말은 턱, 문턱, 계단, 경사로, 휠체어, 엘리베이터, 장애인 화장실입니다.{ignored}</p>
{measured}
<p>목록 위쪽은 화장실과 주차장 기록까지 있는 곳부터, 아래쪽은 이름순으로 놓습니다.</p>
<h2>자료</h2>
<p><a href="{DATASETS[0]}">전국 배리어프리 문화예술관광지(한국문화정보원, 15111386)</a>: 최종작성일 2022-11-25. 숙소와 음식점은 없습니다.<br>
<a href="{DATASETS[1]}">열린관광지 목록(한국관광공사, 15105717)</a>: 문, 화장실, 주차 항목이 없습니다.<br>
두 자료 모두 공공데이터포털, 이용허락범위 제한 없음.</p>
<p>{self.recorded()}</p>
<p>{TOUR100}</p>
<p>이름을 직접 적으면 고른 시도 안에서 같은 규칙으로 찾습니다. 그렇게 넣은 곳은 AI가 권한 곳으로 세지 않습니다.</p>
<p>원본의 「N」은 조사하지 않은 것일 수 있어 「있다는 기록 없음」으로 적습니다.</p>"""
        self.page("how/", f"세는 법 | {NAME}", "이름을 공공 기록과 맞추는 규칙과 세는 방법", main)

    def trip(self):
        main = ('<h1>내 여행</h1><noscript><p>답을 적으려면 자바스크립트가 필요합니다</p></noscript>'
                f'<div id="trip" data-door="{DOOR}"></div><div id="empty" hidden><p>아직 넣은 곳이 없습니다</p>'
                f'{self.buttons()}</div>{self.direct_form()}')
        self.page("trip/", f"내 여행 | {NAME}", "전화로 확인한 여행지와 아직 못 물어본 곳", main, index=False)

    def places_json(self):
        named = {join.norm(p["name"]): key for key, p in self.places.items()}
        out = {}
        for key, p in self.places.items():
            alts = [{"name": a["row"]["name"], "km": a["km"], "phone": a["row"]["phone"],
                     "date": a["row"]["date"], "id": named.get(join.norm(a["row"]["name"]), ""),
                     "ai": join.norm(a["row"]["name"]) in named}
                    for a in (join.alternatives(self.records, p) if p["state"] != "area" else [])]
            out[key] = {"name": p["name"], "sido": "" if p["state"] == "area" else p["sido"], "above": p["above"], "sentence": p["sentence"],
                        "gu": p["sigungu"], "phone": p["phone"], "date": p["phone_date"], "slug": p["dir"], "alt": alts}
        with open(os.path.join(self.out, "places.json"), "w", encoding="utf8") as f:
            json.dump(out, f, ensure_ascii=False)

    def records_json(self):
        """records/<sido>.json: what a name typed by the visitor answers to. Public records only, no GenRank value."""
        named = {join.norm(p["name"]) for p in self.places.values()}
        os.makedirs(os.path.join(self.out, "records"))
        by = {}
        for r in self.records.rows.values():
            by.setdefault(join.short_sido(r["sido"]), []).append(r)
        for sido in SIDOS:
            names, places = join.lookup(by.get(sido, []))
            near = {}
            for p in places:
                for a in p["alt"]:
                    r = a["row"]
                    # before the first measured week nobody can say whether an AI named it
                    near[r["id"]] = [r["name"], r["phone"], r["date"], join.norm(r["name"]) in named if self.week else None]
            out = {"names": names, "near": near, "places": [
                [p["name"], p["sentence"], int(p["above"]), p["phone"], p["phone_date"], p["address"],
                 [[a["row"]["id"], a["km"]] for a in p["alt"]]] for p in places]}
            self.write(os.path.join("records", sido + ".json"), json.dumps(out, ensure_ascii=False, separators=(",", ":")))

    def build(self):
        shutil.rmtree(self.out, ignore_errors=True)
        os.makedirs(self.out)
        for name in os.listdir(os.path.join(ROOT, "static")):
            shutil.copy(os.path.join(ROOT, "static", name), self.out)
        self.home()
        if self.week:
            self.areas_pages()
            self.question_pages()
            self.place_pages()
        self.how()
        self.trip()
        self.page("404/", f"없는 주소 | {NAME}", "없는 주소입니다",
                  f"<h1>없는 주소입니다</h1>{self.buttons()}", index=False, file="404.html")
        self.places_json()
        self.records_json()
        self.write("robots.txt", "User-agent: *\nAllow: /\n" +
                   (f"Sitemap: {self.origin}{self.root}sitemap.xml\n" if self.origin else ""))
        self.write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n'
                   '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
                   "".join(f"<url><loc>{e(u)}</loc></url>\n" for u in self.urls) + "</urlset>\n")
        key = self.cfg.get("indexnow_key")
        if key and key.isalnum():
            self.write(key + ".txt", key)

    def write(self, name, text):
        with open(os.path.join(self.out, name), "w", encoding="utf8") as f:
            f.write(text)


def build(data, out, cfg, preview=False, records=None):
    b = Builder(out, cfg, data, preview, records)
    b.build()
    return b


def main(argv=None):
    if (sys.argv[1:] if argv is None else argv):
        raise SystemExit(__doc__)
    b = build(os.path.join(ROOT, "data"), os.path.join(ROOT, "public"),
              collect.read_json(os.path.join(ROOT, "config.json")))
    print(f"public/: {len(b.urls)} addresses, {len(b.places)} places")


if __name__ == "__main__":
    main()
