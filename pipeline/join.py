"""A place name -> the rows of the public records -> one state. Pure functions; nothing here calls out.

GenRank gives a name without a region, so names are compared nationwide. No similarity score: a similar name is only
a candidate for a person to look at, never a match.
"""
import csv
import math
import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAR_KM = 2
SHORT = {"충청남도": "충남", "충청북도": "충북", "전라남도": "전남", "전라북도": "전북", "경상남도": "경남", "경상북도": "경북"}
ITEMS = (("door", "장애인용 출입문"), ("toilet", "장애인 화장실"), ("parking", "장애인 전용 주차장"),
         ("rental", "휠체어 대여"))
FIXED = {"area": "지역 이름만 말한 답입니다. 갈 곳을 더 정해야 합니다",
         "ambiguous": "같은 이름이 여러 곳이라 어느 곳인지 정하지 못했습니다",
         "conflict": "기록끼리 서로 다릅니다",
         "blank": "이름은 있지만 출입문, 화장실, 주차장이 있다는 기록이 없습니다",
         "opened": "열린관광지로 지정된 곳입니다. 출입문 항목은 목록에 없습니다",
         "none": "공공 기록에서 찾지 못했습니다"}


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def norm(text):
    text = unicodedata.normalize("NFC", text or "")
    return re.sub(r"[^0-9a-z가-힣]", "", re.sub(r"\([^)]*\)", "", text).lower())


def alias(name):
    out = {name}
    if name.endswith("해수욕장"):
        out.add(name[:-4] + "해변")
    if name.endswith("해변"):
        out.add(name[:-2] + "해수욕장")
    return out


def short_sido(sido):
    return SHORT.get(sido, sido[:2])


def row_forms(row):
    """The names a record answers to: its own, with the branch, and without a leading region."""
    base = norm(row["name"])
    forms = alias(base) | {norm(row["name"] + row["branch"])}
    gu = norm(row["sigungu"])
    for prefix in (gu, re.sub(r"[시군구]$", "", gu), norm(short_sido(row["sido"]))):
        if len(prefix) >= 2 and base.startswith(prefix) and len(base) - len(prefix) >= 2:
            forms |= alias(base[len(prefix):])
    return forms - {""}


class Records:
    def __init__(self, rows, hand=()):
        self.rows = {r["id"]: r for r in rows}
        self.index, self.near = {}, {}
        for r in rows:
            self.near.setdefault((short_sido(r["sido"]), r["sigungu"]), []).append(r)
            for form in row_forms(r):
                self.index.setdefault(form, []).append(r)
        self.hand = {h["entity_id"] or h["name"]: h for h in hand}

    @classmethod
    def load(cls, data=None):
        data = data or os.path.join(ROOT, "data")
        hand, closed = os.path.join(data, "places.csv"), os.path.join(data, "closed.csv")
        rows = read_csv(os.path.join(data, "register.csv"))
        shut = {c["register_id"]: c for c in read_csv(closed)} if os.path.exists(closed) else {}
        for r in rows:  # kept on the row, so lookup() and alternatives() see it too
            if r["id"] in shut:
                r["closed"], r["closed_url"] = shut[r["id"]]["note"], shut[r["id"]]["source_url"]
        return cls(rows, read_csv(hand) if os.path.exists(hand) else ())

    def find(self, name):
        """Rows of the same name. The wider list (15105717) counts only where the main one has nothing."""
        found = {r["id"]: r for form in alias(norm(name)) for r in self.index.get(form, [])}
        main = [r for r in found.values() if not r["id"].startswith("o")]
        return main or list(found.values())

    def similar(self, name, limit=5):
        """Candidates for the log only."""
        n = norm(name)
        if len(n) < 3:
            return []
        return sorted({r["name"] for f, rows in self.index.items() if n in f or (len(f) > 2 and f in n)
                       for r in rows})[:limit]


def km(a, b):
    try:
        return math.hypot((float(a["lat"]) - float(b["lat"])) * 111, (float(a["lon"]) - float(b["lon"])) * 88)
    except ValueError:  # no coordinates (15105717)
        return None


def apart(rows):
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            d = km(a, b)
            if d is None:
                if (a["sido"], a["sigungu"]) != (b["sido"], b["sigungu"]):
                    return True
            elif d > FAR_KM:
                return True
    return False


def state_of(rows):
    if not rows:
        return "none"
    if all(r["id"].startswith("o") for r in rows):
        return "opened"
    if len({r["door"] for r in rows}) > 1:
        return "conflict"
    if rows[0]["door"] == "Y":
        return "door"
    return "partial" if any(r["toilet"] == "Y" or r["parking"] == "Y" for r in rows) else "blank"


def closed_note(rows):
    """Said only when every record of the place is closed."""
    return rows[0]["closed"] if rows and all(r.get("closed") for r in rows) else ""


def sentence(state, rows):
    note = closed_note(rows)
    return (f"{note}. " if note else "") + recorded(state, rows)


def recorded(state, rows):
    if state == "door":
        return f"장애인용 출입문 있음 ({max(r['date'] for r in rows)} 기록)"
    if state == "partial":
        what = [w for k, w in (("toilet", "화장실"), ("parking", "주차장")) if any(r[k] == "Y" for r in rows)]
        return f"출입문 기록은 없고 {'·'.join(what)} 기록만 있습니다"
    return FIXED[state]


def judge(records, entity_id, name):
    """-> a place dict, or None for a name no rule matches and no person has sorted (it stays off the screens)."""
    hand = records.hand.get(entity_id) or records.hand.get(name) or {}
    kind = hand.get("kind") or "place"
    if kind == "other":
        return {"state": "other"}
    ids = [i for i in re.split(r"[;\s]+", hand.get("register_ids") or "") if i]
    rows = [records.rows[i] for i in ids if i != "-"] if ids else records.find(name)  # "-": looked up, no record
    if not rows and not hand:
        return None
    if kind == "area":
        state, rows = "area", []
    elif not ids and apart(rows):
        state, rows = "ambiguous", []
    else:
        state = state_of(rows)
    first = rows[0] if rows else {}
    sido = hand.get("sido") or first.get("sido", "")
    own_phone = hand.get("phone") or ""
    dated = next((r for r in rows if r["phone"]), {})
    return {"state": state, "sentence": sentence(state, rows), "rows": rows, "above": state == "door",
            "sido": short_sido(sido) if sido else "", "sigungu": hand.get("sigungu") or first.get("sigungu", ""),
            "phone": own_phone or dated.get("phone", ""), "phone_date": "" if own_phone else dated.get("date", ""),
            "source_url": hand.get("source_url") or "",
            "same": tuple(sorted(r["id"] for r in rows)) or min(alias(norm(hand.get("name") or name)))}  # one place, one key


def lookup(rows):
    """Records of one city or province -> what a typed name answers to there. The same rules as judge(), worked out
    beforehand, so the browser only normalises the name and looks it up."""
    records, names, places, seen = Records(rows), {}, [], {}
    for form in sorted(records.index):
        found = records.find(form)
        key = tuple(sorted(r["id"] for r in found))
        if key not in seen:
            p = judge(records, "", form)
            seen[key] = len(places)
            places.append(dict(p, name=" ".join(filter(None, (found[0]["name"], p["state"] != "ambiguous" and found[0]["branch"]))),
                               address=(p["rows"][0]["address"] or f"{p['sido']} {p['sigungu']}") if p["rows"] else "",
                               alt=alternatives(records, p)))
        names[form] = seen[key]
    return names, places


def alternatives(records, place, limit=3):
    """Same city or district, not known to be closed, all three recorded, same category first, then straight-line distance."""
    if not place.get("sigungu"):
        return []
    mine = place["rows"][0] if place["rows"] else {}
    own = {r["id"] for r in place["rows"]}
    out = []
    for r in records.near.get((place["sido"], place["sigungu"]), ()):
        if r["id"] in own or r.get("closed") or not r["door"] == r["toilet"] == r["parking"] == "Y":
            continue
        d = km(mine, r) if mine else None
        out.append((r["cat2"] != mine.get("cat2"), d is None, d or 0, r["name"], r, d))
    seen, picked = {norm(mine.get("name", ""))}, []
    for *_, r, d in sorted(out, key=lambda x: x[:4]):
        if norm(r["name"]) not in seen:
            seen.add(norm(r["name"]))
            picked.append({"row": r, "km": None if d is None else round(d, 1)})
    return picked[:limit]
