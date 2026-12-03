"""
투자 가이드·리스크 FAQ (data/guide_faq.csv)

- 질문·답변·확인할 점·출처·확인일을 한 줄씩 저장 → 새 질문은 CSV에 한 줄 추가하면 화면과 AI 브리핑에 함께 반영
- AI 브리핑에서 기업 이름 없이 "비통일 주권이 뭐야?"처럼 물으면 키워드로 FAQ를 찾아 답함
  (AI가 지어내지 않고, 출처가 있는 FAQ 문장을 그대로 보여줌)
"""
from __future__ import annotations

import csv
from pathlib import Path

FAQ_FILE = Path(__file__).parent / "data" / "guide_faq.csv"


def load_faq(path: Path | None = None) -> list[dict]:
    with open(path or FAQ_FILE, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _norm(text: str) -> str:
    return (text or "").replace(" ", "").lower()


def search_faq(question: str, faqs: list[dict], top: int = 2) -> list[dict]:
    """
    질문에 들어 있는 키워드 수로 FAQ를 고릅니다.
    점수 = 키워드 일치 수(긴 키워드일수록 가중) / 점수가 0이면 돌려주지 않음
    """
    q = _norm(question)
    # 긴 키워드부터 찾고, 찾은 부분은 지워서 짧은 키워드가 다시 걸리지 않게 함
    # (예: '비통일주권' 안의 '통일주권'이 '통일 주권' FAQ에 잘못 걸리는 문제)
    all_keywords = sorted({_norm(k) for f in faqs for k in f.get("키워드", "").split(",") if len(_norm(k)) >= 2},
                          key=len, reverse=True)
    matched = set()
    for k in all_keywords:
        if k in q:
            matched.add(k)
            q = q.replace(k, "■")
    scored = []
    for item in faqs:
        score = 0.0
        for kw in item.get("키워드", "").split(","):
            k = _norm(kw)
            if k in matched:
                score += 1 + len(k) / 10
        if score > 0:
            scored.append((score, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:top]]


def by_id(faqs: list[dict], faq_id: str) -> dict | None:
    return next((f for f in faqs if f["id"] == faq_id), None)
