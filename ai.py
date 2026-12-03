"""
AI 브리핑 모듈 (Gemini) — 교수님 조언에 따른 역할 분리

  [Gemini]  ① 질문 의도 파악 (기업·기간·공시 유형)
  [규칙]    ② DART 기업·공시 조회, 분류, 건수 계산      ← 사실은 여기서만 나옴
  [Gemini]  ③ 근거 목록 '안에서만' 답변 문장 구성 (문장마다 근거 번호)
            근거: C 기업개황(DART) · S 최근 이슈(언론) · E 공시(DART) · P 거래 플랫폼(직접 확인) · F 투자 가이드
  [규칙]    ④ 검증: 근거 번호가 없거나 틀린 문장, 근거에 없는 숫자가 들어간 문장은 버림
  [규칙]    ⑤ 대체: Gemini 키가 없거나 실패·검증 탈락 시 → 규칙 브리핑(dart.build_briefing)

AI는 문장만 만들고, 기업·공시·날짜·건수 같은 사실은 모두 DART 결과와 규칙이 정합니다.
"""
from __future__ import annotations

import json
import re

import requests

import dart

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]  # 무료 등급 모델 (앞에서부터 시도)
TIMEOUT = 40
MAX_EVIDENCE = 15
CATEGORY_NAMES = [c[0] for c in dart.CATEGORIES] + [dart.OTHER[0]]
PERIODS = [90, 180, 365, 730]


class AIError(Exception):
    """Gemini 호출·응답 문제 (이 오류가 나면 규칙 브리핑으로 대체)"""


# ---------------------------------------------------------------------------
# Gemini 호출
# ---------------------------------------------------------------------------
def call_gemini(prompt: str, api_key: str, models: list[str] | None = None) -> dict:
    """Gemini에 JSON 형식 답을 요청합니다. 모델이 안 되면 다음 모델을 시도합니다."""
    if not api_key:
        raise AIError("Gemini API 키가 설정되지 않았어요.")
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }
    last_error = "Gemini 응답을 받지 못했어요."
    for model in models or DEFAULT_MODELS:
        try:
            resp = requests.post(GEMINI_URL.format(model=model), json=body, timeout=TIMEOUT,
                                 headers={"x-goog-api-key": api_key, "Content-Type": "application/json"})
        except requests.RequestException:
            last_error = "Gemini 서버에 연결하지 못했어요."
            continue
        if resp.status_code == 429:
            last_error = "Gemini 무료 사용 한도를 넘었어요. 잠시 후 다시 시도해 주세요."
            continue
        if resp.status_code in (400, 401, 403):
            raise AIError("Gemini API 키를 확인해 주세요.")
        if resp.status_code != 200:
            last_error = f"Gemini 오류({resp.status_code})"
            continue
        try:
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            return parse_json(text)
        except (KeyError, IndexError, ValueError):
            last_error = "Gemini 응답 형식이 올바르지 않아요."
            continue
    raise AIError(last_error)


def parse_json(text: str) -> dict:
    """```json ... ``` 처럼 감싸져 와도 JSON만 꺼냅니다."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("JSON 없음")
    return json.loads(m.group(0))


# ---------------------------------------------------------------------------
# ① 의도 파악
# ---------------------------------------------------------------------------
INTENT_PROMPT = """너는 비상장 주식 정보 서비스의 '질문 분석기'야. 사용자의 질문에서 아래 세 가지만 뽑아 JSON으로 답해.
- company: 질문에 나온 기업 이름 1개 (없으면 빈 문자열). 기업명은 질문에 쓰인 그대로 적고, 지어내지 마.
- days: 조회 기간(일). 90, 180, 365, 730 중 가장 가까운 값. 언급이 없으면 365.
- categories: 사용자가 관심 있는 공시 유형. 아래 목록에서만 고르고, 특정 유형 언급이 없으면 빈 배열.
  {categories}

출력 예: {{"company": "컬리", "days": 365, "categories": ["자금조달·지분 희석"]}}

질문: {question}"""


def parse_intent_ai(question: str, api_key: str, models=None) -> dict:
    raw = call_gemini(INTENT_PROMPT.format(categories=", ".join(CATEGORY_NAMES), question=question),
                      api_key, models)
    return normalize_intent(raw, question)


def normalize_intent(raw: dict, question: str) -> dict:
    """AI가 준 의도 값을 검사·정리합니다. (목록 밖 값은 버림)"""
    company = str(raw.get("company", "") or "").strip()
    # 질문에 실제로 없는 기업명은 받지 않음 (AI가 지어낸 이름 차단)
    if company and dart._normalize(company) not in dart._normalize(question):
        company = ""
    try:
        days = int(raw.get("days", 365))
    except (TypeError, ValueError):
        days = 365
    days = min(PERIODS, key=lambda p: abs(p - days))
    cats = [c for c in raw.get("categories", []) or [] if c in CATEGORY_NAMES]
    return {"company": company, "days": days, "categories": cats}


# 규칙으로 의도 파악 (Gemini를 못 쓸 때)
_PERIOD_RULES = [(r"(3|삼)\s*개월|분기", 90), (r"(6|육)\s*개월|반년", 180),
                 (r"(2|두)\s*년|24\s*개월", 730), (r"(1|한)\s*년|12\s*개월|올해", 365)]
_CATEGORY_RULES = {
    "상장·공모 준비": ["상장", "ipo", "공모", "청약", "증권신고서"],
    "자금조달·지분 희석": ["유상증자", "증자", "전환사채", "cb", "bw", "자금조달", "희석"],
    "최대주주·지분 변동": ["최대주주", "지분", "대주주", "주주 변동"],
    "위험 신호": ["위험", "소송", "횡령", "배임", "부도", "리스크"],
    "합병·분할·영업양수도": ["합병", "분할", "인수", "양수", "양도", "주식교환"],
    "정기·감사 보고": ["감사보고서", "사업보고서", "실적", "재무", "분기보고서"],
}


def parse_intent_rule(question: str, known_names: list[str]) -> dict:
    q = question.lower()
    company = ""
    for name in sorted(known_names, key=len, reverse=True):  # 긴 이름부터 (예: '컬리' < '마켓컬리')
        if name and dart._normalize(name) in dart._normalize(question):
            company = name
            break
    days = 365
    for pattern, d in _PERIOD_RULES:
        if re.search(pattern, q):
            days = d
            break
    cats = [cat for cat, words in _CATEGORY_RULES.items() if any(w in q for w in words)]
    return {"company": company, "days": days, "categories": cats}


# ---------------------------------------------------------------------------
# ② 근거 공시 목록 만들기 (규칙)
# ---------------------------------------------------------------------------
def build_evidence(briefing: dict, categories: list[str]) -> list[dict]:
    """질문과 관련된 공시만 골라 E1, E2... 번호를 붙입니다. (최신순, 최대 15건)"""
    groups = briefing["groups"]
    picked_cats = [c for c in categories if c in groups] or list(groups)
    items = [d for c in picked_cats for d in groups[c]]
    items.sort(key=lambda d: d.get("rcept_dt", ""), reverse=True)
    return [{"id": f"E{i}", "date": d["date"], "title": d.get("report_nm", "").strip(),
             "category": d["category"], "url": d["url"]}
            for i, d in enumerate(items[:MAX_EVIDENCE], start=1)]


def build_context(company: dict, stock: dict | None = None, faqs: list[dict] | None = None) -> list[dict]:
    """
    공시 말고도 이미 모아 둔 '출처 있는' 자료를 근거로 만듭니다. (12/03 개선: AI 브리핑이 부실하다는 피드백)
      C1 기업개황 (DART)            S1 최근 이슈 (언론 보도, 종목 카드)
      P1 거래 플랫폼·주권 (직접 확인)  F1.. 투자 가이드 (주의할 점)
    """
    ctx = []
    if company:
        parts = [f"회사명 {company.get('corp_name', '')}"]
        if company.get("ceo_nm"):
            parts.append(f"대표 {company['ceo_nm']}")
        if company.get("est_dt"):
            parts.append(f"설립 {dart.fmt_date(company['est_dt'])}")
        parts.append(dart.CORP_CLS.get(company.get("corp_cls", ""), "상장 구분 정보 없음"))
        if company.get("hm_url"):
            parts.append(f"홈페이지 {company['hm_url']}")
        ctx.append({"id": "C1", "date": "", "category": "기업개황(DART)", "title": " · ".join(parts),
                    "url": "https://dart.fss.or.kr"})
    if stock:
        ctx.append({"id": "S1", "date": stock.get("확인일", ""), "category": f"최근 이슈({stock.get('출처명', '언론 보도')})",
                    "title": f"{stock.get('한줄소개', '')} · {stock.get('단계', '')} · {stock.get('최근이슈', '')}",
                    "url": stock.get("출처URL", "")})
        plat = stock.get("거래플랫폼") or "확인된 거래 플랫폼 없음"
        detail = " · ".join(x for x in [stock.get("주권구분", ""), stock.get("플랫폼비고", "")] if x)
        ctx.append({"id": "P1", "date": stock.get("플랫폼확인일", ""),
                    "category": f"거래 플랫폼({stock.get('플랫폼확인방법', '확인')})",
                    "title": f"등록 플랫폼: {plat}" + (f" · {detail}" if detail else ""), "url": ""})
    for i, f in enumerate(faqs or [], start=1):
        ctx.append({"id": f"F{i}", "date": f.get("확인일", ""), "category": f"투자 가이드({f.get('출처명', '')})",
                    "title": f"{f['질문']} → {f['답변']}", "url": f.get("출처URL", "")})
    return ctx


# ---------------------------------------------------------------------------
# ③ 답변 문장 구성 (Gemini)
# ---------------------------------------------------------------------------
ANSWER_PROMPT = """너는 개인투자자에게 비상장 기업 정보를 브리핑하는 작성자야.
반드시 아래 [근거]와 [집계]에 있는 정보만 사용해서 사용자 질문에 한국어로 답해.

근거 종류: C=기업개황(DART), S=최근 이슈(언론 보도), E=DART 공시, P=거래 플랫폼·주권(직접 확인), F=투자 가이드

답변 순서 (질문이 특정 내용만 물으면 그 부분만 답해):
 ① 회사 소개 한 문장 (C, S) → ② 상장·투자 진행 상황 (S) → ③ 핵심 공시 (E, 중요한 것부터)
 → ④ 일반 투자자가 장외에서 살 수 있는지 (P) → ⑤ 주의할 점 (F, E)

규칙:
1. 모든 문장의 sources에 근거 번호(C1, S1, E1, P1, F1...)를 1개 이상 넣어. [집계]만 근거로 하는 문장은 1개까지만 쓰고 sources는 ["SUMMARY"].
2. 공시(E)를 말할 때는 날짜와 공시 제목을 함께 써.
3. 근거에 없는 사실, 숫자, 금액, 전망, 이유는 지어내지 마. 공시 제목만으로 알 수 없는 금액·조건은 "원문에서 확인"이라고 써.
4. 매수·매도 권유, 주가 예측, "좋은 투자처" 같은 평가는 하지 마.
5. 4~7문장, 쉬운 말로. 정보가 없는 문장은 쓰지 마.
6. 언론 보도(S)는 "보도에 따르면"처럼 출처 성격을 드러내.

출력 형식(JSON): {{"sentences": [{{"text": "문장", "sources": ["C1", "E2"]}}]}}

[질문] {question}
[집계] {summary}
[근거]
{evidence}"""


def compose_answer_ai(question: str, summary: dict, evidence: list[dict], api_key: str, models=None) -> list[dict]:
    ev_text = "\n".join(f"{e['id']} | {e['date'] or '-'} | {e['category']} | {e['title']}" for e in evidence) or "(없음)"
    raw = call_gemini(ANSWER_PROMPT.format(question=question, summary=json.dumps(summary, ensure_ascii=False),
                                           evidence=ev_text), api_key, models)
    return raw.get("sentences", []) if isinstance(raw, dict) else []


# ---------------------------------------------------------------------------
# ④ 검증
# ---------------------------------------------------------------------------
_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def _numbers(text: str) -> set[str]:
    """문장 속 숫자를 꺼냅니다. (2026.05.06 → 2026, 05, 06 / 1,200 → 1200)"""
    out = set()
    for n in _NUM.findall(text):
        n = n.replace(",", "")
        out.update(p.lstrip("0") or "0" for p in n.split("."))
    return out


def validate_sentences(sentences: list[dict], evidence: list[dict], summary: dict) -> tuple[list[dict], list[str]]:
    """
    통과 조건: ① 근거 번호가 1개 이상 ② 모든 번호가 실제 근거 목록에 있음
              ③ 문장 속 숫자가 모두 근거(제목·날짜) 또는 집계 값에 들어 있음
              ④ 집계만 근거로 한 문장은 1개까지 (12/03: AI가 공시 인용 없이 집계만 반복한 문제)
              ⑤ 집계 숫자는 집계(SUMMARY) 문장에서만 허용
    돌려주는 값: (통과한 문장들, 버린 이유 목록)
    """
    ev = {e["id"]: e for e in evidence}
    summary_nums = _numbers(json.dumps(summary, ensure_ascii=False))
    period_nums = _numbers(str(summary.get("조회기간", "")))
    passed, dropped = [], []
    for s in sentences:
        text = str(s.get("text", "")).strip()
        sources = [str(x).strip() for x in (s.get("sources") or [])]
        if not text:
            continue
        if not sources:
            dropped.append(f"근거 없음: {text}")
            continue
        if any(x != "SUMMARY" and x not in ev for x in sources):
            dropped.append(f"없는 근거 번호: {text}")
            continue
        # 집계 숫자(건수 등)는 집계 문장에서만 허용, 다른 문장은 인용한 근거의 숫자와 조회 기간 표현만 허용
        # (12/03: '공모가 3만 원'처럼 지어낸 금액이 공시 건수 3과 우연히 겹쳐 통과하던 빈틈)
        allowed = set(summary_nums) if "SUMMARY" in sources else set(period_nums)
        for x in sources:
            if x in ev:
                allowed |= _numbers(" ".join(str(ev[x].get(k, "")) for k in ("title", "date", "category")))
        extra = _numbers(text) - allowed
        if extra:
            dropped.append(f"근거에 없는 숫자({', '.join(sorted(extra))}): {text}")
            continue
        cited = [x for x in sources if x in ev]
        if not cited and any(p["summary"] and not p["sources"] for p in passed):
            dropped.append(f"집계만 반복(공시 인용 없음): {text}")
            continue
        passed.append({"text": text, "sources": cited, "summary": "SUMMARY" in sources})
    return passed, dropped


# ---------------------------------------------------------------------------
# 전체 흐름
# ---------------------------------------------------------------------------
def make_summary(briefing: dict, company: dict, days: int) -> dict:
    return {
        "기업": company.get("corp_name", ""),
        "상장구분": dart.CORP_CLS.get(company.get("corp_cls", ""), ""),
        "조회기간_일": days,
        "조회기간": f"최근 {days // 365}년" if days % 365 == 0 else f"최근 {days}일",  # '최근 1년' 같은 표현의 숫자 허용
        "전체공시_건수": briefing["total"],
        "분류별_건수": briefing["counts"],
    }


def answer(question: str, company: dict, disclosures: list[dict], intent: dict,
           api_key: str, models=None, stock: dict | None = None, faqs: list[dict] | None = None) -> dict:
    """
    DART 조회 결과로 답을 만듭니다.
    mode: 'ai'   → Gemini가 문장을 쓰고 검증을 통과함
          'rule' → 규칙 브리핑 (reason에 이유)
    """
    briefing = dart.build_briefing(company, disclosures, intent["days"])
    context = build_context(company, stock, faqs)
    evidence = context + build_evidence(briefing, intent["categories"])
    summary = make_summary(briefing, company, intent["days"])
    result = {"briefing": briefing, "evidence": evidence, "context": context, "intent": intent, "dropped": []}

    if not api_key:
        return {**result, "mode": "rule", "reason": "Gemini API 키가 없어 규칙 브리핑으로 답했어요."}
    try:
        sentences = compose_answer_ai(question, summary, evidence, api_key, models)
    except AIError as e:
        return {**result, "mode": "rule", "reason": f"{e} 규칙 브리핑으로 답했어요."}

    passed, dropped = validate_sentences(sentences, evidence, summary)
    result["dropped"] = dropped
    if not passed:
        return {**result, "mode": "rule", "reason": "AI 문장이 근거 검증을 통과하지 못해 규칙 브리핑으로 답했어요."}
    if evidence and not any(p["sources"] for p in passed):
        return {**result, "mode": "rule", "reason": "AI 문장이 근거를 하나도 인용하지 않아 규칙 브리핑으로 답했어요."}
    return {**result, "mode": "ai", "sentences": passed, "reason": ""}
