"""
도구를 스스로 고르는 AI 에이전트 (12/14 추가)

기존 AI 브리핑은 '질문 해석 → 정해진 조회 → 문장 작성 → 검증'이 항상 같은 순서로 도는 파이프라인이에요.
에이전트 모드에서는 Gemini가 질문을 보고 **어떤 도구를 어떤 순서로 부를지 스스로 정해요.**
  예) "토스랑 두나무 중 일반 투자자가 살 수 있는 곳은?" → 기업 검색 ×2 → 거래 플랫폼 조회 ×2 → 답변

바뀌지 않는 것 (안전 장치)
  - 도구는 모두 규칙 코드예요. 사실(기업·공시·재무·플랫폼·가이드)은 도구가 DART·종목 카드·가이드에서 가져와요.
  - 도구가 돌려준 자료에만 근거 번호(C1, E3, K2 …)가 붙고, 마지막 답변은 기존 검증기(ai.validate_sentences)를 그대로 통과해야 해요.
  - 도구 호출 횟수와 단계 수에 상한이 있고, 실패하면 기존 파이프라인 → 규칙 브리핑으로 대체해요.
  - 어떤 도구를 왜 불렀는지 '작업 기록'을 화면에 그대로 보여 줘요.
"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

import requests

import ai
import checklist
import dart

MAX_STEPS = 5         # 모델이 도구를 고르는 단계 수 상한
MAX_TOOL_CALLS = 12   # 전체 도구 호출 상한 (무료 한도·응답 시간 보호)
MAX_COMPANIES = 3

SYSTEM = """너는 비상장 주식 정보 서비스의 조사 에이전트야. 사용자의 질문에 답하려면 어떤 자료가 필요한지 스스로 판단해서 도구를 불러.
원칙:
- 기업 이름이 나오면 먼저 search_company로 고유번호(corp_code)를 찾아. 질문에 기업이 여러 개면 각각 찾아.
- 질문에 필요한 도구만 불러. (구매 가능 여부 → get_platform_info, 실적 → get_financials, 공시·상장 진행 → get_disclosures,
  회사 소개·최근 이슈 → get_company_profile, 제도·용어 → search_guide, 권유 문자·사기 의심 → check_fraud_signals)
- 서로 관계없는 도구는 한 번에 여러 개 불러도 돼.
- 너는 사실을 알지 못해. 도구가 준 자료(근거 번호가 붙은 것)에 있는 내용만 답에 쓸 수 있어.
- 자료가 충분하면 도구를 더 부르지 말고 최종 답변을 써. 최종 답변 규칙은 아래와 같아.
"""

FINAL_RULES = """최종 답변에서는 반드시 지금까지 도구가 준 자료의 근거 번호(C1, E2, K1, P1, F1, M1 …)만 인용해.
규칙:
1. 모든 문장의 sources에 근거 번호를 1개 이상 넣어. 근거 없이 누구에게나 같은 일반 설명(용어 뜻, 절차)은 sources를 ["GENERAL"]로, 3문장까지.
   일반 설명에는 숫자, 회사 이름, 매수·매도 권유를 넣지 마.
2. 근거에 없는 사실·숫자·전망은 쓰지 마. 숫자는 근거에 적힌 표기 그대로 써.
3. 매수·매도 권유, 주가 예측, '유망하다' 같은 평가, 상장 단정은 하지 마.
4. 여러 기업을 물었으면 기업별로 비교해서 써. 4~8문장, 쉬운 말로.
5. 문장 안에 근거 번호를 쓰지 말고 sources에만 넣어. 언론 보도(S)는 "보도에 따르면"을 붙여.
출력 형식(JSON만): {"sentences": [{"text": "문장", "sources": ["C1", "P2"]}]}"""
SYSTEM = SYSTEM + FINAL_RULES
FINAL_NOW = "이제 도구를 더 부르지 말고, 위 규칙과 JSON 형식으로 최종 답변만 써."


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "OBJECT", "properties": props, "required": required}


_CODE = {"corp_code": {"type": "STRING", "description": "search_company로 찾은 8자리 고유번호"}}
TOOL_DECLS = [
    {"name": "search_company", "description": "기업 이름(서비스명도 가능: 토스, 업비트 등)으로 DART 고유번호를 찾는다.",
     "parameters": _obj({"name": {"type": "STRING"}}, ["name"])},
    {"name": "get_company_profile", "description": "DART 기업개황(설립일·대표 등)과 종목 카드의 최근 이슈(언론 보도)를 가져온다.",
     "parameters": _obj(dict(_CODE), ["corp_code"])},
    {"name": "get_disclosures", "description": "최근 DART 공시 목록(날짜·제목·분류)과 공시 해석 규칙을 가져온다.",
     "parameters": _obj({**_CODE, "days": {"type": "INTEGER", "description": "조회 기간(일): 90, 180, 365, 730"},
                         "categories": {"type": "ARRAY", "items": {"type": "STRING"},
                                        "description": "관심 공시 유형(없으면 전체): " + ", ".join(ai.CATEGORY_NAMES)}},
                        ["corp_code"])},
    {"name": "get_financials", "description": "DART 재무제표 주요계정(매출·영업이익·순이익·부채비율, 전년 대비 증감)을 가져온다.",
     "parameters": _obj(dict(_CODE), ["corp_code"])},
    {"name": "get_platform_info", "description": "장외 거래 플랫폼(Npay·서울거래·K-OTC 등) 등록 여부, 일반/전문종목, 주권 종류(직접 확인한 값)를 가져온다.",
     "parameters": _obj(dict(_CODE), ["corp_code"])},
    {"name": "search_guide", "description": "투자 가이드·리스크 FAQ(제도, 용어, 세금, 사기 유형)에서 출처 있는 설명을 찾는다.",
     "parameters": _obj({"query": {"type": "STRING"}}, ["query"])},
    {"name": "check_fraud_signals", "description": "권유 문자·전화 내용에서 금감원이 경고한 투자사기 신호를 규칙으로 찾는다.",
     "parameters": _obj({"text": {"type": "STRING"}}, ["text"])},
]


@dataclass
class Toolbox:
    """도구가 실제 데이터를 가져오는 방법 (화면: 실시간→DB→저장 데이터 / 평가: 저장 데이터)"""
    search: Callable[[str], list[dict]]                  # 이름 → [{corp_code, corp_name}]
    company: Callable[[str], dict | None]
    disclosures: Callable[[str, int], list[dict]]
    financials: Callable[[str], list[dict]]
    stock: Callable[[str, str], tuple[dict | None, list[dict]]]  # (종목 카드 행, 관련 가이드)
    faqs: Callable[[], list[dict]]
    sources: list = field(default_factory=list)          # 화면에 보여줄 데이터 출처(실시간/DB/저장)


class AgentRun:
    """한 번의 질문에 대한 에이전트 실행 상태 (근거 번호 매기기, 작업 기록)"""

    def __init__(self, toolbox: Toolbox):
        self.tb = toolbox
        self.evidence: list[dict] = []
        self.count: dict[str, int] = {}
        self.trace: list[dict] = []
        self.names: dict[str, str] = {}       # corp_code → 회사 이름 (검색 결과 포함)
        self.used: dict[str, str] = {}        # 실제로 자료를 조회한 회사 (화면 표시·검증용)
        self.searches = 0
        self.notices: list[str] = []
        self.seen_faq: set[str] = set()
        self.lock = threading.Lock()          # 도구를 동시에 실행할 때 근거 번호가 꼬이지 않게

    # ---- 근거 번호 붙이기 (회사가 여러 개여도 번호가 겹치지 않게) ----
    def _add(self, items: list[dict], company: str = "") -> list[dict]:
        out = []
        with self.lock:
            return self._add_locked(items, company, out)

    def _add_locked(self, items, company, out):
        for it in items:
            p = it["id"][0]
            self.count[p] = self.count.get(p, 0) + 1
            e = {**it, "id": f"{p}{self.count[p]}"}
            if company and company not in e["category"]:
                e["category"] = f"{company} · {e['category']}"
            self.evidence.append(e)
            out.append({"id": e["id"], "date": e.get("date", ""), "category": e["category"], "title": e["title"]})
        return out

    def _name(self, code: str) -> str:
        name = self.names.get(code) or (self.tb.company(code) or {}).get("corp_name", code)
        self.used[code] = name
        return name

    # ---- 도구 실행 (작업 기록은 run()이 호출 순서대로 남김) ----
    def call(self, name: str, args: dict) -> dict:
        try:
            out = getattr(self, f"t_{name}")(**args)
        except TypeError:
            out = {"error": "도구 인자가 올바르지 않아요."}
        except dart.DartError as e:
            out = {"error": f"DART 조회 실패: {e}"}
        except AttributeError:
            out = {"error": f"없는 도구: {name}"}
        except Exception as e:  # noqa: BLE001 — 도구 하나가 실패해도 에이전트 전체가 멈추지 않게
            out = {"error": f"도구 실행 오류({type(e).__name__})"}
        return out

    @staticmethod
    def trace_entry(name: str, args: dict, out: dict) -> dict:
        n = len(out.get("evidence", [])) if isinstance(out, dict) else 0
        return {"tool": name, "args": args, "result": out.get("error") or out.get("summary") or f"근거 {n}건"}

    def t_search_company(self, name: str) -> dict:
        hits = self.tb.search(name)[:3]
        for h in hits:
            self.names[h["corp_code"]] = h["corp_name"]
        if not hits:
            return {"error": f"'{name}'으로 DART에 등록된 기업을 찾지 못했어요.", "summary": "검색 결과 없음"}
        return {"matches": hits, "summary": ", ".join(f"{h['corp_name']}({h['corp_code']})" for h in hits)}

    def t_get_company_profile(self, corp_code: str) -> dict:
        company = self.tb.company(corp_code)
        if not company:
            return {"error": "기업개황을 찾지 못했어요."}
        name = company.get("corp_name", corp_code)
        self.names[corp_code] = self.used[corp_code] = name
        stock, _ = self.tb.stock(corp_code, name)
        ctx = [c for c in ai.build_context(company, stock, []) if c["id"][0] in "CS"]
        return {"evidence": self._add(ctx, name)}

    def t_get_disclosures(self, corp_code: str, days: int = 365, categories: list | None = None) -> dict:
        days = min(ai.PERIODS, key=lambda p: abs(p - int(days or 365)))
        company = self.tb.company(corp_code) or {"corp_name": self._name(corp_code)}
        disc = self.tb.disclosures(corp_code, days) or []
        briefing = dart.build_briefing(company, disc, days)
        cats = [c for c in (categories or []) if c in ai.CATEGORY_NAMES]
        ev = ai.build_evidence(briefing, cats)[:10]
        name = company.get("corp_name", "")
        self.used[corp_code] = name
        out = self._add(ev, name) + self._add(ai.build_meanings(ev), name)
        return {"evidence": out, "total": briefing["total"], "counts": briefing["counts"],
                "summary": f"{name} 최근 {days}일 공시 {briefing['total']}건 중 {len(ev)}건"}

    def t_get_financials(self, corp_code: str) -> dict:
        fins = self.tb.financials(corp_code) or []
        if not fins:
            return {"evidence": [], "summary": "재무 숫자 없음 (사업·분기보고서를 내지 않는 회사일 수 있음)"}
        return {"evidence": self._add(ai.build_fin_evidence(fins), self._name(corp_code))}

    def t_get_platform_info(self, corp_code: str) -> dict:
        name = self._name(corp_code)
        stock, guides = self.tb.stock(corp_code, name)
        if not stock and (ranks := checklist.market_rows(name)):
            items = [{"id": "P0", "date": r.get("확인일", ""), "category": f"거래 플랫폼({r.get('확인방법', '')})",
                      "title": f"{name}: {r['플랫폼']} {r['지표']} {r['순위']}위 {r.get('값', '')}{r.get('단위', '')}".strip(),
                      "url": r.get("출처URL", "")} for r in ranks]
            return {"evidence": self._add(items, name), "summary": "시장 현황 거래 순위에서 확인"}
        if not stock:
            item = {"id": "P0", "date": "", "category": "거래 플랫폼(이 서비스 미확인)",
                    "title": f"{name}은 이 서비스의 종목 카드에 없어 Npay·서울거래·K-OTC 등록 여부를 확인하지 않았음. "
                             "각 플랫폼에서 직접 검색해야 함", "url": ""}
            return {"evidence": self._add([item], name), "summary": "종목 카드에 없음(미확인)"}
        ctx = [c for c in ai.build_context(None, stock, guides) if c["id"][0] in "PF"]
        return {"evidence": self._add(ctx, name)}

    def t_search_guide(self, query: str) -> dict:
        import faq
        hits = [h for h in faq.search_faq(query, self.tb.faqs(), top=2) if h["id"] not in self.seen_faq]
        self.seen_faq.update(h["id"] for h in hits)
        if not hits:
            return {"evidence": [], "summary": "가이드에서 찾지 못함"}
        ctx = ai.build_context(None, None, hits)
        return {"evidence": self._add(ctx)}

    def t_check_fraud_signals(self, text: str) -> dict:
        hits = ai.fraud_signals(text)
        notice = ai.fraud_notice(text, strict=False)
        if notice and notice not in self.notices:
            self.notices.append(notice)
        if not hits:
            return {"evidence": [], "summary": "규칙에서 찾은 사기 신호 없음"}
        items = [{"id": "F0", "date": "", "category": "사기 신호 규칙 검사(금감원 소비자경보 기준)",
                  "title": h.replace("**", ""), "url": ""} for h in hits]
        return {"evidence": self._add(items), "summary": f"사기 신호 {len(hits)}개"}


# ---------------------------------------------------------------------------
# Gemini 함수 호출 (REST)
# ---------------------------------------------------------------------------
def gemini_step(contents: list, api_key: str, models=None, tools: bool = True) -> dict:
    """대화 내용을 보내고 모델의 다음 응답(content)을 받습니다. 모델이 안 되면 다음 모델을 시도."""
    body = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": contents,
            "generationConfig": {"temperature": 0.1, "thinkingConfig": {"thinkingLevel": "low"}}}
    # 12/16: 도구 고르기는 깊은 추론이 필요 없어 '생각' 단계를 낮춤 → 단계당 응답 시간 단축.
    #        이 설정을 모르는 모델이면(400) 설정을 빼고 같은 모델로 다시 시도
    if tools:
        body["tools"] = [{"functionDeclarations": TOOL_DECLS}]
    last = "AI(Gemini) 응답을 받지 못했어요."
    for model in list(dict.fromkeys(list(models or []) + ai.DEFAULT_MODELS)):
        for attempt in range(3):
            try:
                r = requests.post(ai.GEMINI_URL.format(model=model), json=body, timeout=ai.TIMEOUT,
                                  headers={"x-goog-api-key": api_key, "Content-Type": "application/json"})
            except requests.RequestException:
                last = "AI(Gemini) 서버에 연결하지 못했어요."
                break
            if r.status_code == 400 and "thinkingConfig" in body["generationConfig"]:
                body["generationConfig"].pop("thinkingConfig")
                continue
            if r.status_code in (500, 502, 503, 504) and attempt < 2:
                time.sleep(ai.RETRY_WAIT)
                continue
            if r.status_code == 429:
                last = "AI(Gemini) 무료 사용 한도를 잠시 넘었어요."
                break
            if r.status_code in (401, 403):
                raise ai.AIError("Gemini API 키를 확인해 주세요.")
            if r.status_code != 200:
                last = f"AI(Gemini) 오류({r.status_code})"
                break
            try:
                return r.json()["candidates"][0]["content"]
            except (KeyError, IndexError, ValueError):
                last = "AI(Gemini) 응답 형식이 올바르지 않아요."
                break
    raise ai.AIError(last)


def _text(content: dict) -> str:
    return "".join(p.get("text", "") for p in content.get("parts", []) if not p.get("thought"))


def run(question: str, toolbox: Toolbox, api_key: str, models=None, step_fn=None,
        on_event: Callable | None = None, wrap: Callable | None = None) -> dict:
    """
    에이전트 실행. step_fn은 테스트용(가짜 Gemini).
    on_event(kind, data): 진행 상황을 화면에 바로 보여 주기 위한 알림 ("think", "tools", "done", "final")
    wrap(fn): 도구를 동시에 실행할 때 스레드에서 쓸 함수를 감싸는 방법 (Streamlit 실행 정보 연결용)
    같은 단계에서 AI가 고른 도구 여러 개는 동시에 실행해요 (예: 기업 2곳 검색) → 응답 시간 단축 (12/16)
    돌려주는 값: {"mode": "agent"|"fail", "sentences", "evidence", "dropped", "trace", "notices", "companies", "reason"}
    """
    step = step_fn or (lambda contents, tools=True: gemini_step(contents, api_key, models, tools))
    st = AgentRun(toolbox)
    if ai.fraud_notice(question):             # 사기 의심 질문이면 규칙 경고를 먼저
        st.notices.append(ai.fraud_notice(question))
    contents = [{"role": "user", "parts": [{"text": question}]}]
    t0 = time.time()
    final = None
    emit = on_event or (lambda kind, data=None: None)
    wrap = wrap or (lambda fn: fn)
    try:
        for n_step in range(MAX_STEPS):
            emit("think", n_step + 1)
            content = step(contents)
            content.setdefault("role", "model")
            contents.append(content)
            calls = [p["functionCall"] for p in content.get("parts", []) if "functionCall" in p]
            if not calls:
                final = _text(content)
                break
            outs, jobs = [None] * len(calls), []
            for i, c in enumerate(calls):
                if len(st.trace) + len(jobs) >= MAX_TOOL_CALLS:
                    outs[i] = {"error": "도구 호출 상한에 도달했어요. 지금까지 자료로 답하세요."}
                elif c["name"] == "search_company" and st.searches >= MAX_COMPANIES:
                    outs[i] = {"error": f"한 번에 {MAX_COMPANIES}개 기업까지만 조사해요."}
                else:
                    st.searches += c["name"] == "search_company"
                    jobs.append(i)
            emit("tools", [(calls[i]["name"], calls[i].get("args") or {}) for i in jobs])
            if len(jobs) > 1:
                with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as pool:
                    futs = {i: pool.submit(wrap(st.call), calls[i]["name"], calls[i].get("args") or {}) for i in jobs}
                    for i, f in futs.items():
                        outs[i] = f.result()
            elif jobs:
                outs[jobs[0]] = st.call(calls[jobs[0]]["name"], calls[jobs[0]].get("args") or {})
            parts = []
            for c, out in zip(calls, outs):
                entry = st.trace_entry(c["name"], c.get("args") or {}, out)
                st.trace.append(entry)
                emit("done", entry)
                parts.append({"functionResponse": {"name": c["name"], "response": {"result": out}}})
            contents.append({"role": "user", "parts": parts})
        sentences = None
        if final:
            try:
                sentences = ai.parse_json(final).get("sentences")
            except ValueError:
                sentences = None
        if not sentences:
            # 최종 답변이 형식에 맞지 않거나 단계 상한에 도달 → 도구 없이 최종 답변만 요청
            emit("final")
            contents.append({"role": "user", "parts": [{"text": FINAL_NOW}]})
            sentences = ai.parse_json(_text(step(contents, tools=False))).get("sentences", [])
    except (ai.AIError, ValueError, KeyError, TypeError) as e:
        return {"mode": "fail", "reason": str(e) or "에이전트 응답을 해석하지 못했어요.", "trace": st.trace,
                "evidence": st.evidence, "notices": st.notices, "companies": list(st.used.values())}

    summary = {"기업": ", ".join(st.used.values()), "조회기간": "최근 1년"}
    passed, dropped = ai.validate_sentences(sentences, st.evidence, summary)
    result = {"trace": st.trace, "evidence": st.evidence, "notices": st.notices, "dropped": dropped,
              "companies": list(st.used.values()), "total_ai": len(sentences), "seconds": round(time.time() - t0, 1)}
    if not passed or (st.evidence and not any(p["sources"] for p in passed)):
        return {**result, "mode": "fail", "reason": "에이전트 답변이 근거 검증을 통과하지 못했어요."}
    return {**result, "mode": "agent", "sentences": passed, "reason": ""}


TOOL_LABELS = {
    "search_company": "🔎 기업 검색", "get_company_profile": "🏢 기업개황·최근 이슈", "get_disclosures": "📑 DART 공시",
    "get_financials": "📊 재무 실적", "get_platform_info": "🏦 거래 플랫폼", "search_guide": "📚 투자 가이드",
    "check_fraud_signals": "🚨 사기 신호 검사",
}


def tool_line(name: str, args: dict) -> str:
    args_txt = ", ".join(f"{k}={v}" for k, v in args.items() if k != "text")
    if "text" in args:
        args_txt = (args_txt + ", " if args_txt else "") + "문자 내용"
    return f"{TOOL_LABELS.get(name, name)} ({args_txt})"


def trace_lines(trace: list[dict]) -> list[str]:
    """작업 기록을 화면용 문장으로"""
    out = []
    for i, t in enumerate(trace, 1):
        args = ", ".join(f"{k}={v}" for k, v in t["args"].items() if k != "text")
        if "text" in t["args"]:
            args = (args + ", " if args else "") + "문자 내용"
        out.append(f"{i}. {TOOL_LABELS.get(t['tool'], t['tool'])} ({args}) → {t['result']}")
    return out
