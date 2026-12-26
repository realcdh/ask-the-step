"""Count the stored live weeks, for texts that quote them (never typed by hand).

usage: python3 -m pipeline.facts
"""
import os

from pipeline import collect, join, site


def main():
    _, week, entities, _ = site.merged(os.path.join(join.ROOT, "data"))
    if not week:
        raise SystemExit("아직 측정한 판이 없습니다")
    if week["source"] != "live":
        raise SystemExit("live 자료가 아닙니다")
    places, unsorted = site.places_of(join.Records.load(), entities)
    c = site.counts(places, week["answers"])
    print(f"{site.label(week['first'])} ~ {site.label(week['week_start'])}")
    print(f"답(ok) {c['ok']}편, 낱말 든 답 {c['with_word']}편")
    print(f"구체적 장소 {c['places']}곳, 출입문 기록 {c['door']}곳, 분류 전 이름 {unsorted}개")
    for kind, n in site.kinds(places, collect.read_json(os.path.join(join.ROOT, "config.json"))):
        print(f"{kind}: {n['places']}곳 가운데 {n['door']}곳")
    print(f"물어봐야 할 {c['places'] - c['door']}곳 가운데 전화번호 없는 곳 {site.no_phone(places)}곳")


if __name__ == "__main__":
    main()
