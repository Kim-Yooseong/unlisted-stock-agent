"""
투자 전 체크리스트 · 상장 진행 단계

이미 가진 사실(DART 공시 분류 결과 + 종목 카드 데이터)만으로 판단합니다.
AI는 쓰지 않고, 항목마다 근거(어떤 공시·어떤 데이터)를 함께 돌려줍니다.
'사라/팔아라' 같은 추천은 하지 않고, 투자 전에 확인해야 할 점을 보여주는 용도입니다.
"""
import csv
import os
import re

import manual_data

OK, WARN, INFO = "ok", "warn", "info"
ICON = {OK: "✅", WARN: "⚠️", INFO: "ℹ️"}

# 비상장 → 상장까지 일반적인 순서
IPO_STEPS = ["투자 유치(Pre-IPO)", "상장 주관사 선정", "예비심사 청구", "예비심사 통과",
             "증권신고서 제출", "청약·상장"]


def ipo_stage(stock: dict | None, groups: dict) -> tuple[int, str]:
    """
    상장 진행 단계(0~5)와 판단 근거를 돌려줍니다. 알 수 없으면 (-1, 이유).
    공시(DART)가 종목 카드 메모보다 우선합니다.
    """
    ipo_items = groups.get("상장·공모 준비", [])
    for d in ipo_items:
        name = d.get("report_nm", "")
        if "증권발행실적보고서" in name:
            return 5, f"DART 공시: {name.strip()} ({d['date']})"
    for d in ipo_items:
        name = d.get("report_nm", "")
        if "증권신고서(지분증권)" in name or "투자설명서" in name:
            return 4, f"DART 공시: {name.strip()} ({d['date']})"

    if not stock:
        return -1, "종목 카드에 없는 기업이라 단계 정보가 없어요"
    stage = stock.get("단계", "")
    memo = f"{stage} {stock.get('최근이슈', '')}"
    basis = f"종목 카드: {stage} (출처 {stock.get('출처명', '')}, 확인일 {stock.get('확인일', '')})"
    if "예비심사" in memo and ("승인" in memo or "통과" in memo):
        return 3, basis
    if "예비심사" in memo:
        return 2, basis
    if "주관" in memo:
        return 1, basis
    if "Pre-IPO" in stage or "IPO 준비" in stage:
        return 0, basis
    return -1, basis


_MARKET_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "market_manual.csv")


def _bare(name: str) -> str:
    """'주식회사 컬리', '(주)컬리' → '컬리'"""
    return re.sub(r"주식회사|\(주\)|㈜|\s", "", name or "")


def market_rows(corp_name: str, path: str = _MARKET_CSV) -> list[dict]:
    """시장 현황(직접 확인한 거래 순위) 표에 이 기업이 있으면 그 행들을 돌려줍니다."""
    key = _bare(corp_name)
    if not key:
        return []
    try:
        with open(path, encoding="utf-8-sig") as f:
            return [r for r in csv.DictReader(f) if _bare(r.get("기업", "")) == key]
    except OSError:
        return []


def _latest(items: list[dict]) -> str:
    d = items[0]
    return f"{d.get('report_nm', '').strip()} ({d['date']})"


def build_checklist(stock: dict | None, briefing: dict, period: str, fins: list[dict] | None = None,
                    corp_name: str = "") -> list[dict]:
    """
    체크리스트 항목 목록. 항목: {topic, status(ok/warn/info), text, basis, url}
    briefing 은 dart.build_briefing 결과, period 는 '최근 1년' 같은 조회 기간.
    """
    groups = briefing.get("groups", {})
    items: list[dict] = []

    def add(topic, status, text, basis="", url=""):
        items.append({"topic": topic, "status": status, "text": text, "basis": basis, "url": url})

    # 1) 지금 살 수 있나 (종목 카드 · 직접 확인/언론 인용 데이터)
    if stock:
        platforms = stock.get("거래플랫폼", "")
        note = stock.get("플랫폼비고", "")
        share = stock.get("주권구분", "")
        basis = f"{stock.get('플랫폼확인방법', '')} · 확인일 {stock.get('플랫폼확인일', '')}"
        if not platforms or "모두 미등록" in note:
            add("장외 구매", WARN, "주요 장외 플랫폼(Npay·서울거래·K-OTC)에 없어 일반 투자자가 사기 어려워요. "
                "개인 간 거래를 권유받으면 사기 가능성부터 의심하세요.", basis)
        elif share == "비통일 주권":
            add("장외 구매", WARN, f"{platforms}에 이름은 있지만 비통일 주권이라 플랫폼 거래가 막혀 있어요.", basis)
        elif "전문종목" in note and "일반" in note:
            # 플랫폼마다 다름: 한 곳은 일반 종목, 다른 곳은 전문종목 → 일반 투자자도 일반 종목인 곳에서 거래 가능
            add("장외 구매", OK, f"{platforms}에서 거래 정보를 볼 수 있어요. 플랫폼마다 조건이 달라요: {note}. "
                "일반 투자자는 '일반 종목'으로 등록된 플랫폼을 이용하세요.", basis)
        elif "전문종목" in note:
            where = "Npay·서울거래" if "모두 전문종목" in note else ("서울거래" if "서울거래 전문종목" in note else "Npay")
            add("장외 구매", WARN, f"{where}에서는 전문투자자만 살 수 있는 전문종목이에요. "
                f"일반 투자자가 살 수 있는지 다른 플랫폼({platforms})에서도 확인해 보세요.", basis)
        else:
            add("장외 구매", OK, f"{platforms}에서 거래 정보를 볼 수 있어요"
                + (f" ({share})." if share else ".") + " 플랫폼마다 가격이 다를 수 있어요.", basis)
    elif ranks := market_rows(corp_name):
        # 종목 카드엔 없지만 시장 현황(거래 순위)에서 직접 확인한 적이 있는 기업
        seen = " · ".join(f"{r['플랫폼']} {r['지표'].split(' (')[0]} {r['순위']}위"
                          + (f" ({r['값']})" if r.get("값") and not r.get("단위") else "") for r in ranks)
        expert = any("전문" in r.get("값", "") for r in ranks)
        basis = " · ".join(sorted({f"{r['출처']} · {r['확인방법']} · 확인일 {r['확인일']}" for r in ranks}))
        if expert:
            add("장외 구매", WARN, f"시장 현황에서 확인됨: {seen}. 전문투자자만 살 수 있는 종목일 수 있어요. "
                "가격·거래 조건은 플랫폼에서 직접 확인하세요.", basis)
        else:
            add("장외 구매", OK, f"시장 현황에서 확인됨: {seen}. 가격·거래 조건은 플랫폼에서 직접 확인하세요.", basis)
    else:
        add("장외 구매", INFO, "종목 카드에 없는 기업이라 장외 거래 가능 여부는 확인하지 못했어요. "
            "각 플랫폼에서 직접 검색해 보세요.")

    # 2) 재무 정보 (감사보고서·정기보고서)
    reports = groups.get("정기·감사 보고", [])
    audits = [d for d in reports if "감사보고서" in d.get("report_nm", "")]
    if audits:
        add("재무 정보", OK, f"감사보고서가 있어 매출·이익·부채를 원문에서 확인할 수 있어요.",
            f"DART 공시: {_latest(audits)}", audits[0].get("url", ""))
    elif reports:
        add("재무 정보", OK, "정기보고서가 있어 실적을 원문에서 확인할 수 있어요.",
            f"DART 공시: {_latest(reports)}", reports[0].get("url", ""))
    else:
        add("재무 정보", WARN, f"{period} 동안 감사보고서·정기보고서가 없어요. "
            "실적을 확인할 근거가 부족하니 가격만 보고 판단하지 마세요.", "DART 공시 목록")

    # 2-1) 실적 (DART 재무 주요계정이 있을 때)
    if fins:
        import financials
        fin = fins[-1]
        f = financials.facts(fin)
        bits, why = [], []
        if "매출액" in f and f["매출액"]["growth"] is not None:
            g = f["매출액"]["growth"]
            bits.append(f"매출 {'+' if g >= 0 else ''}{g}%")
            if g < 0:
                why.append("매출이 줄었어요")
        for k in ("영업이익", "당기순이익"):
            if k in f:
                x = f[k]
                if x.get("growth") is not None and x["growth"] <= -30:
                    bits.append(f"{k} {x['growth']}%")
                    why.append(f"{k}이 크게 줄었어요")
                else:
                    bits.append(f"{k} {x['word']}" + (f"({x['change']})" if x["change"] else ""))
                if x["word"] == "적자":
                    why.append(f"{k}이 적자예요")
        if f.get("자본잠식"):
            bits.append("자본잠식")
            why.append("자본잠식 상태예요")
        elif f.get("부채비율") is not None:
            bits.append(f"부채비율 {f['부채비율']}%")
            if f["부채비율"] >= 200:
                why.append("부채비율이 200% 이상이에요 (업종에 따라 원래 높을 수 있어 원문 확인 필요)")
        note = (" → " + ", ".join(why) + ".") if why else "."
        add("실적", WARN if why else OK,
            f"{fin['this_label']}({fin['prev_label']} 대비): " + " · ".join(bits) + note,
            f"DART 재무: {fin['report']}({fin['basis']})", fin["url"])

    # 3) 지분 희석 (유상증자·전환사채 등)
    dil = groups.get("자금조달·지분 희석", [])
    if dil:
        add("지분 희석", WARN, f"{period} 동안 새 주식·사채 발행 관련 공시가 {len(dil)}건 있어요. "
            "발행가격이 지금 장외 가격보다 낮으면 기존 주식 가치가 희석될 수 있어요.",
            f"DART 공시: {_latest(dil)}", dil[0].get("url", ""))
    else:
        add("지분 희석", OK, f"{period} 동안 유상증자·전환사채 같은 희석 공시는 없었어요.", "DART 공시 목록")

    # 4) 위험 신호
    risk = groups.get("위험 신호", [])
    if risk:
        add("위험 신호", WARN, f"소송·감사의견 등 위험 신호 공시가 {len(risk)}건 있어요. 원문을 꼭 확인하세요.",
            f"DART 공시: {_latest(risk)}", risk[0].get("url", ""))
    else:
        add("위험 신호", OK, f"{period} 동안 소송·횡령·감사의견 같은 위험 신호 공시는 없었어요. "
            "(DART 공시에 없다는 뜻이지, 위험이 없다는 뜻은 아니에요)", "DART 공시 목록")

    # 5) 최대주주·지분 변동
    holder = groups.get("최대주주·지분 변동", [])
    if holder:
        add("주주 변동", INFO, f"주요 주주 지분 변동 공시가 {len(holder)}건 있어요. 누가 사고팔았는지 확인해 보세요.",
            f"DART 공시: {_latest(holder)}", holder[0].get("url", ""))

    # 5-2) 공모 서류 (금감원: 50인 이상에게 새로 파는 권유는 증권신고서·소액공모공시서류가 있어야 함)
    #      12/14 비상장 사기 사례 조사 반영 — 사기 업체는 이 서류 없이 '상장 임박'을 내세워 팜
    every = [d for g in groups.values() for d in g]
    offer = [d for d in every if any(w in d.get("report_nm", "") for w in ("증권신고서", "소액공모", "투자설명서"))]
    if offer:
        offer.sort(key=lambda d: d.get("rcept_dt", ""), reverse=True)
        add("공모 서류", INFO, f"DART에 공모 서류가 있어요. 공모 조건(가격·일정)은 이 서류에서만 확인하세요.",
            f"DART 공시: {_latest(offer)}", offer[0].get("url", ""))
    else:
        add("공모 서류", INFO, f"{period} 동안 DART에 증권신고서·소액공모 서류가 없어요. 누군가 이 회사 주식을 "
            "여러 사람에게 '새로 판다'며 권유한다면 위법한 권유를 의심하세요 (장외 플랫폼에서 기존 주주끼리 사고파는 거래와는 달라요).",
            "금융감독원: 50인 이상에게 권유하면서 증권신고서가 없으면 위법 권유 의심")

    # 6) 상장 후 매물 부담 (예비심사 이후 단계면)
    step, _ = ipo_stage(stock, groups)
    if step >= 2:
        add("상장 후 매물", INFO, "상장이 가까워지면 기존 투자자의 보호예수(의무보유) 해제 물량을 확인하세요. "
            "해제 시점에 주가가 흔들릴 수 있어요.", "투자 가이드 R2")

    # 7) 데이터 신선도
    if stock and stock.get("플랫폼확인일"):
        f = manual_data.freshness(stock["플랫폼확인일"])
        status = OK if f["level"] == "fresh" else WARN
        add("정보 신선도", status, f"장외 거래 정보는 {stock['플랫폼확인일']} 기준이에요 ({f['icon']} {f['label']}). "
            "투자 전에 플랫폼에서 다시 확인하세요.", stock.get("플랫폼확인방법", ""))
    return items


def summary(items: list[dict]) -> str:
    """'확인 필요 2 · 양호 4 · 참고 1' 같은 한 줄"""
    n = {s: sum(1 for i in items if i["status"] == s) for s in (WARN, OK, INFO)}
    parts = [f"⚠️ 확인 필요 {n[WARN]}", f"✅ 양호 {n[OK]}"]
    if n[INFO]:
        parts.append(f"ℹ️ 참고 {n[INFO]}")
    return " · ".join(parts)
