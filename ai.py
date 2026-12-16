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
import time

import requests

import dart
import checklist

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]  # 무료 등급 모델 (앞에서부터 시도)
TIMEOUT = 40
RETRY_WAIT = 2  # 5xx 응답 후 다시 시도하기 전 기다리는 시간(초)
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
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json",
                             "thinkingConfig": {"thinkingLevel": "low"}},
    }
    # 12/16: 의도 파악·근거 안 문장 쓰기는 깊은 추론이 필요 없어 '생각' 단계를 낮춤 → 응답 시간 단축.
    #        이 설정을 모르는 모델이면(400) 설정을 빼고 같은 모델로 다시 시도
    last_error = "Gemini 응답을 받지 못했어요."
    # 설정한 모델 다음에 기본 모델들도 차례로 시도 (중복 제거)
    order = list(dict.fromkeys(list(models or []) + DEFAULT_MODELS))
    for model in order:
        for attempt in range(3):  # 서버가 바쁠 때(5xx)는 잠깐 쉬고 한 번 더 / 설정 거절(400)이면 설정 빼고 다시
            try:
                resp = requests.post(GEMINI_URL.format(model=model), json=body, timeout=TIMEOUT,
                                     headers={"x-goog-api-key": api_key, "Content-Type": "application/json"})
            except requests.RequestException:
                last_error = "AI(Gemini) 서버에 연결하지 못했어요."
                break
            if resp.status_code == 400 and "thinkingConfig" in body["generationConfig"]:
                body["generationConfig"].pop("thinkingConfig")
                continue
            if resp.status_code in (500, 502, 503, 504):
                last_error = (f"AI(Gemini) 서버가 일시적으로 바빠요({resp.status_code}). "
                              "구글 쪽 문제라 잠시 후 다시 물어보면 대부분 해결돼요.")
                if attempt < 2:
                    time.sleep(RETRY_WAIT)
                    continue
                break
            if resp.status_code == 429:
                last_error = "AI(Gemini) 무료 사용 한도를 잠시 넘었어요. 1분쯤 뒤에 다시 물어보세요."
                break
            if resp.status_code in (400, 401, 403):
                raise AIError("Gemini API 키를 확인해 주세요.")
            if resp.status_code != 200:
                last_error = f"AI(Gemini) 오류({resp.status_code})"
                break
            try:
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return parse_json(text)
            except (KeyError, IndexError, ValueError):
                last_error = "AI(Gemini) 응답 형식이 올바르지 않아요."
                break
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


def build_fin_evidence(fins: list[dict] | None) -> list[dict]:
    """DART 재무 주요계정 → K1, K2 (숫자는 계산된 문자열 그대로)"""
    import financials
    return [{"id": f"K{i}", "date": "", "category": f"재무(DART {f['report']})", "title": financials.describe(f),
             "url": f["url"]} for i, f in enumerate(fins or [], start=1)]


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


# 공시 제목 키워드 → 투자자에게 뜻하는 것 (앱이 정한 해석 규칙, 숫자 없음)
# (12/03 개선: "견해를 말해봐"에도 공시 나열만 나와, 사실은 그대로 두고 '의미'를 근거 있는 문장으로 쓰게 함)
MEANINGS = [
    (("주식교환", "주식이전"), "주식교환·이전 결정",
     "회사가 다른 회사와 주식을 맞바꾸거나 지주회사를 세우는 등 지배구조를 바꾸는 절차예요. "
     "기존 주주가 어떤 회사 주식을 얼마의 비율로 받게 되는지 원문에서 확인해야 해요."),
    (("합병",), "합병",
     "두 회사가 하나로 합쳐지는 절차예요. 합병 비율에 따라 기존 주식의 가치가 달라질 수 있어요."),
    (("분할",), "분할",
     "회사를 나누는 절차예요. 어떤 사업이 어느 회사로 가는지, 주주가 받는 주식이 무엇인지 확인해야 해요."),
    (("유상증자",), "유상증자",
     "새 주식을 발행해 돈을 모으는 거예요. 주식 수가 늘어 기존 주주 지분이 희석될 수 있고, "
     "발행가격은 회사가 스스로 매긴 가치의 단서가 돼요."),
    (("전환사채", "신주인수권부사채", "교환사채"), "주식으로 바뀔 수 있는 사채",
     "나중에 주식으로 바뀔 수 있는 빚이에요. 전환되면 주식 수가 늘어 지분이 희석될 수 있어요."),
    (("증권신고서(지분증권)", "투자설명서"), "증권신고서(지분증권)",
     "공모로 주식을 팔기 위한 서류예요. 상장이나 공모가 가까워졌다는 신호이고, 공모가 산정 근거가 들어 있어요."),
    (("최대주주",), "최대주주 변경",
     "회사를 지배하는 주주가 바뀌는 공시예요. 경영 방향이 달라질 수 있어요."),
    (("감사보고서",), "감사보고서",
     "외부 회계법인이 재무제표를 검토한 보고서예요. 매출·이익·부채와 감사의견을 확인할 수 있는 핵심 자료예요."),
    (("사업보고서", "반기보고서", "분기보고서"), "정기보고서",
     "회사가 정기적으로 내는 실적 보고서예요. 매출과 이익이 늘고 있는지 확인할 수 있어요."),
    (("소송", "횡령", "배임", "회생", "파산", "부도"), "위험 공시",
     "회사 경영에 큰 영향을 줄 수 있는 사건이에요. 금액과 진행 상황을 원문에서 꼭 확인해야 해요."),
]


def build_meanings(evidence: list[dict]) -> list[dict]:
    """근거로 들어간 공시(E)에 해당하는 해석 규칙만 M1, M2...로 만듭니다."""
    out, seen = [], set()
    for e in evidence:
        if not e["id"].startswith("E"):
            continue
        for keys, label, text in MEANINGS:
            if label not in seen and any(k in e["title"] for k in keys):
                seen.add(label)
                out.append({"id": f"M{len(out) + 1}", "date": "", "category": "공시 해석(앱 규칙)",
                            "title": f"{label}: {text}", "url": ""})
                break
    return out


_OPINION = re.compile(r"견해|의견|어때|어떻게 생각|전망|살까|사도 ?돼|사야|투자해도|괜찮|추천|매수|매도|팔까|오를까|좋은 ?회사")
METRICS = {
    "PER": ("PER(주가수익비율)", "주가 ÷ 주당순이익(EPS)", "주가와 순이익"),
    "PBR": ("PBR(주가순자산비율)", "주가 ÷ 주당순자산(BPS)", "주가와 순자산"),
    "PSR": ("PSR(주가매출비율)", "시가총액 ÷ 매출", "주가와 매출"),
    "EPS": ("EPS(주당순이익)", "순이익 ÷ 주식 수", "순이익"),
    "ROE": ("ROE(자기자본이익률)", "순이익 ÷ 자기자본", "순이익과 자기자본"),
    "시가총액": ("시가총액", "주가 × 주식 수", "주가"),
    "주가": ("주가·장외 가격", "", "주가"),
    "목표가": ("목표 주가", "", "주가"),
    "매출": ("매출", "", "재무제표 숫자"),
    "영업이익": ("영업이익", "", "재무제표 숫자"),
    "순이익": ("순이익", "", "재무제표 숫자"),
}


_BUY = re.compile(r"구매|장외에서|거래돼|거래 ?가능|사려면|살 ?수|어떻게 ?사|어디서 ?사|사는 ?법|사는 ?방법|매수 ?방법|거래하려면|투자하려면|투자 ?방법|투자할 ?수|매입")


# 사기 권유 신호 (12/14 비상장 사기 사례 조사 + 금감원 소비자경보 반영)
_FRAUD_SIGNALS = [
    (re.compile(r"상장 ?(확정|임박)|곧 ?상장|다음 ?달 ?상장|상장 ?된다(며|고|는)|상장한대|상장한다(며|고|는)"),
     "**'상장 확정·임박'**: 상장 여부는 거래소 심사로만 정해져요. 예비심사 청구·증권신고서 공시를 DART에서 직접 확인하세요."),
    (re.compile(r"재매입|원금 ?보장|손실 ?보장|보장해"),
     "**'원금 보장·재매입 약정'**: 제도권 투자에서는 있을 수 없는 약속이에요. 금감원은 이런 약정을 투자사기 신호로 경고했어요."),
    (re.compile(r"무료|공짜|맛보기|나눠 ?준|\d+ ?주 ?(를|을)? ?준"),
     "**'무료 주식·맛보기'**: 주식을 조금 나눠 주며 신뢰를 쌓은 뒤 큰돈을 받는 것이 전형적인 수법이에요."),
    (re.compile(r"\d+ ?배|몇 ?배|따상|대박"),
     "**'몇 배 수익'**: 수익을 약속하는 권유 자체가 위험 신호예요."),
    (re.compile(r"싸게 ?(판|팔|준)|공모가보다 ?(싸|저렴|낮)|할인해"),
     "**'공모가보다 싸게'**: 공모가는 증권신고서로 정해지기 전에는 누구도 알 수 없어요. 미리 싸게 판다는 말 자체가 위험 신호예요."),
    (re.compile(r"(개인|법인|대표|회사) ?(명의 ?)?계좌|계좌로 ?(입금|송금)|입금하|송금하"),
     "**계좌 입금 요구**: 정식 장외 플랫폼 거래는 내 증권사 계좌로 결제돼요. 개인·법인 계좌로 돈을 보내라는 것은 위험 신호예요."),
    (re.compile(r"업체|투자회사|인베스트|파트너스|문자|전화|연락|카톡|리딩방|권유"),
     "**판매자 확인**: 파는 곳이 금융당국 인가·등록 업체인지 금융소비자정보포털 '파인'에서 확인하세요. "
     "장외 거래는 증권사 계좌로 결제되는 플랫폼(Npay·서울거래·K-OTC)에서만 하세요."),
]
FRAUD_SOURCE = "출처: 금융감독원 소비자경보(비상장주식 '상장 임박' 투자사기) · 피해 상담 금감원 ☎1332"


def fraud_signals(question: str) -> list[str]:
    return [msg for pat, msg in _FRAUD_SIGNALS if pat.search(question)]


def fraud_notice(question: str, strict: bool = True) -> str:
    """
    질문 속 사기 권유 신호를 규칙으로 찾아 경고 문구를 만듭니다. (AI 판단 아님, 신호가 없으면 빈 문자열)
    strict=True(질문): '사기 의심' 질문일 때만 경고 — "무신사 문자 알림 받으려면?"처럼 '문자'·'업체' 한 단어만 있는 평범한 질문은 제외
    strict=False(받은 권유 메시지를 붙여 넣은 경우): 신호가 하나라도 있으면 경고
    """
    hits = fraud_signals(question)
    if not hits or (strict and question_topic(question) != "fraud"):
        return ""
    return ("🚨 **투자사기 권유에 자주 쓰이는 표현을 찾았어요** (규칙 검사, 투자 판단 아님)\n\n"
            + "\n".join(f"- {h}" for h in hits) + f"\n\n{FRAUD_SOURCE}")


def question_topic(question: str) -> str:
    # 사기 신호가 2개 이상이거나, 권유 문구(상장 확정·원금 보장 등)가 있으면 '사기 의심' 질문
    hits = fraud_signals(question)
    if len(hits) >= 2 or any(h.startswith(("**'상장", "**'원금", "**'무료", "**'공모가")) for h in hits):
        return "fraud"
    """질문의 초점: 'buy'(구매 방법·가능 여부) / 'opinion'(의견·전망) / 'general'"""
    if _BUY.search(question):
        return "buy"
    if _OPINION.search(question):
        return "opinion"
    return "general"


def buy_guide(corp_name: str, stock: dict | None, platforms: list[dict]) -> str:
    """구매 방법 질문에 대한 규칙 안내 (종목 카드의 직접 확인 결과 + 플랫폼 목록)"""
    links = " · ".join(f"[{p['name']}]({p['url']})" for p in platforms)
    if stock:
        plat = stock.get("거래플랫폼") or "없음"
        note = " · ".join(x for x in [stock.get("주권구분", ""), stock.get("플랫폼비고", "")] if x)
        status = (f"**{corp_name}의 장외 등록 현황**: {plat}" + (f" ({note})" if note else "")
                  + f" — {stock.get('플랫폼확인방법', '')}, 확인일 {stock.get('플랫폼확인일', '')}")
    elif ranks := checklist.market_rows(corp_name):
        seen = " · ".join(f"{r['플랫폼']} {r['지표'].split(' (')[0]} {r['순위']}위"
                          + (f" ({r['값']})" if r.get("값") and not r.get("단위") else "") for r in ranks)
        status = (f"**{corp_name}**은(는) 종목 카드에는 없지만 **시장 현황**에서 확인됐어요: {seen} "
                  f"— {ranks[0].get('확인방법', '')}, 확인일 {ranks[0].get('확인일', '')}. 가격·조건은 플랫폼에서 직접 확인하세요.")
    else:
        status = (f"**{corp_name}**은(는) 이 서비스의 종목 카드에 없어 **장외 플랫폼 등록 여부를 확인하지 못했어요.** "
                  "아래 플랫폼에서 기업 이름으로 직접 검색해 보세요.")
    return (f"🛒 **비상장 주식을 사는 일반적인 방법**\n\n{status}\n\n"
            f"1. 장외 거래 플랫폼에서 기업을 검색해요: {links}\n"
            "2. 플랫폼과 연결된 **증권사 계좌**를 만들어 연결해요 (플랫폼마다 제휴 증권사가 달라요).\n"
            "3. **통일 주권**인지 확인해요. 비통일 주권이면 플랫폼 거래가 막혀 있을 수 있어요.\n"
            "4. Npay '전문종목'은 **전문투자자만** 살 수 있어요.\n"
            "5. 같은 기업도 플랫폼마다 가격이 달라요. 여러 곳의 호가를 비교하세요.\n"
            "6. 개인 간 직거래, 리딩방·문자 권유, '곧 상장' 같은 말은 **사기 가능성**부터 의심하세요.\n\n"
            "자세한 내용은 **투자 가이드** 메뉴의 '장외 거래 플랫폼은 무엇이 다른가요?'를 참고하세요.")


def question_notices(question: str, briefing: dict, fins: list[dict] | None = None) -> list[str]:
    """
    AI가 근거만으로는 답할 수 없는 질문 유형에, 이유를 구체적으로 알려주는 안내문(규칙)을 만듭니다.
      - 의견·전망·매수 여부 → 의견은 드리지 않고 판단에 필요한 사실·의미를 정리한다고 안내
      - PER·주가 같은 지표 → 왜 계산할 수 없는지(주가 없음 / 재무 숫자 미수집 / 적자면 의미 없음)
    """
    q = question.upper()
    notes = []
    if question_topic(question) == "opinion":
        notes.append("🙅 **투자 의견(사라·팔아라)이나 주가 전망은 드리지 않아요.** "
                     "대신 판단에 필요한 사실과 그 사실이 뜻하는 점을 근거와 함께 정리했어요. "
                     "아래 **투자 전 체크리스트**도 함께 확인해 보세요.")
    asked = [k for k in METRICS if k.upper() in q]
    if fins and set(asked) <= {"매출", "영업이익", "순이익"}:
        asked = []  # 재무 숫자가 있으면 AI가 K 근거로 답하므로 안내 불필요
    if asked:
        names = ", ".join(METRICS[k][0] for k in asked)
        formulas = " · ".join(f"{METRICS[k][0]} = {METRICS[k][1]}" for k in asked if METRICS[k][1])
        needs_price = any("주가" in METRICS[k][2] for k in asked)
        reasons = []
        if needs_price:
            reasons.append("비상장 기업은 **거래소 주가가 없어요.** 장외 가격(Npay·서울거래·38 등)은 플랫폼마다 다르고, "
                           "이 서비스는 약관 때문에 장외 가격을 자동으로 모으지 않아요")
        import financials
        fin = (fins or [None])[-1]  # 가장 최신 보고서
        ni = fin["values"].get("당기순이익", (None, None))[0] if fin else None
        if fin and ni is not None:
            if any(k in asked for k in ("PER", "EPS", "ROE")):
                if ni < 0:
                    reasons.append(f"DART 재무 기준 당기순이익이 **{financials.eok(ni)}(적자)**예요 ({fin['report']}). "
                                   "순이익이 적자면 PER은 음수가 되어 **의미가 없어요.** 이럴 땐 매출 성장률이나 PSR을 더 많이 봐요")
                else:
                    reasons.append(f"순이익은 DART에서 확인돼요: **{financials.eok(ni)}** ({fin['report']}, {fin['this_label']}). "
                                   "하지만 주가가 없어 PER은 계산할 수 없어요")
            if not needs_price:
                reasons.append(f"재무 숫자는 아래 답변과 공시 브리핑의 **재무 실적**에서 확인할 수 있어요 ({fin['report']})")
        else:
            reasons.append("이 회사는 사업·분기보고서를 내지 않아(감사보고서만 제출) **DART 재무 API로 숫자를 받을 수 없어요.** "
                           "감사보고서 원문의 손익계산서에서 직접 확인해야 해요")
            if any(k in asked for k in ("PER", "EPS", "ROE")):
                reasons.append("순이익이 **적자**인 회사는 PER이 음수가 되어 의미가 없어요. 이럴 땐 매출 성장률이나 PSR을 더 많이 봐요")
        reports = [d for d in briefing.get("groups", {}).get("정기·감사 보고", [])]
        where = (f"가장 최근 보고서 [{reports[0]['report_nm'].strip()} ({reports[0]['date']})]({reports[0]['url']})의 "
                 "손익계산서·재무상태표에서 직접 확인할 수 있어요.") if reports else \
                "이 기간에는 감사보고서·정기보고서가 없어 재무 숫자를 확인할 공시도 없어요."
        notes.append(f"📐 **{names}은(는) 지금 계산해 드릴 수 없어요.** "
                     + (f"({formulas}) " if formulas else "")
                     + "".join(f"\n- {r}" for r in reasons) + f"\n- 대신: {where}")
    return notes


# 검증에서 지워진 이유(내부 문구) → 사용자에게 보여줄 쉬운 설명
DROP_REASONS = [
    ("일반 설명에 숫자", "🔢 일반 설명에 숫자(금액·세율·날짜)가 들어가 지웠어요. 숫자는 출처가 있어야 해요."),
    ("일반 설명에 회사 이름", "🏢 일반 설명에 회사 이름이 들어가 지웠어요. 특정 회사에 대한 내용은 DART·종목 카드 근거가 있어야 해요."),
    ("일반 설명에 권유", "🙅 '오를 것', '사세요' 같은 전망·권유 표현이 있어 지웠어요."),
    ("일반 설명 개수", "✂️ 일반 설명은 답변당 3문장까지만 보여줘요."),
    ("근거에 없는 숫자", "🔢 근거 자료에 없는 숫자가 들어가 지웠어요 (AI가 지어냈을 수 있는 숫자)."),
    ("없는 근거 번호", "❓ 존재하지 않는 근거를 인용해서 지웠어요."),
    ("근거 없음", "📎 출처가 없는 문장이라 지웠어요."),
    ("집계만 반복", "🔁 공시 건수만 되풀이하는 문장이라 지웠어요."),
]


def explain_drops(dropped: list[str]) -> list[str]:
    """지워진 문장들의 이유를 중복 없이 쉬운 말로 바꿉니다."""
    out = []
    for d in dropped:
        msg = next((m for key, m in DROP_REASONS if d.startswith(key)), "🧹 검증 규칙에 맞지 않아 지웠어요.")
        if msg not in out:
            out.append(msg)
    return out


def suggest_questions(corp_name: str, topic: str, metric_asked: bool) -> list[str]:
    """이 서비스가 근거를 갖고 답할 수 있는 질문 예시 (답이 부족했을 때 보여줌)"""
    name = re.sub(r"주식회사|\(주\)|㈜", "", corp_name or "").strip() or "컬리"
    if metric_asked:
        qs = [f"{name} 최근 정기보고서·감사보고서 언제 나왔어?", f"{name} 최근 1년 유상증자 공시 있어?",
              f"{name} 투자 전에 확인할 점 알려줘"]
    elif topic == "buy":
        qs = [f"{name} 투자 전에 확인할 점 알려줘", "장외 거래 플랫폼은 뭐가 달라?", "전문종목은 왜 일반인이 못 사?"]
    elif topic == "opinion":
        qs = [f"{name} 투자 전에 확인할 점 알려줘", f"{name} 최근 지분 희석 공시 있어?",
              f"{name} 위험 신호 공시 있어?"]
    else:
        qs = [f"{name} 상장 준비 상황 알려줘", f"{name} 최근 1년 유상증자 공시 있어?", f"{name} 지금 살 수 있어?"]
    return qs


# ---------------------------------------------------------------------------
# ③ 답변 문장 구성 (Gemini)
# ---------------------------------------------------------------------------
ANSWER_PROMPT = """너는 개인투자자에게 비상장 기업 정보를 브리핑하는 작성자야.
반드시 아래 [근거]와 [집계]에 있는 정보만 사용해서 사용자 질문에 한국어로 답해.

근거 종류: C=기업개황(DART), S=최근 이슈(언론 보도), E=DART 공시, P=거래 플랫폼·주권(직접 확인), F=투자 가이드,
          M=공시 해석(그 공시가 투자자에게 뜻하는 것), K=재무 실적(DART 재무제표 주요계정)

답변 순서 (질문이 특정 내용만 물으면 그 부분만 답해):
 ① 회사 소개 한 문장 (C, S) → ② 실적 (K: 매출 증감, 흑자·적자) → ③ 상장·투자 진행 상황 (S) → ③-2 핵심 공시 (E, 중요한 것부터)
 → ④ 일반 투자자가 장외에서 살 수 있는지 (P) → ⑤ 주의할 점 (F, E)
 중요한 공시(E)를 말할 때는 해당하는 M을 함께 인용해 "이 공시는 ~을 뜻해요"처럼 의미를 한 문장으로 풀어 줘.

규칙:
1. 모든 문장의 sources에 근거 번호(C1, S1, E1, P1, F1...)를 1개 이상 넣어. [집계]만 근거로 하는 문장은 1개까지만 쓰고 sources는 ["SUMMARY"].
2. 공시(E)를 말할 때는 날짜와 공시 제목을 함께 써.
3. 근거에 없는 사실, 숫자, 금액, 전망, 이유는 지어내지 마. 공시 제목만으로 알 수 없는 금액·조건은 "원문에서 확인"이라고 써.
4. 매수·매도 권유, 주가 예측, "좋은 투자처" 같은 평가는 하지 마.
5. 4~7문장, 쉬운 말로. 정보가 없는 문장은 쓰지 마.
6. 언론 보도(S)는 "보도에 따르면"처럼 출처 성격을 드러내.
7. 견해·전망·매수 여부를 물어도 의견 대신 사실(E, S, P)과 그 의미(M)로 답해. "근거에 정보가 없다"는 문장은 쓰지 마 (앱이 따로 안내해).
10. 근거가 없어도 되는 '일반 설명'(비상장 주식 구매 절차, 용어 뜻처럼 누구에게나 같은 상식)은 sources를 ["GENERAL"]로 쓰고 3문장까지 허용해.
    일반 설명에는 숫자(금액·세율·날짜·기간), 특정 회사 이름, 특정 회사에 대한 사실, 매수·매도 권유를 절대 넣지 마.
9. 문장 안에 근거 번호(C1, E2, M1 등)나 "M1에 따르면" 같은 말을 쓰지 마. 번호는 sources에만 넣어.
11. 재무 숫자(K)는 적힌 표기 그대로 써 (예: "1조 2,345억원", "+10.5%"). 반올림하거나 다른 단위로 바꾸지 마.
8. PER·주가 같은 지표를 물으면 그 지표 얘기는 하지 말고, 대신 확인할 수 있는 사실(최근 정기·감사보고서 등)을 알려 줘.

출력 형식(JSON): {{"sentences": [{{"text": "문장", "sources": ["C1", "E2"]}}]}}

[질문] {question}
[질문 초점] {focus}
[집계] {summary}
[근거]
{evidence}"""


FOCUS = {
    "buy": "구매 방법·구매 가능 여부. ④ 장외 구매(P, F)를 중심으로 쓰고, 일반적인 구매 절차는 일반 설명(GENERAL)으로 "
           "2~3문장 풀어 줘. 회사 소개는 한 문장 이하, 구매와 관계없는 공시는 쓰지 마. "
           "장외 등록 근거(P)가 없으면 '등록 여부를 확인하지 못했다'고 써.",
    "opinion": "견해·전망. 의견 대신 실적(K), 중요한 사실(E, S, P)과 그 의미(M)를 정리해.",
    "general": "일반 브리핑. 답변 순서를 따라.",
    "fraud": "사기 권유가 의심되는 질문. 매수 여부·상장 여부를 판단하지 말고, 사기 주의 가이드(F)로 권유 수법을 설명하고, "
             "그 회사에 대해 근거로 확인되는 사실(상장 절차 공시가 있는지 E, 장외 거래 조건 P)만 써. "
             "'상장이 확정됐다/안 됐다'고 단정하지 마.",
}


def compose_answer_ai(question: str, summary: dict, evidence: list[dict], api_key: str, models=None) -> list[dict]:
    ev_text = "\n".join(f"{e['id']} | {e['date'] or '-'} | {e['category']} | {e['title']}" for e in evidence) or "(없음)"
    raw = call_gemini(ANSWER_PROMPT.format(question=question, focus=FOCUS[question_topic(question)], summary=json.dumps(summary, ensure_ascii=False),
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


_ID_PHRASE = re.compile(r"\(?(?<![A-Za-z])[CSEPFM]\d{1,2}(?![0-9A-Za-z])\)?\s*(에 따르면|에 의하면|에서|에)?,?\s*")


def strip_ids(text: str) -> str:
    """'M1에 따르면 이는 ~' 처럼 문장에 섞인 근거 번호를 지웁니다. (번호는 문장 끝 링크로 따로 보여줌)"""
    return re.sub(r"\s{2,}", " ", _ID_PHRASE.sub("", text)).strip()


MAX_GENERAL = 3
_PUSH = re.compile(r"사세요|파세요|추천|유망|오를|내릴|수익을 ?낼|좋은 투자|저평가|고평가|반드시 ?사")
# 근거를 인용한 문장에도 권유·전망·단정은 허용하지 않음 (12/14 검증기 스트레스 테스트에서 발견한 빈틈:
#  "이 공시를 보면 지금 사세요"처럼 근거 번호만 맞으면 통과하던 문제)
_RISKY = re.compile(r"사세요|파세요|사 ?두세요|추천해|유망|오를 ?(가능성|것|전망|수)|상승할|하락할|내릴 ?(가능성|것)|"
                    r"수익을 ?낼|좋은 투자|저평가|고평가|반드시 ?사|"
                    r"상장(이|은)? ?(확정|확실)|확정됐|틀림없|무조건")
# 사기·권유를 '경고'하는 문장은 위 표현이 있어도 허용 (예: "'상장 확정'이라는 권유는 사기를 의심하세요")
_WARNING = re.compile(r"사기|의심|주의|조심|경고|불가능|하지 ?않|없어요|없습니다|아니")


# 일반 설명에 들어가면 안 되는 기업 이름: 질문한 회사 + 종목 카드 기업 전체 + 서비스명 별칭
# (12/07 교수님 피드백: "그 표시가 붙은 문장에는 기업 이름이 들어가지 않아야 합니다")
ALIASES = ["토스", "업비트", "조선미녀", "티르티르", "와우패스", "솔라"]


def _card_company_names() -> list[str]:
    try:
        import csv
        from pathlib import Path
        rows = csv.DictReader(open(Path(__file__).parent / "data" / "stocks.csv", encoding="utf-8"))
        names = set()
        for r in rows:
            names.update(x for x in (r.get("기업", ""), r.get("DART검색어", "")) if x)
        return sorted(names)
    except OSError:
        return []


_CARD_NAMES = _card_company_names()


def _company_words(name: str) -> list[str]:
    """일반 설명에 들어가면 안 되는 회사 이름 목록 ('주식회사 컬리' → '컬리' + 종목 카드 기업 + 별칭)"""
    core = re.sub(r"주식회사|\(주\)|㈜|\s", "", name or "")
    words = ([core] if len(core) >= 2 else []) + _CARD_NAMES + ALIASES
    return [w.replace(" ", "") for w in words if len(w) >= 2]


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
        text = strip_ids(str(s.get("text", "")))
        sources = [str(x).strip() for x in (s.get("sources") or [])]
        if not text:
            continue
        if not sources:
            dropped.append(f"근거 없음: {text}")
            continue
        if sources == ["GENERAL"]:
            # 🧠 일반 설명: 출처 없이 허용하되, 숫자·회사 이름·권유가 없어야 하고 3문장까지
            if _numbers(text):
                dropped.append(f"일반 설명에 숫자 포함: {text}")
            elif any(w in text.replace(" ", "") for w in _company_words(summary.get("기업", ""))):
                dropped.append(f"일반 설명에 회사 이름 포함(회사 사실은 근거 필요): {text}")
            elif _PUSH.search(text):
                dropped.append(f"일반 설명에 권유·전망 표현: {text}")
            elif sum(1 for p in passed if p.get("general")) >= MAX_GENERAL:
                dropped.append(f"일반 설명 개수 초과: {text}")
            else:
                passed.append({"text": text, "sources": [], "summary": False, "general": True})
            continue
        sources = [x for x in sources if x != "GENERAL"]
        if not sources:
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
        if _RISKY.search(text) and not _WARNING.search(text):
            dropped.append(f"권유·전망·단정 표현(근거가 있어도 허용 안 함): {text}")
            continue
        cited = [x for x in sources if x in ev]
        if not cited and any(p["summary"] and not p["sources"] for p in passed):
            dropped.append(f"집계만 반복(공시 인용 없음): {text}")
            continue
        passed.append({"text": text, "sources": cited, "summary": "SUMMARY" in sources, "general": False})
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
           api_key: str, models=None, stock: dict | None = None, faqs: list[dict] | None = None,
           fins: list[dict] | None = None) -> dict:
    """
    DART 조회 결과로 답을 만듭니다.
    mode: 'ai'   → Gemini가 문장을 쓰고 검증을 통과함
          'rule' → 규칙 브리핑 (reason에 이유)
    """
    briefing = dart.build_briefing(company, disclosures, intent["days"])
    context = build_context(company, stock, faqs)
    ranks = [] if stock else checklist.market_rows(company.get("corp_name", ""))
    if ranks:
        # 종목 카드엔 없지만 시장 현황(거래 순위)에서 직접 확인한 기업: 그 사실을 근거로 줌
        r = ranks[0]
        context.append({"id": "P1", "date": r.get("확인일", ""), "category": f"거래 플랫폼({r.get('확인방법', '')})",
                        "title": " · ".join(f"{x['플랫폼']} {x['지표']} {x['순위']}위 {x.get('값', '')}{x.get('단위', '')}".strip()
                                            for x in ranks), "url": r.get("출처URL", "")})
    elif question_topic(question) == "buy" and not stock:
        # 종목 카드에 없는 기업: '확인하지 못했다'는 사실 자체를 근거로 줘서 AI가 지어내지 않게 함
        context.append({"id": "P1", "date": "", "category": "거래 플랫폼(이 서비스 미확인)",
                        "title": "이 서비스의 종목 카드에 없는 기업이라 Npay·서울거래·K-OTC·38 등록 여부를 확인하지 않았음. "
                                 "각 플랫폼에서 기업 이름으로 직접 검색해야 함", "url": ""})
    disc_ev = build_evidence(briefing, intent["categories"])
    evidence = context + build_fin_evidence(fins) + disc_ev + build_meanings(disc_ev)
    summary = make_summary(briefing, company, intent["days"])
    result = {"briefing": briefing, "evidence": evidence, "context": context, "intent": intent, "dropped": [],
              "notices": [n for n in [fraud_notice(question)] if n] + question_notices(question, briefing, fins), "total_ai": 0}

    if not api_key:
        return {**result, "mode": "rule", "reason": "Gemini API 키가 없어 규칙 브리핑으로 답했어요."}
    try:
        sentences = compose_answer_ai(question, summary, evidence, api_key, models)
    except AIError as e:
        return {**result, "mode": "rule", "reason": f"{e} 규칙 브리핑으로 답했어요."}

    passed, dropped = validate_sentences(sentences, evidence, summary)
    result["dropped"] = dropped
    result["total_ai"] = len([x for x in sentences if str(x.get("text", "")).strip()])
    if not passed:
        return {**result, "mode": "rule", "reason": "AI 문장이 근거 검증을 통과하지 못해 규칙 브리핑으로 답했어요."}
    if evidence and not any(p["sources"] for p in passed):
        return {**result, "mode": "rule", "reason": "AI 문장이 근거를 하나도 인용하지 않아 규칙 브리핑으로 답했어요."}
    return {**result, "mode": "ai", "sentences": passed, "reason": ""}
