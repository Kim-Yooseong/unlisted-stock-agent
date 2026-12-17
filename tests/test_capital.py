"""12/17 유상증자 상세 파싱 (가짜 DART 응답)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import capital  # noqa: E402

ITEM = {"rcept_no": "20260506000123", "nstk_ostk_cnt": "1,200,000", "nstk_estk_cnt": "-",
        "bfic_tisstk_ostk": "38,000,000", "bfic_tisstk_estk": "-", "fdpp_op": "30,000,000,000",
        "fdpp_fclt": "-", "ic_mthn": "제3자배정증자"}


def test_parse_and_summary():
    p = capital.parse(ITEM)
    assert p["date"] == "2026.05.06" and p["new_shares"] == 1_200_000
    assert p["per_share"] == 25000 and p["dilution_pct"] == 3.2
    assert p["funds"] == {"운영자금": 30_000_000_000}
    line = capital.summary(p, ("Npay 체결평균가(12/17)", 21700))
    assert "제3자배정증자" in line and "보통주 1,200,000주" in line and "주당 약 25,000원" in line and "13% 낮아요" in line


def test_no_shares_is_skipped():
    assert capital.parse({"rcept_no": "20260101000001"}) is None


def test_preferred_shares_not_compared_to_otc_price():
    p = capital.parse({**ITEM, "nstk_ostk_cnt": "-", "nstk_estk_cnt": "1,200,000"})
    line = capital.summary(p, ("Npay 체결평균가(12/17)", 21700))
    assert "기타주식(우선주 등) 1,200,000주" in line and "바로 비교하기 어려워요" in line and "낮아요" not in line
