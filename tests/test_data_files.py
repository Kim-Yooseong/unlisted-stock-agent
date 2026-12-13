"""데이터 CSV 형식 검사 (12/14: 지표 칸의 쉼표 때문에 시장 현황 표가 깨진 문제 재발 방지)"""
import csv
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def test_every_csv_row_has_same_column_count():
    for path in list(DATA.glob("*.csv")) + list((DATA / "eval").glob("*.csv")):
        rows = list(csv.reader(open(path, encoding="utf-8")))
        widths = {len(r) for r in rows if r}
        assert len(widths) == 1, f"{path.name}: 줄마다 칸 수가 달라요 {widths}"


def test_market_rank_is_number():
    for r in csv.DictReader(open(DATA / "market_manual.csv", encoding="utf-8")):
        assert r["순위"].isdigit(), r
