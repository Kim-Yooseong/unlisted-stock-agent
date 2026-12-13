"""
평가용 공통 도구 (Streamlit 없이 실행)
- 종목 카드·가이드 FAQ·저장 데이터(스냅샷)로 AI 브리핑과 같은 근거를 만듭니다.
- 평가는 매번 같은 결과가 나오도록 저장 데이터(기준 시각 고정)를 씁니다.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import ai  # noqa: E402
import dart  # noqa: E402
import faq  # noqa: E402

STOCKS = list(csv.DictReader(open(ROOT / "data" / "stocks.csv", encoding="utf-8")))
FAQS = faq.load_faq()
KNOWN = {r["기업"]: r["DART고유번호"].zfill(8) for r in STOCKS}
KNOWN.update({r["DART검색어"]: r["DART고유번호"].zfill(8) for r in STOCKS})
KNOWN["컬리"] = "01153956"  # 저장 데이터에 있는 종목 카드 밖 기업
for alias, real in {"토스": "비바리퍼블리카", "업비트": "두나무"}.items():
    KNOWN[alias] = KNOWN[real]


def stock_context(code: str):
    """utils.stock_context와 같은 규칙 (종목 카드 행 + 관련 가이드 FAQ)"""
    row = next((r for r in STOCKS if r["DART고유번호"].zfill(8) == code), None)
    if not row:
        return None, []
    picked = []
    note = row.get("플랫폼비고", "")
    if row.get("주권구분") == "비통일 주권":
        picked.append(faq.by_id(FAQS, "G2"))
    elif "모두 미등록" in note:
        picked.append(faq.by_id(FAQS, "G5"))
    elif "전문종목" in note:
        picked.append(faq.by_id(FAQS, "G3"))
    if "예비심사" in row.get("단계", "") or "IPO" in row.get("단계", ""):
        picked.append(faq.by_id(FAQS, "R2"))
    return row, [p for p in picked if p]


def load_case(question: str):
    """질문 → (회사 코드, 의도, 회사, 공시, 재무, 종목 카드, 가이드). 회사가 없으면 code=None"""
    intent = ai.parse_intent_rule(question, list(KNOWN))
    code = KNOWN.get(intent["company"])
    if not code:
        return None, intent, None, None, None, None, None
    company = dart.snapshot_company(code) or {"corp_name": intent["company"]}
    disclosures = dart.snapshot_disclosures(code, intent["days"]) or []
    fins = dart.snapshot_financials(code) or []
    stock, guides = stock_context(code)
    topic = ai.question_topic(question)
    if topic in ("buy", "fraud"):
        have = {g["id"] for g in guides}
        guides = guides + [f for f in FAQS if f["id"] in (("R1", "R6", "R7") if topic == "fraud" else ("G7", "R1")) and f["id"] not in have]
    return code, intent, company, disclosures, fins, stock, guides


def snapshot_toolbox():
    """에이전트용 도구 상자 (저장 데이터로 고정, 평가·시험용)"""
    import agent
    import dart as _dart

    def search(name: str):
        n = _dart._normalize(name)
        hits = []
        for key, code in KNOWN.items():
            if key and (_dart._normalize(key) in n or n in _dart._normalize(key)) and code not in [h["corp_code"] for h in hits]:
                comp = _dart.snapshot_company(code) or {}
                hits.append({"corp_code": code, "corp_name": comp.get("corp_name", key)})
        return hits

    return agent.Toolbox(
        search=search,
        company=lambda c: _dart.snapshot_company(c),
        disclosures=lambda c, d: _dart.snapshot_disclosures(c, d) or [],
        financials=lambda c: _dart.snapshot_financials(c) or [],
        stock=lambda c, n: stock_context(c),
        faqs=lambda: FAQS,
        sources=[{"type": "snapshot"}])
