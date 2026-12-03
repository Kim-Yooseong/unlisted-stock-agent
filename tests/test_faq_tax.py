"""
FAQ 검색과 세금 계산기 테스트
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import faq  # noqa: E402
import tax  # noqa: E402


# ---------- FAQ ----------
def test_faq_file_is_complete():
    items = faq.load_faq()
    ids = [i["id"] for i in items]
    assert len(ids) == len(set(ids))
    for i in items:
        assert i["질문"] and i["답변"] and i["출처명"] and i["확인일"], i["id"]
        assert i["출처URL"].startswith("https://"), i["id"]
        assert i["페이지"] in ("guide", "risk"), i["id"]


@pytest.mark.parametrize("question,expected", [
    ("비통일 주권이면 왜 못 사?", "G2"),
    ("전문종목은 일반인이 왜 못 사요", "G3"),
    ("트래블월렛은 어디서 살 수 있어?", "G5"),
    ("비상장주식 팔면 양도세 내?", "R4"),
    ("상장 임박이라고 리딩방에서 권유받았어", "R1"),
    ("보호예수 해제가 뭐야", "R2"),
])
def test_faq_search(question, expected):
    hits = faq.search_faq(question, faq.load_faq())
    assert hits and hits[0]["id"] == expected


def test_faq_search_no_match():
    assert faq.search_faq("오늘 날씨 어때", faq.load_faq()) == []


# ---------- 세금 계산기 ----------
def test_small_shareholder_sme():
    # 1만원에 1,000주 사서 2만원에 팔기, 중소기업, 소액주주, Npay 등(K-OTC 외)
    r = tax.calc(10_000, 20_000, 1_000, "중소기업", major=False)
    assert r["증권거래세"] == 70_000                    # 2,000만 × 0.35%
    assert r["양도차익"] == 10_000_000 - 70_000
    assert r["과세표준"] == 10_000_000 - 70_000 - 2_500_000
    assert r["양도소득세"] == round(r["과세표준"] * 0.10)
    assert r["지방소득세"] == round(r["양도소득세"] * 0.10)


def test_kotc_exempt_and_lower_transaction_tax():
    r = tax.calc(10_000, 20_000, 1_000, "중견기업", major=False, venue="kotc")
    assert r["양도소득세"] == 0 and r["증권거래세"] == 40_000  # 0.20%
    assert "비과세" in r["적용세율"]


def test_non_sme_and_major_rates():
    assert "20%" in tax.calc(1, 2, 10_000_000, "그 외(대기업 등)", major=False)["적용세율"]
    big = tax.calc(0, 50_000, 10_000, "중소기업", major=True)  # 차익 약 5억
    t = big["과세표준"]
    assert big["양도소득세"] == round(300_000_000 * 0.2 + (t - 300_000_000) * 0.25)
    short = tax.calc(0, 10_000, 1_000, "그 외(대기업 등)", major=True, held_over_1y=False)
    assert short["양도소득세"] == round(short["과세표준"] * 0.30)


def test_small_gain_and_loss():
    r = tax.calc(10_000, 11_000, 1_000, "중소기업", major=False)  # 차익 약 100만 < 250만
    assert r["양도소득세"] == 0 and r["증권거래세"] == 38_500
    loss = tax.calc(20_000, 10_000, 100, "중소기업", major=False)
    assert loss["양도소득세"] == 0 and loss["양도차익"] < 0


def test_invalid_input():
    with pytest.raises(ValueError):
        tax.calc(1, 2, 0, "중소기업", major=False)
    with pytest.raises(ValueError):
        tax.calc(1, 2, 1, "모름", major=False)
