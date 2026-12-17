"""
유상증자 상세 (12/17, 운용사 리서치 관점 피드백 반영)
- DART 주요사항보고서 API '유상증자 결정'(piicDecsn.json)에서 신주 수·조달 금액·증자 방식을 읽고
  주당 금액(조달 금액 ÷ 신주 수)과 희석률(신주 ÷ 증자 전 주식 수)을 계산
- 값이 없거나 API가 실패하면 빈 목록 → 화면에 아무것도 표시하지 않음 (지어내지 않음)
"""
from __future__ import annotations

from datetime import date, timedelta

import dart

FUND_FIELDS = {"fdpp_fclt": "시설자금", "fdpp_bsninh": "영업양수자금", "fdpp_op": "운영자금",
               "fdpp_dtrp": "채무상환자금", "fdpp_ocsa": "타법인 증권 취득자금", "fdpp_etc": "기타자금"}


def _num(text) -> int:
    t = str(text or "").replace(",", "").strip()
    try:
        return int(float(t)) if t not in ("", "-") else 0
    except ValueError:
        return 0


def parse(item: dict) -> dict | None:
    """API 한 건 → 화면용 요약 (신주 수가 없으면 None)"""
    common, other = _num(item.get("nstk_ostk_cnt")), _num(item.get("nstk_estk_cnt"))
    new_shares = common + other
    if new_shares <= 0:
        return None
    before = _num(item.get("bfic_tisstk_ostk")) + _num(item.get("bfic_tisstk_estk"))
    funds = {label: _num(item.get(key)) for key, label in FUND_FIELDS.items() if _num(item.get(key)) > 0}
    total = sum(funds.values())
    rcept = str(item.get("rcept_no", ""))
    return {
        "date": f"{rcept[:4]}.{rcept[4:6]}.{rcept[6:8]}" if len(rcept) >= 8 else "",
        "url": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept}" if rcept else "",
        "method": str(item.get("ic_mthn", "")).strip(),
        "new_shares": new_shares,
        "kind": "보통주" if not other else ("기타주식(우선주 등)" if not common else "보통주·기타주식"),
        "before_shares": before,
        "dilution_pct": round(new_shares / before * 100, 1) if before else None,
        "funds": funds,
        "total": total,
        "per_share": round(total / new_shares) if total else None,
    }


def fetch_raw(api_key: str, corp_code: str, days: int = 365) -> list[dict]:
    """DART 원본 목록 (화면 캐시는 원본만 저장 → 계산 방식을 고쳐도 바로 반영)"""
    end = date.today()
    data = dart._get_json("piicDecsn.json", api_key, corp_code=corp_code,
                          bgn_de=(end - timedelta(days=days)).strftime("%Y%m%d"), end_de=end.strftime("%Y%m%d"))
    return data.get("list", [])


def summarize_all(raw: list[dict]) -> list[dict]:
    out = [p for p in (parse(i) for i in raw) if p]
    return sorted(out, key=lambda p: p["date"], reverse=True)


def fetch_live(api_key: str, corp_code: str, days: int = 365) -> list[dict]:
    return summarize_all(fetch_raw(api_key, corp_code, days))


def eok(won: int) -> str:
    return f"{won / 1e8:,.0f}억원" if won >= 1e8 else f"{won:,}원"


def summary(p: dict, otc_price: tuple[str, int] | None = None) -> str:
    """'제3자배정증자 · 신주 120만 주(증자 전의 3.1%) · 조달 300억원 → 주당 약 25,000원'"""
    parts = [p["method"] or "증자 방식 미기재", f"{p.get('kind', '신주')} {p['new_shares']:,}주"
             + (f"(증자 전 주식의 {p['dilution_pct']}%)" if p["dilution_pct"] is not None else "")]
    if p["total"]:
        parts.append(f"조달 {eok(p['total'])}" + (f" → 주당 약 {p['per_share']:,}원 (조달 금액 ÷ 신주 수)" if p["per_share"] else ""))
    line = " · ".join(parts)
    if p.get("kind", "보통주") != "보통주" and p.get("per_share"):
        return line + " · 우선주 등은 조건이 달라 보통주 장외 가격과 바로 비교하기 어려워요"
    if otc_price and p.get("per_share"):
        label, price = otc_price
        diff = (price - p["per_share"]) / p["per_share"] * 100
        line += f" · 참고: {label} {price:,}원은 이 금액보다 {abs(diff):.0f}% {'높아요' if diff >= 0 else '낮아요'}"
    return line
