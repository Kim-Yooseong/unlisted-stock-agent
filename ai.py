"""
AI 브리핑 모듈 (Gemini) — 교수님 조언에 따른 역할 분리

  [Gemini]  ① 질문 의도 파악 (기업·기간·공시 유형)
  [규칙]    ② DART 기업·공시 조회, 분류, 건수 계산      ← 사실은 여기서만 나옴
  [Gemini]  ③ 근거 공시 목록 '안에서만' 답변 문장 구성 (문장마다 근거 번호)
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


# ---------------------------------------------------------------------------
# ③ 답변 문장 구성 (Gemini)
# ---------------------------------------------------------------------------
ANSWER_PROMPT = """너는 개인투자자에게 비상장 기업의 DART 공시를 설명하는 브리핑 작성자야.
반드시 아래 [근거 공시]와 [집계]에 있는 정보만 사용해서 사용자 질문에 한국어로 답해.

규칙:
1. [집계]만 근거로 쓰는 문장은 첫 문장 1개만 허용해. 그 문장의 sources는 ["SUMMARY"].
2. 나머지 문장은 반드시 특정 근거 공시를 다뤄. 그 공시의 날짜와 제목(무슨 공시인지)을 문장에 쓰고, sources에 그 공시 번호(E1, E2...)를 넣어.
3. 중요한 공시부터 다뤄: 위험 신호 > 상장·공모 준비 > 자금조달·지분 희석 > 최대주주·지분 변동 > 합병·분할 > 정기·감사 보고. 정기보고서는 가장 최근 1건만.
4. 문장마다 그 공시가 투자자에게 왜 확인할 만한지 한 마디 덧붙여도 돼. 단, 공시 제목·날짜·분류에 없는 사실, 숫자, 금액, 전망, 이유는 지어내지 마. 금액이나 조건은 "원문에서 확인"이라고 써.
5. 매수·매도 권유, 주가 예측, "좋은 투자처" 같은 평가는 하지 마.
6. 3~6문장, 쉬운 말로. "원문을 확인하라"는 말만 있는 문장처럼 정보가 없는 문장은 쓰지 마.
7. 질문과 관련된 공시가 없으면 그 사실을 SUMMARY 근거로 한 문장으로 말해.

출력 형식(JSON): {{"sentences": [{{"text": "문장", "sources": ["E1"]}}]}}

[질문] {question}
[집계] {summary}
[근거 공시]
{evidence}"""


def compose_answer_ai(question: str, summary: dict, evidence: list[dict], api_key: str, models=None) -> list[dict]:
    ev_text = "\n".join(f"{e['id']} | {e['date']} | {e['category']} | {e['title']}" for e in evidence) or "(없음)"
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
    돌려주는 값: (통과한 문장들, 버린 이유 목록)
    """
    ev = {e["id"]: e for e in evidence}
    summary_nums = _numbers(json.dumps(summary, ensure_ascii=False))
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
        allowed = set(summary_nums)
        for x in sources:
            if x in ev:
                allowed |= _numbers(ev[x]["title"] + " " + ev[x]["date"])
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
           api_key: str, models=None) -> dict:
    """
    DART 조회 결과로 답을 만듭니다.
    mode: 'ai'   → Gemini가 문장을 쓰고 검증을 통과함
          'rule' → 규칙 브리핑 (reason에 이유)
    """
    briefing = dart.build_briefing(company, disclosures, intent["days"])
    evidence = build_evidence(briefing, intent["categories"])
    summary = make_summary(briefing, company, intent["days"])
    result = {"briefing": briefing, "evidence": evidence, "intent": intent, "dropped": []}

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
        return {**result, "mode": "rule", "reason": "AI 문장이 근거 공시를 하나도 인용하지 않아 규칙 브리핑으로 답했어요."}
    return {**result, "mode": "ai", "sentences": passed, "reason": ""}
