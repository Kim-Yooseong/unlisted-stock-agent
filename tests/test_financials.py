import financials
import checklist
import dart
import ai


def _row(name, cur, prev, div="CFS", add_cur=None, add_prev=None):
    return {"account_nm": name, "fs_div": div, "thstrm_amount": cur, "frmtrm_amount": prev,
            "thstrm_add_amount": add_cur, "frmtrm_add_amount": add_prev, "rcept_no": "20260327000001",
            "bsns_year": "2025", "reprt_code": "11011"}


ANNUAL = [_row("매출액", "2,100,000,000,000", "2,000,000,000,000"),
          _row("영업이익", "-5,000,000,000", "-30,000,000,000"),
          _row("당기순이익(손실)", "-20,000,000,000", "-60,000,000,000"),
          _row("자산총계", "1,500,000,000,000", "1,400,000,000,000"),
          _row("부채총계", "1,000,000,000,000", "900,000,000,000"),
          _row("자본총계", "500,000,000,000", "500,000,000,000"),
          _row("매출액", "1", "1", div="OFS")]


def test_parse_prefers_consolidated_and_formats():
    fin = financials.parse(ANNUAL, "11011", 2025)
    assert fin["basis"] == "연결" and fin["values"]["매출액"] == (2_100_000_000_000, 2_000_000_000_000)
    f = financials.facts(fin)
    assert f["매출액"]["growth"] == 5.0
    assert f["영업이익"]["word"] == "적자" and f["영업이익"]["change"] == "적자 축소"
    assert f["부채비율"] == 200
    assert financials.eok(2_100_000_000_000) == "2조 1,000억원"
    assert financials.eok(-5_000_000_000) == "-50억원"
    text = financials.describe(fin)
    assert "매출액 2조 1,000억원" in text and "+5.0%" in text and "적자 축소" in text


def test_quarterly_uses_cumulative_amounts():
    q = [dict(_row("매출액", "500", "450", add_cur="1,500,000,000,000", add_prev="1,200,000,000,000"), reprt_code="11014")]
    fin = financials.parse(q, "11014", 2026)
    assert fin["values"]["매출액"] == (1_500_000_000_000, 1_200_000_000_000)
    assert fin["this_label"] == "2026년 누적" and fin["prev_label"] == "전년 같은 기간"


def test_pick_latest_annual_and_newer_interim():
    a = financials.parse(ANNUAL, "11011", 2025)
    q3 = financials.parse(ANNUAL, "11014", 2026)
    h1 = financials.parse(ANNUAL, "11012", 2026)
    assert [f["reprt_code"] for f in financials.pick([h1, a, q3])] == ["11011", "11014"]


def test_checklist_and_evidence_use_financials():
    fin = financials.parse(ANNUAL, "11011", 2025)
    b = dart.build_briefing({"corp_name": "테스트"}, [], 365)
    items = {i["topic"]: i for i in checklist.build_checklist(None, b, "최근 1년", [fin])}
    assert items["실적"]["status"] == "warn" and "적자" in items["실적"]["text"]
    ev = ai.build_fin_evidence([fin])
    ok, dropped = ai.validate_sentences(
        [{"text": "2025년 매출액은 2조 1,000억원으로 전년보다 5.0% 늘었어요.", "sources": ["K1"]},
         {"text": "2025년 매출액은 2조 3,000억원이에요.", "sources": ["K1"]}],
        ev, {"기업": "테스트"})
    assert len(ok) == 1 and len(dropped) == 1


def test_per_notice_uses_real_loss():
    fin = financials.parse(ANNUAL, "11011", 2025)
    b = dart.build_briefing({"corp_name": "테스트"}, [], 365)
    n = ai.question_notices("테스트 PER 얼마야?", b, [fin])[0]
    assert "-200억원(적자)" in n and "의미가 없어요" in n
    assert ai.question_notices("테스트 매출 얼마야?", b, [fin]) == []
