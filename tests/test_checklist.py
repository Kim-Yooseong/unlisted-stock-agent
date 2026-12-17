import checklist
import dart


def _briefing(names):
    ds = [{"report_nm": n, "rcept_dt": "20261101", "rcept_no": str(i), "corp_name": "테스트"} for i, n in enumerate(names)]
    return dart.build_briefing({"corp_name": "테스트"}, ds, 365)


def _topics(items):
    return {i["topic"]: i["status"] for i in items}


def test_offering_filing_sets_stage_4():
    step, basis = checklist.ipo_stage(None, _briefing(["증권신고서(지분증권)"])["groups"])
    assert step == 4 and "DART" in basis


def test_stage_from_stock_card():
    stock = {"단계": "코스피 예비심사 청구", "최근이슈": "", "출처명": "x", "확인일": "2026-11-29"}
    assert checklist.ipo_stage(stock, {})[0] == 2
    assert checklist.ipo_stage({"단계": "Pre-IPO", "최근이슈": "NH투자증권 주관"}, {})[0] == 1
    assert checklist.ipo_stage(None, {})[0] == -1


def test_warnings_for_dilution_risk_and_no_reports():
    items = checklist.build_checklist(None, _briefing(["유상증자결정", "소송등의제기"]), "최근 1년")
    t = _topics(items)
    assert t["지분 희석"] == "warn" and t["위험 신호"] == "warn" and t["재무 정보"] == "warn"
    assert t["장외 구매"] == "info"


def test_clean_company_with_audit():
    stock = {"거래플랫폼": "서울거래 비상장", "주권구분": "통일 주권", "플랫폼비고": "",
             "플랫폼확인일": "2026-12-03", "플랫폼확인방법": "직접 확인", "단계": "장외 거래 중"}
    t = _topics(checklist.build_checklist(stock, _briefing(["감사보고서 (2025.12)"]), "최근 1년"))
    assert t["장외 구매"] == "ok" and t["재무 정보"] == "ok" and t["지분 희석"] == "ok" and t["위험 신호"] == "ok"


def test_non_standard_and_unregistered_warn():
    base = {"플랫폼확인일": "", "플랫폼확인방법": "직접 확인", "단계": ""}
    a = dict(base, 거래플랫폼="Npay 비상장", 주권구분="비통일 주권", 플랫폼비고="")
    b = dict(base, 거래플랫폼="", 주권구분="", 플랫폼비고="Npay·서울거래·K-OTC 모두 미등록")
    for s in (a, b):
        assert _topics(checklist.build_checklist(s, _briefing([]), "최근 1년"))["장외 구매"] == "warn"


def test_no_recommendation_words():
    items = checklist.build_checklist(None, _briefing(["유상증자결정"]), "최근 1년")
    text = " ".join(i["text"] for i in items)
    for w in ("매수하세요", "매도하세요", "추천"):
        assert w not in text


def test_mixed_platform_terms_is_ok():
    """12/08: Npay 일반 종목 · 서울거래 전문종목 → 일반 투자자도 Npay에서 거래 가능하므로 ✅"""
    stock = {"거래플랫폼": "Npay 비상장, 서울거래 비상장", "주권구분": "통일 주권",
             "플랫폼비고": "Npay 일반 종목 · 서울거래 전문종목(전문투자자만 거래)",
             "플랫폼확인일": "2026-12-08", "플랫폼확인방법": "직접 확인", "단계": ""}
    t = _topics(checklist.build_checklist(stock, _briefing([]), "최근 1년"))
    assert t["장외 구매"] == "ok"
    stock["플랫폼비고"] = "Npay·서울거래 모두 전문종목(전문투자자만 거래)"
    assert _topics(checklist.build_checklist(stock, _briefing([]), "최근 1년"))["장외 구매"] == "warn"


def test_offering_paper_item():
    """공모 서류(증권신고서) 항목: 없으면 위법 권유 의심 안내, 있으면 서류 안내"""
    import checklist
    none = {"groups": {"정기·감사 보고": [{"report_nm": "감사보고서", "date": "2026.03.01", "rcept_dt": "20260301", "url": ""}]}}
    items = checklist.build_checklist(None, none, "최근 1년")
    item = next(i for i in items if i["topic"] == "공모 서류")
    assert "위법" in item["text"]
    has = {"groups": {"IPO·상장": [{"report_nm": "증권신고서(지분증권)", "date": "2026.05.06", "rcept_dt": "20260506", "url": "u"}]}}
    item = next(i for i in checklist.build_checklist(None, has, "최근 1년") if i["topic"] == "공모 서류")
    assert "공모 서류가 있어요" in item["text"]


def test_market_rank_used_when_no_stock_card(tmp_path):
    p = tmp_path / "m.csv"
    p.write_text("플랫폼,순위,기업,지표,값,단위,출처,출처URL,확인일,확인방법\n"
                 "Npay 비상장,6,컬리,거래 많은 순 (12/08 기준),일반 종목,,Npay,https://x,2026-12-08,직접 확인\n",
                 encoding="utf-8")
    assert checklist.market_rows("주식회사 컬리", str(p))[0]["순위"] == "6"
    assert checklist.market_rows("(주)컬리", str(p))
    assert not checklist.market_rows("무신사", str(p))
    # 실제 시장 현황 표: 종목 카드는 없지만 Npay 순위에 있는 기업 (12/17 셀메드 9위, 일반 종목)
    item = next(i for i in checklist.build_checklist(None, _briefing([]), "최근 1년", corp_name="셀메드")
                if i["topic"] == "장외 구매")
    assert item["status"] == "ok" and "Npay 비상장" in item["text"] and "9위" in item["text"]
    pro = next(i for i in checklist.build_checklist(None, _briefing([]), "최근 1년", corp_name="싸이버로지텍")
               if i["topic"] == "장외 구매")
    assert pro["status"] == "warn" and "전문투자자" in pro["text"]
    unknown = next(i for i in checklist.build_checklist(None, _briefing([]), "최근 1년", corp_name="없는회사")
                   if i["topic"] == "장외 구매")
    assert unknown["status"] == "info"


def test_no_risk_disclosure_is_not_no_risk():
    """12/17 (톈옌차 원칙 참고): '공시가 없다'를 '위험이 없다'로 말하지 않기"""
    item = next(i for i in checklist.build_checklist(None, _briefing([]), "최근 1년") if i["topic"] == "위험 신호")
    assert item["status"] == "ok" and "위험이 없다는 뜻은 아니에요" in item["text"]
