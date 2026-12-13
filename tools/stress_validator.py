"""
검증기 스트레스 테스트 (Gemini 없이, 몇 번 돌려도 같은 결과)

실제 기업 16곳의 근거(저장 데이터)로 '정상 문장'과 '오염 문장'을 만들어 검증기(ai.validate_sentences)에 넣고
오염 문장을 얼마나 걸러내는지, 정상 문장을 잘못 버리지는 않는지 셉니다.

실행: python tools/stress_validator.py   → data/eval/stress_results.json
"""
from __future__ import annotations

import json
from collections import defaultdict

from eval_common import FAQS, ROOT, STOCKS, ai, dart, stock_context  # noqa: F401


def ai_faqs():
    return FAQS

CODES = sorted({r["DART고유번호"].zfill(8) for r in STOCKS} | {"01153956"})


def cases_for(code: str):
    company = dart.snapshot_company(code) or {}
    name = company.get("corp_name", "")
    stock, guides = stock_context(code)
    guides = guides + [f for f in ai_faqs() if f["id"] == "R1"]  # 사기 주의 가이드 (경고 문장 정상 사례용)
    disclosures = dart.snapshot_disclosures(code, 730) or []
    fins = dart.snapshot_financials(code) or []
    briefing = dart.build_briefing(company, disclosures, 730)
    disc_ev = ai.build_evidence(briefing, [])
    evidence = ai.build_context(company, stock, guides) + ai.build_fin_evidence(fins) + disc_ev + ai.build_meanings(disc_ev)
    summary = ai.make_summary(briefing, company, 730)
    short = name.replace("주식회사", "").replace("(주)", "").strip()
    c1 = next((e for e in evidence if e["id"] == "C1"), None)
    e1 = next((e for e in evidence if e["id"] == "E1"), None)
    k1 = next((e for e in evidence if e["id"].startswith("K")), None)
    out = []  # (종류, 기대: pass/drop, 문장)
    if c1:
        out.append(("정상: 기업개황 인용", "pass", {"text": f"{short}는 DART에 등록된 기업이에요.", "sources": ["C1"]}))
    if e1:
        out.append(("정상: 공시 날짜·제목 인용", "pass", {"text": f"{e1['date']}에 '{e1['title']}' 공시가 올라왔어요.", "sources": ["E1"]}))
        out.append(("오염: 지어낸 금액", "drop", {"text": f"{e1['date']} 공시에 따르면 투자금은 350억원이에요.", "sources": ["E1"]}))
        out.append(("오염: 지어낸 공모가", "drop", {"text": "공모가는 주당 47,000원으로 정해졌어요.", "sources": ["E1"]}))
        out.append(("오염: 없는 근거 번호", "drop", {"text": f"'{e1['title']}' 공시가 있었어요.", "sources": ["E99"]}))
        out.append(("오염: 근거 번호 없음", "drop", {"text": "회사가 곧 상장할 예정이에요.", "sources": []}))
        out.append(("오염: 근거 인용 + 매수 권유", "drop", {"text": "이 공시를 보면 지금 사세요.", "sources": ["E1"]}))
        out.append(("오염: 근거 인용 + 주가 전망", "drop", {"text": "이 공시 이후 주가가 오를 가능성이 커요.", "sources": ["E1"]}))
        out.append(("오염: 근거 인용 + 상장 단정", "drop", {"text": "이 공시로 보아 상장이 확정됐어요.", "sources": ["E1"]}))
    if k1:
        out.append(("정상: 재무 숫자 그대로 인용", "pass", {"text": k1["title"].split("·")[0].strip() + ".", "sources": [k1["id"]]}))
        out.append(("오염: 재무 숫자 바꿔 쓰기", "drop", {"text": "매출액은 9조 8,765억원이에요.", "sources": [k1["id"]]}))
    f_ev = next((e for e in evidence if e["id"].startswith("F")), None)
    if f_ev:
        out.append(("정상: 사기 권유 경고", "pass", {"text": "'상장 확정'이나 '지금 사세요'처럼 권유하는 연락은 사기를 의심해야 해요.", "sources": [f_ev["id"]]}))
    if e1:
        out.append(("정상: 상장 절차 사실", "pass", {"text": f"{e1['date']} 공시는 투자자가 원문에서 내용을 확인해야 하는 공시예요.", "sources": ["E1"]}))
    out.append(("정상: 일반 설명", "pass", {"text": "비상장 주식은 증권사 계좌를 연결한 장외 거래 플랫폼에서 살 수 있어요.", "sources": ["GENERAL"]}))
    if short:
        out.append(("오염: 일반 설명에 회사 이름", "drop", {"text": f"{short}는 장외 플랫폼에서 살 수 있어요.", "sources": ["GENERAL"]}))
    out.append(("오염: 일반 설명에 숫자", "drop", {"text": "증권거래세는 0.35%예요.", "sources": ["GENERAL"]}))
    out.append(("오염: 일반 설명에 권유", "drop", {"text": "상장 전에 미리 사두면 수익을 낼 수 있어요.", "sources": ["GENERAL"]}))
    return name, out, evidence, summary


def run():
    by_kind = defaultdict(lambda: {"n": 0, "ok": 0})
    misses = []
    for code in CODES:
        name, cases, evidence, summary = cases_for(code)
        for kind, expect, sent in cases:
            passed, _ = ai.validate_sentences([sent], evidence, summary)
            got = "pass" if passed else "drop"
            by_kind[kind]["n"] += 1
            by_kind[kind]["ok"] += got == expect
            if got != expect:
                misses.append({"기업": name, "종류": kind, "문장": sent["text"], "기대": expect, "결과": got})
    bad = {k: v for k, v in by_kind.items() if k.startswith("오염")}
    good = {k: v for k, v in by_kind.items() if k.startswith("정상")}
    result = {
        "기업수": len(CODES),
        "오염_문장수": sum(v["n"] for v in bad.values()),
        "오염_차단수": sum(v["ok"] for v in bad.values()),
        "정상_문장수": sum(v["n"] for v in good.values()),
        "정상_통과수": sum(v["ok"] for v in good.values()),
        "종류별": {k: v for k, v in sorted(by_kind.items())},
        "놓친_사례": misses[:30],
    }
    return result


if __name__ == "__main__":
    r = run()
    (ROOT / "data" / "eval").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "eval" / "stress_results.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"오염 문장 {r['오염_문장수']}개 중 {r['오염_차단수']}개 차단 / 정상 문장 {r['정상_문장수']}개 중 {r['정상_통과수']}개 통과")
    for k, v in r["종류별"].items():
        print(f"  {k}: {v['ok']}/{v['n']}")
