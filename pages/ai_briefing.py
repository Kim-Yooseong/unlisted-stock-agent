"""
AI 브리핑 (Gemini + DART)
질문 → [Gemini] 의도 파악 → [규칙] DART 조회·분류 → [Gemini] 근거 안에서 문장 구성 → [규칙] 검증
→ 문장마다 근거 공시 표시. Gemini를 못 쓰면 규칙 브리핑으로 대체.
"""
import streamlit as st

import threading
from datetime import datetime
from zoneinfo import ZoneInfo
import time

import agent
import ai
import dart
import faq
from utils import (PLATFORMS, request_and_wait, show_source, fetch_financials, cached_corp_codes, known_corp_codes, fetch_company, fetch_disclosures,
                   get_secret, load_csv, load_faq, render_checklist, render_faq, show_disclaimer, stock_context)

st.title("💬 AI 브리핑")
st.caption("궁금한 비상장 기업에 대해 물어보세요. AI는 질문을 이해하고 문장을 쓰는 일만 하고, "
           "기업·공시·날짜·건수 같은 사실은 모두 DART에서 가져와요. 문장마다 근거 공시가 붙어요.")

DART_KEY = get_secret("DART_API_KEY")
GEMINI_KEY = get_secret("GEMINI_API_KEY")
MODELS = [m for m in [get_secret("GEMINI_MODEL")] if m] or None

c1, c2 = st.columns(2)
c1.caption("🔗 DART 연동 (실시간 실패 시 🟡 저장 데이터)" if DART_KEY else "⚪ DART 키 없음")
c2.caption("🤖 Gemini 연결됨 (문장 구성)" if GEMINI_KEY else "📏 Gemini 키 없음 → 규칙 브리핑으로 답해요")

with st.expander("🛡️ 안전한 답변을 위한 규칙과 그 한계", expanded=False):
    st.markdown(
        "**AI 답변이 지켜야 하는 규칙**\n"
        "- 문장마다 근거(🏢 기업개황 · 📑 DART 공시 · 📰 언론 보도 · 🏦 거래 플랫폼 · 📚 가이드 · 💡 공시 해석 규칙)를 붙여야 해요.\n"
        "- 근거에 없는 내용·숫자, 의견, 매수·매도 추천은 **검증 단계에서 자동으로 지워져요.**\n"
        "- 예외: 구매 절차·용어 뜻처럼 **특정 기업과 무관한 일반 설명**은 `🧠 AI 일반 설명` 표시를 달아 허용해요. "
        "단, 숫자·회사 이름·매수 권유가 들어가면 지워지고 답변당 3문장까지예요.\n"
        "- 검증을 통과한 문장이 없거나 AI가 응답하지 않으면 **규칙 브리핑**으로 대신 답해요.\n\n"
        "**그래서 생기는 한계**\n"
        "- \"견해를 말해줘\"처럼 의견을 물어도 **의견은 드리지 않고**, 사실과 그 사실이 뜻하는 점(공시 해석 규칙)까지만 답해요.\n"
        "- PER·주가처럼 **근거에 없는 숫자는 답할 수 없어요.** 비상장 기업은 거래소 주가가 없고, 장외 가격은 약관상 자동으로 모으지 않아요. "
        "매출·이익 같은 재무 숫자는 DART에 사업·분기보고서를 내는 회사만 있어요. 이때는 왜 알 수 없는지와 어디서 확인할 수 있는지를 안내해요.\n"
        "- 정확성을 위해 답할 수 있는 범위를 좁힌 설계예요. 대신 틀린 정보나 지어낸 숫자가 나오지 않아요.")

if not DART_KEY:
    st.error("DART API 키가 있어야 AI 브리핑을 할 수 있어요.")
    show_disclaimer()
    st.stop()

stocks = load_csv("stocks.csv").fillna("")
KNOWN_NAMES = list(stocks["기업"]) + list(stocks["DART검색어"])


def run_pipeline(question: str) -> dict:
    """질문 하나를 처리해서 화면에 그릴 결과를 돌려줍니다."""
    # ① 의도 파악 (Gemini → 실패 시 규칙)
    intent_by = "규칙"
    intent = ai.parse_intent_rule(question, KNOWN_NAMES)
    if GEMINI_KEY:
        try:
            ai_intent = ai.parse_intent_ai(question, GEMINI_KEY, MODELS)
            ai_intent["company"] = ai_intent["company"] or intent["company"]
            intent, intent_by = ai_intent, "AI"
        except ai.AIError:
            pass
    if not intent["company"]:
        # 기업 이름이 없으면 가이드 FAQ에서 찾아 답함 (출처 있는 문장을 그대로 사용)
        hits = faq.search_faq(question, load_faq(), top=2)
        if hits:
            return {"kind": "faq", "items": hits}
        return {"kind": "ask", "text": "어느 기업이 궁금한지 기업 이름을 넣어서 다시 물어봐 주세요. "
                                       "예: \"컬리 최근 1년 유상증자 공시 있었어?\""}

    # ② DART 조회 (규칙)
    try:
        corp_df = cached_corp_codes(DART_KEY)
        matches = dart.search_companies(corp_df, intent["company"], preferred=known_corp_codes())
        if matches.empty:
            return {"kind": "notfound", "company": intent["company"], "intent": intent, "intent_by": intent_by}
        corp = matches.iloc[0]
    except dart.DartError as e:
        return {"kind": "error", "text": str(e)}
    try:
        company, src = fetch_company(DART_KEY, corp["corp_code"])
        disclosures, src2 = fetch_disclosures(DART_KEY, corp["corp_code"], intent["days"])
    except dart.DartError as e:
        # 실시간·DB·저장 데이터 어디에도 없음 → 한국 수집기에 수집 요청 후 기다림
        result = request_and_wait(corp["corp_code"], corp["corp_name"])
        if result != "done":
            why = {"timeout": "한국 수집기가 응답하지 않아요. 수집기 PC가 켜지면 요청이 처리되니 잠시 후 다시 물어봐 주세요.",
                   "nodb": "이 기업은 저장된 DART 데이터도 없어요."}.get(result, f"수집기가 이 기업을 받지 못했어요: {result[6:]}")
            return {"kind": "error", "text": f"{e}\n\n{why}"}
        company, src = fetch_company(DART_KEY, corp["corp_code"])
        disclosures, src2 = fetch_disclosures(DART_KEY, corp["corp_code"], intent["days"])
    company = company or {"corp_name": corp["corp_name"]}

    # ③④⑤ 문장 구성·검증·대체 — 종목 카드 기업이면 최근 이슈·거래 플랫폼·가이드도 근거로 넘김
    stock, guide_items = stock_context(corp["corp_code"], corp["corp_name"])
    topic = ai.question_topic(question)
    if topic in ("buy", "fraud"):
        # 구매 방법·사기 의심 질문: 플랫폼 차이(G7)와 사기 주의(R1) 가이드를 근거로 추가
        have = {f["id"] for f in guide_items}
        guide_items = guide_items + [f for f in load_faq() if f["id"] in (("R1", "R6", "R7") if topic == "fraud" else ("G7", "R1")) and f["id"] not in have]
    fins, _ = fetch_financials(DART_KEY, corp["corp_code"])
    result = ai.answer(question, company, disclosures, intent, GEMINI_KEY, MODELS, stock=stock, faqs=guide_items,
                       fins=fins)
    source = dart.pick_source(src, src2)
    # ⑥ 투자 전 체크리스트용: 질문 기간과 상관없이 최근 1년 공시로 판단 (규칙, 캐시 사용)
    year = disclosures if intent["days"] >= 365 else fetch_disclosures(DART_KEY, corp["corp_code"], 365)[0]
    check_briefing = dart.build_briefing(company, year, 365)
    name = company.get("corp_name", corp["corp_name"])
    if topic == "buy":
        result["notices"] = [ai.buy_guide(name, stock, PLATFORMS)] + result.get("notices", [])
    return {"kind": "answer", "stock": stock, "check_briefing": check_briefing, "fins": fins, "intent_by": intent_by, "corp_name": company.get("corp_name", corp["corp_name"]),
            "other_matches": len(matches) - 1, "source": source, **result}


GENERAL_RULES = (
    "**🧠 AI 일반 설명이 허용되는 조건** (모두 만족해야 통과)\n"
    "- 숫자가 없어야 해요 (금액·세율·날짜 금지)\n"
    "- 특정 기업 이야기가 아니어야 해요 (회사 이름 금지 → 기업 사실은 DART와 종목 카드에서만 나와요)\n"
    "- 구매 방법·용어 설명·절차 같은 일반 설명이어야 해요\n"
    "- 화면에 '출처 없는 AI 일반 설명이에요. 제도는 바뀔 수 있으니 플랫폼에서 확인하세요'라고 따로 표시해요")


ALIAS_TO_NAME = {"토스": "비바리퍼블리카", "업비트": "두나무", "조선미녀": "구다이글로벌", "티르티르": "구다이글로벌",
                 "와우패스": "오렌지스퀘어", "마켓컬리": "컬리", "솔라": "업스테이지"}


def companies_in(question: str) -> set[str]:
    """질문에 나온 기업(종목 카드 + 별칭 + 컬리) 이름 집합 — 자동 모드에서 에이전트를 쓸지 정할 때 사용"""
    q = question.replace(" ", "")
    found = {n for n in set(KNOWN_NAMES) | {"컬리"} if n and n.replace(" ", "") in q}
    found |= {ALIAS_TO_NAME[a] for a in ALIAS_TO_NAME if a in q}
    # '퓨리오사'와 '퓨리오사AI'처럼 한 회사의 두 표기는 하나로
    return {n for n in found if not any(n != m and n in m for m in found)}


def live_toolbox() -> agent.Toolbox:
    """에이전트 도구가 화면에서 쓰는 데이터 (실시간 DART → DB → 저장 데이터, 공시 브리핑과 같은 순서)"""
    sources = []

    def search(name: str):
        df = cached_corp_codes(DART_KEY)
        m = dart.search_companies(df, ALIAS_TO_NAME.get(name.strip(), name), preferred=known_corp_codes())
        return [{"corp_code": r["corp_code"], "corp_name": r["corp_name"]} for _, r in m.head(3).iterrows()]

    def company(code):
        data, src = fetch_company(DART_KEY, code)
        sources.append(src)
        return data

    def disclosures(code, days):
        data, src = fetch_disclosures(DART_KEY, code, days)
        sources.append(src)
        return data

    def financials(code):
        return fetch_financials(DART_KEY, code)[0]

    return agent.Toolbox(search=search, company=company, disclosures=disclosures, financials=financials,
                         stock=lambda code, name: stock_context(code, name), faqs=load_faq, sources=sources)


def thread_wrap():
    """도구를 동시에 실행하는 스레드에서도 Streamlit 캐시가 동작하도록 실행 정보를 연결"""
    try:
        from streamlit.runtime.scriptrunner import add_script_run_ctx, get_script_run_ctx
    except ImportError:
        return None
    ctx = get_script_run_ctx()

    def wrap(fn):
        def inner(*a, **k):
            add_script_run_ctx(threading.current_thread(), ctx)
            return fn(*a, **k)
        return inner
    return wrap


def run_agent(question: str) -> dict | None:
    """
    에이전트 모드. 실패하면 실패 정보(작업 기록 포함)를 돌려주고, 화면은 기본 방식으로 대체.
    12/16: AI가 고른 도구를 한 줄씩 실시간으로 보여 줌 (기다리는 시간 자체가 '스스로 도구를 고르는' 과정)
    """
    tb = live_toolbox()
    box = st.status("🤖 에이전트가 질문에 필요한 자료를 스스로 골라 조사하는 중이에요", expanded=True)
    t0 = time.time()

    def on_event(kind, data=None):
        if kind == "think":
            box.write(f"🧠 {data}단계 · 다음에 부를 도구를 고르는 중…")
        elif kind == "tools" and data:
            box.write(("⚡ 동시에 실행: " if len(data) > 1 else "▶ 실행: ") + " · ".join(agent.tool_line(n, a) for n, a in data))
        elif kind == "done":
            box.write(f"　✓ {agent.TOOL_LABELS.get(data['tool'], data['tool'])} → {data['result']}")
        elif kind == "final":
            box.write("✍️ 모은 근거로 답변을 쓰는 중…")

    res = agent.run(question, tb, GEMINI_KEY, MODELS, on_event=on_event, wrap=thread_wrap())
    done = res["mode"] == "agent"
    box.update(label=f"🤖 조사 {'완료' if done else '실패 → 기본 방식으로 답해요'} · 도구 {len(res['trace'])}번 · {time.time() - t0:.0f}초",
               state="complete" if done else "error", expanded=False)
    res["source"] = dart.pick_source(*tb.sources) if tb.sources else {"type": "live"}
    res["corp_name"] = (res.get("companies") or [""])[0]
    return res


def ask_again(q: str):
    """추천 질문 버튼: 이어서 질문으로 보냄"""
    st.session_state["queued_question"] = q


def explain_and_suggest(res: dict, key: str):
    """
    ① 답이 일부 지워졌거나 부족할 때만: 이유(쉬운 말)와 일반 설명 허용 조건
    ② 항상: 근거를 갖고 답할 수 있는 추천 질문 (누르면 이어서 질문)
    """
    dropped = res.get("dropped", [])
    metric = any(n.startswith("📐") for n in res.get("notices", []))
    rule_mode = res.get("mode") == "rule" and res.get("reason") and "키가 없어" not in res["reason"]
    with st.container(border=True):
        if dropped or metric or rule_mode:
            st.markdown("**🤔 답이 충분히 나오지 않은 이유**")
            reasons = ai.explain_drops(dropped)
            if rule_mode:
                reasons.insert(0, f"📏 {res['reason']}")
            if metric:
                reasons.append("📐 물어본 지표(PER·주가 등)를 계산할 데이터가 없어요. 위 안내를 참고하세요.")
            for r in reasons:
                st.markdown(f"- {r}")
            st.caption("정확성을 위해 기업에 대한 사실은 출처가 있는 것만 보여줘요. 일반 상식은 아래 조건을 지킬 때만 허용해요.")
            with st.expander("🧠 AI 일반 설명 허용 조건 · 지워진 문장 보기"):
                st.markdown(GENERAL_RULES)
                for d in dropped:
                    st.caption(f"🧹 {d}")
            st.markdown("**💡 이렇게 물어보면 근거를 갖고 답할 수 있어요**")
        else:
            st.markdown("**💡 이어서 물어볼 만한 질문** · 누르면 바로 질문해요")
        qs = ai.suggest_questions(res.get("corp_name", ""), ai.question_topic(res.get("question", "")), metric)
        cols = st.columns(len(qs))
        for i, (col, q) in enumerate(zip(cols, qs)):
            col.button(q, key=f"sug_{key}_{i}", on_click=ask_again, args=(q,), use_container_width=True)


def render_trace(res: dict, expanded: bool = False):
    trace = res.get("trace") or []
    if trace:
        with st.expander(f"🤖 에이전트 작업 기록 · AI가 고른 도구 {len(trace)}번", expanded=expanded):
            for line in agent.trace_lines(trace):
                st.markdown(line)
            st.caption("도구는 모두 규칙 코드예요. AI는 어떤 도구를 부를지만 정하고, 사실은 도구가 DART·종목 카드·가이드에서 가져와요.")


def render_agent(res: dict, key: str):
    st.caption(f"🤖 **에이전트 모드** · AI가 질문에 필요한 자료를 스스로 골라 조회했어요 "
               f"(도구 {len(res['trace'])}번 · 기업: {', '.join(res.get('companies', [])) or '없음'})")
    show_source(res.get("source", {"type": "live"}))
    for n in res.get("notices", []):
        st.info(n)
    ev = {e["id"]: e for e in res["evidence"]}
    num = {e["id"]: i for i, e in enumerate(res["evidence"], start=1)}
    total, kept = res.get("total_ai", 0), len(res["sentences"])
    st.caption(f"🛡️ 근거 검증: AI가 쓴 문장 {total}개 중 **{kept}개 통과**"
               + (f", {total - kept}개는 삭제" if total > kept else " (모두 근거 있음)"))
    for s in res["sentences"]:
        refs = " ".join((f"[[{num[x]}]]({ev[x]['url']})" if ev[x].get("url") else f"[{num[x]}]") for x in s["sources"] if x in ev)
        tag = " `🧠 AI 일반 설명`" if s.get("general") else ""
        st.markdown(f"- {s['text']} {refs}{tag}")
    render_trace(res, expanded=True)
    if res["evidence"]:
        icon = {"C": "🏢", "S": "📰", "E": "📑", "P": "🏦", "F": "📚", "M": "💡", "K": "📊"}
        with st.expander(f"📎 근거 {len(res['evidence'])}건"):
            for e in res["evidence"]:
                title = f"[{e['title']}]({e['url']})" if e.get("url") else e["title"]
                date = f"{e['date']} · " if e.get("date") else ""
                st.markdown(f"**[{num[e['id']]}]** {icon.get(e['id'][0], '')} {date}{title} · {e['category']}")
    explain_and_suggest({**res, "mode": "ai"}, key)


# 12/17: 같은 질문에 대한 최근 답 재사용 (배포 서버에서 Gemini 답변에 1~2분 걸려서, 시연·여러 사람이 같은 예시를 누를 때 바로 보여 줌)
KST = ZoneInfo("Asia/Seoul")
ANSWER_TTL = 6 * 60 * 60   # 6시간 지나면 새로 조사


@st.cache_resource(show_spinner=False)
def _answer_store() -> dict:
    """서버 전체가 같이 쓰는 '최근 답' 저장소 {(방식, 질문): (저장 시각, 결과)}"""
    return {}


def answer_key(question: str, use_agent: bool) -> tuple:
    return ("agent" if use_agent else "basic", " ".join(question.split()))


def reusable(res: dict) -> bool:
    """AI가 끝까지 답한 결과만 저장 (오류·규칙 대체 답은 다시 시도할 수 있게 저장하지 않음)"""
    return res.get("kind") == "agent" or res.get("kind") == "faq" or (res.get("kind") == "answer" and res.get("mode") == "ai"
                                                                       and not res.get("agent_fail"))


def recent_answer(key: tuple, now: float | None = None) -> tuple[float, dict] | None:
    hit = _answer_store().get(key)
    now = time.time() if now is None else now
    if hit and now - hit[0] < ANSWER_TTL:
        return hit
    return None


def render_reused(res: dict, key: str):
    """최근 답을 다시 보여 줄 때: 언제 만든 답인지 밝히고, 새로 조사하는 버튼 제공"""
    info = res["reused"]
    c1, c2 = st.columns([4, 1], vertical_alignment="center")
    c1.info(f"⚡ 같은 질문에 {info['minutes']}분 전({info['at']}) 조사한 답을 바로 보여 드려요. "
            "근거·검증 결과는 그때 그대로예요.", icon="⚡")
    c2.button("🔄 새로 조사", key=f"fresh_{key}", on_click=ask_fresh, args=(res.get("question", ""),),
              use_container_width=True)


def ask_fresh(q: str):
    st.session_state["force_fresh"] = True
    st.session_state["queued_question"] = q


def render(res: dict, key: str = "new"):
    """결과 하나를 화면에 그립니다."""
    if res.get("reused"):
        render_reused(res, key)
    kind = res.get("kind")
    if kind == "agent":
        render_agent(res, key)
        return
    if res.get("agent_fail"):
        st.caption(f"🤖 에이전트 모드가 답을 완성하지 못해 기본 방식으로 답했어요 ({res['agent_fail']['reason']})")
        render_trace(res["agent_fail"])
    if kind in ("ask", "error"):
        st.markdown(res["text"])
        return
    if kind == "faq":
        st.caption("📚 투자 가이드에서 찾은 답이에요. (AI가 만든 문장이 아니라 출처가 있는 가이드 내용)")
        for i, item in enumerate(res["items"]):
            render_faq(item, expanded=(i == 0))
        return
    if kind == "notfound":
        st.warning(f"**'{res['company']}'** 이름으로 DART에 등록된 기업을 찾지 못했어요. "
                   "외부감사 대상이 아닌 소규모 기업일 수 있어요. 권유받은 기업이 DART에도 없다면 특히 주의하세요.")
        return

    intent = res["intent"]
    cats = ", ".join(intent["categories"]) or "전체"
    period = f"최근 {intent['days'] // 365}년" if intent["days"] >= 365 else f"최근 {intent['days']}일"
    st.caption(f"🔍 파악한 질문 ({res['intent_by']}): 기업 **{res['corp_name']}** · 기간 **{period}** · 공시 유형 **{cats}**"
               + (f" · 같은 이름 기업 {res['other_matches']}곳 더 있음 → 공시 브리핑 메뉴에서 고를 수 있어요" if res["other_matches"] else ""))

    src = res.get("source", {"type": "live"})
    show_source(src)  # 🟢 실시간도 표시 (12/08: 실시간일 때 아무 표시가 없어 헷갈림)
    for n in res.get("notices", []):
        st.info(n)
    ev = {e["id"]: e for e in res["evidence"]}
    num = {e["id"]: i for i, e in enumerate(res["evidence"], start=1)}

    def ref(x):
        e = ev[x]
        return f"[[{num[x]}]]({e['url']})" if e.get("url") else f"[{num[x]}]"

    if res["mode"] == "ai":
        st.caption("🤖 문장 구성: Gemini · 📑 사실: DART" + ({"snapshot": " (🟡 저장 데이터)", "db": " (🔵 DB 수집 데이터)", "live": " (🟢 실시간)"}.get(src["type"], ""))
                   + (" · 📊 재무(DART)" if any(e["id"].startswith("K") for e in res["evidence"]) else "")
                   + " · 종목 정보 · 투자 가이드")
        total, kept = res.get("total_ai", 0), len(res["sentences"])
        if total:
            st.caption(f"🛡️ 근거 검증: AI가 쓴 문장 {total}개 중 **{kept}개 통과**"
                       + (f", {total - kept}개는 근거가 없어 삭제" if total > kept else " (모두 근거 있음)"))
        for s in res["sentences"]:
            refs = " ".join(ref(x) for x in s["sources"] if x in ev)
            tag = " `집계`" if s["summary"] and not s["sources"] else ""
            if s.get("general"):
                tag = " `🧠 AI 일반 설명`"
            st.markdown(f"- {s['text']} {refs}{tag}")
    else:
        st.caption(f"📏 규칙 브리핑 · {res['reason']}")
        buy = ai.question_topic(res.get("question", "")) == "buy"
        if not buy:  # 구매 질문이면 공시 나열 대신 아래 장외 거래·가이드 내용만 보여줌
            st.markdown(f"**{res['briefing']['headline']}**")
            for p in res["briefing"]["points"]:
                st.markdown(f"- {p}")
        for c in res.get("context", []):  # 규칙 브리핑에도 최근 이슈·거래 플랫폼·주의할 점을 함께 보여줌
            if c["id"] == "S1":
                st.markdown(f"- 📌 **최근 이슈**: {c['title']} ({c['category']}, {c['date']})")
            elif c["id"] == "P1":
                st.markdown(f"- 🏦 **장외 거래**: {c['title']} ({c['category']}" + (f", {c['date']})" if c["date"] else ")"))
            elif c["id"].startswith("F"):
                st.markdown(f"- ❓ **알아둘 점**: {c['title'].split(' → ')[0]} → 투자 가이드 참고")

    if res["mode"] == "ai" and any(s.get("general") for s in res["sentences"]):
        st.caption("🧠 **AI 일반 설명** 표시 문장은 특정 기업이 아닌 일반 상식이라 출처 없이 허용했어요 "
                   "(숫자·회사 이름·권유는 넣을 수 없게 검증). 제도와 절차는 바뀔 수 있으니 플랫폼에서 꼭 확인하세요.")
    if res["evidence"]:
        icon = {"C": "🏢", "S": "📰", "E": "📑", "P": "🏦", "F": "📚", "M": "💡", "K": "📊"}
        with st.expander(f"📎 근거 {len(res['evidence'])}건 (🏢 기업개황 · 📰 최근 이슈 · 📊 재무 · 📑 DART 공시 · 🏦 거래 플랫폼 · 📚 가이드 · 💡 공시 해석)"):
            for e in res["evidence"]:
                title = f"[{e['title']}]({e['url']})" if e.get("url") else e["title"]
                date = f"{e['date']} · " if e.get("date") else ""
                st.markdown(f"**[{num[e['id']]}]** {icon.get(e['id'][0], '')} {date}{title} · {e['category']}")
    if res.get("check_briefing"):
        render_checklist(res.get("stock"), res["check_briefing"], "최근 1년", res.get("fins"), res.get("corp_name", ""))
    explain_and_suggest(res, key)


# ----- 대화 -----
if "ai_messages" not in st.session_state:
    st.session_state["ai_messages"] = []

with st.container(border=True):
    # 직접 입력하는 질문창 (화면 맨 아래 입력창과 같은 역할, 눈에 잘 띄게 위에도 둠)
    with st.form("ask_form", clear_on_submit=True, border=False):
        q_col, b_col = st.columns([5, 1], vertical_alignment="bottom")
        typed = q_col.text_input("궁금한 비상장 기업이나 내용을 물어보세요",
                                 placeholder="예: 업스테이지 상장 준비 상황과 지금 살 수 있는지 알려줘")
        asked = b_col.form_submit_button("🔍 질문하기", type="primary", use_container_width=True)
    if asked and typed.strip():
        st.session_state["queued_question"] = typed.strip()
    st.markdown("**💡 예시 질문** · 누르면 새 대화로 바로 시작해요")
    examples = ["컬리에 대한 견해를 말해줘", "토스랑 두나무 중 일반인이 살 수 있는 곳은?",
                "무신사 상장 확정이라며 재매입 보장해준대, 사도 돼?", "비통일 주권이면 왜 못 사?"]
    cols = st.columns(len(examples))
    for col, ex in zip(cols, examples):
        if col.button(ex, use_container_width=True):
            st.session_state["ai_messages"] = []          # 새 대화로 시작
            st.session_state["queued_question"] = ex
            st.rerun()
    if st.session_state["ai_messages"]:
        left, right = st.columns([4, 1])
        left.caption("이어서 질문하려면 위 질문창이나 화면 맨 아래 입력창에 쓰고, 처음부터 다시 하려면 '대화 지우기'를 누르세요.")
        if right.button("🗑️ 대화 지우기", use_container_width=True):
            st.session_state["ai_messages"] = []
            st.rerun()

for idx, msg in enumerate(st.session_state["ai_messages"]):
    with st.chat_message(msg["role"]):
        if msg["role"] == "user":
            st.markdown(msg["text"])
        else:
            render(msg["result"], key=str(idx))

MODE_HELP = ("자동: 질문에 기업이 2곳 이상이면 🤖 에이전트(AI가 필요한 자료를 스스로 골라 조회), 아니면 기본 방식 · "
             "에이전트가 실패하면 기본 방식 → 규칙 브리핑으로 대체해요")
mode = st.segmented_control("답변 방식", ["자동", "🤖 에이전트", "📋 기본"], default="자동", help=MODE_HELP) or "자동"
st.caption("🤖 에이전트 예시: \"토스랑 두나무 중 일반 투자자가 살 수 있는 곳은?\" · \"무신사랑 컬리 작년 실적 비교해줘\"")

question = st.chat_input("예: 구다이글로벌 상장 관련 공시 알려줘") or st.session_state.pop("queued_question", None)
if question:
    st.session_state["ai_messages"].append({"role": "user", "text": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        use_agent = bool(GEMINI_KEY and (mode == "🤖 에이전트" or (mode == "자동" and len(companies_in(question)) >= 2)))
        akey = answer_key(question, use_agent)
        hit = None if st.session_state.pop("force_fresh", False) else recent_answer(akey)
        result = None
        if hit:
            saved_at, saved = hit
            mins = max(1, int((time.time() - saved_at) // 60))
            result = {**saved, "reused": {"minutes": mins, "at": datetime.fromtimestamp(saved_at, KST).strftime("%m/%d %H:%M")}}
        elif use_agent:
            ares = run_agent(question)
            if ares["mode"] == "agent":
                result = {"kind": "agent", **ares}
        if result is None:
            with st.spinner("질문을 이해하고 DART 공시를 확인하는 중이에요..."):
                result = run_pipeline(question)
            if use_agent:
                result["agent_fail"] = {"reason": ares.get("reason", ""), "trace": ares.get("trace", [])}
        result["question"] = question
        if not hit and reusable(result):
            _answer_store()[akey] = (time.time(), {k: v for k, v in result.items() if k != "reused"})
        render(result, key=str(len(st.session_state["ai_messages"])))
    st.session_state["ai_messages"].append({"role": "assistant", "result": result})

show_disclaimer()
