"""
수동 데이터(출처·확인일·형식 검사) 테스트
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import manual_data as md  # noqa: E402

TODAY = date(2026, 12, 2)
HEADER = ",".join(md.COLUMNS)


def test_freshness_levels():
    assert md.freshness("2026-11-29", TODAY)["level"] == "fresh"    # 3일
    assert md.freshness("2026-11-20", TODAY)["level"] == "check"    # 12일
    assert md.freshness("2026-07-24", TODAY)["level"] == "stale"    # 131일
    assert "131일" in md.freshness("2026-07-24", TODAY)["label"]
    assert md.freshness("", TODAY)["level"] == "unknown"


def test_validate_good_and_bad_rows():
    text = "\n".join([
        HEADER,
        "서울거래 비상장,1,컬리,거래대금,\"1,250\",만원,서울거래 비상장 앱,,2026-12-01,직접 확인",  # 통과 (쉼표 숫자)
        "업비트,2,두나무,기준가,abc,원,앱,,2026-13-01,눈대중",                                    # 여러 오류
        "K-OTC,3,아리바이오,거래대금,10,억원,K-OTC,www.k-otc.or.kr,2027-01-01,직접 확인",         # URL·미래 날짜
        "K-OTC,4,짧은줄",                                                                       # 칸 수 오류
    ])
    ok, errors = md.validate_text(text, TODAY)
    assert len(ok) == 1 and ok[0]["값"] == "1250"
    assert len(errors) == 3
    assert "플랫폼은" in errors[0] and "값은 숫자" in errors[0] and "YYYY-MM-DD" in errors[0] and "확인방법" in errors[0]
    assert "미래 날짜" in errors[1] and "출처URL" in errors[1]
    assert "칸이" in errors[2]


def test_validate_header_and_empty():
    assert md.validate_text("", TODAY)[1] == ["입력된 내용이 없어요."]
    assert "머리글" in md.validate_text("a,b,c\n1,2,3", TODAY)[1][0]


def test_merge_replaces_same_rank():
    base = [{"플랫폼": "K-OTC", "순위": "1", "기업": "A"}, {"플랫폼": "Npay 비상장", "순위": "1", "기업": "B"}]
    new = [{"플랫폼": "K-OTC", "순위": "1", "기업": "C"}]
    merged = md.merge(base, new)
    assert [(r["플랫폼"], r["기업"]) for r in merged] == [("K-OTC", "C"), ("Npay 비상장", "B")]


def test_round_trip_and_format():
    rows = [{k: "" for k in md.COLUMNS} | {"플랫폼": "K-OTC", "순위": "1", "기업": "A", "값": "456.7",
                                          "확인일": "2026-12-01", "확인방법": "직접 확인", "출처": "K-OTC"}]
    ok, errors = md.validate_text(md.to_csv(rows), TODAY)
    assert errors == [] and ok[0]["기업"] == "A"
    assert md.fmt_value("269000", "원") == "269,000원"
    assert md.fmt_value("456.7", "억원") == "456.7억원"


def test_price_reference_file():
    """12/17 가격 참고: 숫자 가격은 원 단위로, 조회제한은 그대로, 차이는 숫자가 둘 이상일 때만"""
    prices = md.load_prices()
    assert prices, "data/price_manual.csv를 읽지 못했어요"
    kurly = prices["컬리"]
    assert md.price_text(kurly[0]) == "Npay 비상장 체결평균가 21,700원 (전체 주문 24건)"
    assert "3.7%" in md.price_gap(kurly)
    assert md.price_gap(prices["비바리퍼블리카"]) == ""
    assert "가격 조회제한" in md.price_text(prices["무신사"][1])
    for rows in prices.values():
        for r in rows:
            assert r["확인시각"][:10] and r["출처URL"].startswith("https://")


def test_other_ranked_companies_excludes_cards():
    """12/17 간이 카드: 종목 카드에 없는 순위 기업만, 전문종목 표시, 가격 붙이기"""
    import csv
    root = Path(__file__).resolve().parent.parent
    cards = {r["기업"] for r in csv.DictReader(open(root / "data" / "stocks.csv", encoding="utf-8"))}
    others = md.other_ranked_companies(cards, md.load_prices())
    assert others and not (set(others) & cards)
    assert others["싸이버로지텍"]["pro"] is True
    assert any("425원" in line for line in others["에스엠랩"]["lines"])
