"""Cut the two public data files down to the columns the site uses -> data/register.csv

usage: python3 tools/register.py 15111386.csv 15105717.csv
Row ids are the data row numbers of the originals ("o" in front for 15105717). Prints both sha256 sums for the README.
"""
import csv
import hashlib
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COLS = ("id", "name", "branch", "cat2", "cat3", "sido", "sigungu", "lat", "lon", "address", "phone",
        "door", "toilet", "parking", "rental", "date")
FROM = ("시설명", "분점명", "카테고리2", "카테고리3", "시도 명칭", "시군구 명칭", "위도", "경도", "도로명주소", "전화번호",
        "장애인용 출입문", "장애인 화장실 유무", "장애인 전용 주차장 여부", "휠체어 대여 가능 여부", "최종작성일")


def read(path):
    with open(path, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949")
    return list(csv.DictReader(io.StringIO(text))), hashlib.sha256(raw).hexdigest()


def phone(text):
    m = re.search(r"\d{2,4}(?:-\d{3,4}){1,2}", text or "")
    return m[0] if m else ""


def rows(main, opened):
    for i, r in enumerate(main, 1):
        row = dict(zip(COLS, [str(i)] + [r[k].strip() for k in FROM]))
        row["phone"] = phone(row["phone"])
        yield row
    for i, r in enumerate(opened, 1):
        parts = r["주소"].split()
        yield dict(dict.fromkeys(COLS, ""), id=f"o{i}", name=r["관광지명"].strip(), sido=parts[0] if parts else "",
                   sigungu=parts[1] if len(parts) > 1 else "", address=r["주소"].strip(), phone=phone(r["연락처"]))


def main(argv):
    if len(argv) != 2 or argv[0].startswith("-"):
        sys.exit(__doc__)
    (a, sum_a), (b, sum_b) = read(argv[0]), read(argv[1])
    with open(os.path.join(ROOT, "data", "register.csv"), "w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows(a, b))
    print(f"15111386 {len(a)} rows sha256={sum_a}\n15105717 {len(b)} rows sha256={sum_b}")


if __name__ == "__main__":
    main(sys.argv[1:])
