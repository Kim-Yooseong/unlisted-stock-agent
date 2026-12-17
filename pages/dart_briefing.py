"""
공시 브리핑 (DART 실제 연동)
기업명 입력 → DART 고유번호 찾기 → 기업개황 + 최근 공시 조회 → 핵심 공시 브리핑
"""
from datetime import date

import streamlit as st

import dart
from utils import (is_new, NEW_DAYS, request_and_wait, show_source, fetch_financials, render_financials, render_checklist, stock_context, cached_corp_codes, known_corp_codes, fetch_company, fetch_disclosures,
                   get_secret, show_disclaimer)

NO_SNAPSHOT_MSG = "이 기업은 저장된 DART 데이터도 없어요. 종목 카드의 15개 기업은 실시간 연결이 안 될 때도 저장 데이터로 볼 수 있어요."

st.title("🔎 공시 브리핑")
st.caption("기업 이름을 입력하면 금융감독원 전자공시(DART)의 최근 공시를 찾아 핵심만 정리해 드려요. "
           "브리핑은 DART에 실제로 올라온 공시 제목과 날짜만으로 만들어요.")

api_key = get_secret("DART_API_KEY")
if not api_key:
    st.error("DART API 키가 아직 설정되지 않았어요.")
    st.markdown(
        "1. [OpenDART](https://opendart.fss.or.kr)에 가입한 뒤 **인증키 신청**에서 무료 키를 받아요.\n"
        "2. Streamlit Community Cloud의 **App settings → Secrets**에 아래처럼 붙여 넣어요.\n"
    )
    st.code('DART_API_KEY = "발급받은_40자리_키"', language="toml")
    show_disclaimer()
    st.stop()

# 홈 화면 검색창에서 넘어온 기업명
default_query = st.session_state.pop("pending_company", "")
initial_query = default_query or st.session_state.get("dart_query", "")

with st.form("dart_search", border=False):
    col_q, col_days, col_btn = st.columns([4, 2, 1], vertical_alignment="bottom")
    query = col_q.text_input("기업 이름", value=initial_query, placeholder="컬리, 야놀자, 비바리퍼블리카")
    days = col_days.selectbox("조회 기간", [90, 180, 365, 730], index=2,
                              format_func=lambda d: f"최근 {d // 365}년" if d >= 365 else f"최근 {d}일")
    searched = col_btn.form_submit_button("브리핑", use_container_width=True)

if searched or default_query:
    st.session_state["dart_query"] = query.strip()
    st.session_state["dart_days"] = days
query = st.session_state.get("dart_query", "")
days = st.session_state.get("dart_days", 365)

if not query:
    st.info("💡 비상장 기업도 외부감사 대상이면 DART에 감사보고서 등이 올라와요. 궁금한 기업을 입력해 보세요.")
    show_disclaimer()
    st.stop()

try:
    corp_df = cached_corp_codes(api_key)
except dart.DartError as e:
    st.error(str(e))
    show_disclaimer()
    st.stop()

matches = dart.search_companies(corp_df, query, preferred=known_corp_codes())

# DART에 없는 기업 → 사기 주의 안내 (팩트체크)
if matches.empty:
    st.warning(f"**'{query}'** 이름으로 DART에 등록된 기업을 찾지 못했어요.", icon="🔍")
    st.markdown(
        "- 이름을 줄이거나 다르게 입력해 보세요. (예: '주식회사', '(주)' 빼기, 영문 대신 한글)\n"
        "- 외부감사 대상이 아닌 소규모 기업은 DART에 공시가 없을 수 있어요.\n"
        "- **전화·문자로 권유받은 '곧 상장할 회사'가 DART에도 없다면 특히 주의하세요.** "
        "금융감독원 [파인](https://fine.fss.or.kr)에서 제도권 금융회사인지 확인할 수 있어요."
    )
    show_disclaimer()
    st.stop()

# 같은 이름이 여러 개면 고르게 함
def label(row):
    listed = f"상장 · 종목코드 {row['stock_code']}" if row["stock_code"] else "비상장"
    return f"{row['corp_name']} ({listed})"

if len(matches) > 1:
    idx = st.selectbox(f"'{query}' 검색 결과 {len(matches)}곳 중 기업을 골라 주세요",
                       range(len(matches)), format_func=lambda i: label(matches.iloc[i]))
else:
    idx = 0
corp = matches.iloc[idx]

first_error = None
with st.spinner(f"{corp['corp_name']}의 DART 공시를 조회하는 중이에요..."):
    try:
        company, src = fetch_company(api_key, corp["corp_code"])
        disclosures, src2 = fetch_disclosures(api_key, corp["corp_code"], days)
    except dart.DartError as e:
        first_error = e
        company = None

if first_error is not None:
    # 실시간·DB·저장 데이터 어디에도 없음 → 한국 수집기에 수집 요청 (요청 대기열)
    result = request_and_wait(corp["corp_code"], corp["corp_name"])
    if result == "done":
        company, src = fetch_company(api_key, corp["corp_code"])
        disclosures, src2 = fetch_disclosures(api_key, corp["corp_code"], days)
    else:
        st.error(str(first_error))
        if result == "timeout":
            st.info("⏳ 한국 수집기가 응답하지 않아요. 수집기 PC가 꺼져 있으면 요청이 쌓여 있다가, 켜지면 처리돼요. "
                    "잠시 후 다시 검색해 보세요.")
        elif result.startswith("error:"):
            st.info(f"수집기가 이 기업을 받지 못했어요: {result[6:]}")
        else:
            st.info(NO_SNAPSHOT_MSG)
        show_disclaimer()
        st.stop()

company = company or {"corp_name": corp["corp_name"]}
briefing = dart.build_briefing(company, disclosures, days)
source = dart.pick_source(src, src2)
show_source(source)

# ----- 1) 기업 기본 정보 -----
st.subheader(briefing["headline"])
info_cols = st.columns(4)
info_cols[0].metric("대표자", company.get("ceo_nm") or "-")
info_cols[1].metric("설립일", dart.fmt_date(company.get("est_dt", "")) or "-")
info_cols[2].metric("상장 구분", dart.CORP_CLS.get(company.get("corp_cls", ""), "-"))
info_cols[3].metric("공시 건수", f"{briefing['total']}건")
extra = []
if company.get("hm_url"):
    url = company["hm_url"] if company["hm_url"].startswith("http") else "http://" + company["hm_url"]
    extra.append(f"[홈페이지 ↗]({url})")
extra.append("[DART 전자공시 바로가기 ↗](https://dart.fss.or.kr)")
st.caption(" · ".join(extra))

# ----- 2) 핵심 브리핑 -----
with st.container(border=True):
    st.markdown("#### 📝 핵심 공시 브리핑")
    for p in briefing["points"]:
        st.markdown(f"- {p}")
    when = dart.source_when(source)
    st.caption(f"출처: 금융감독원 전자공시시스템(DART) · {when}")

# ----- 2-1) 재무 실적 (DART 주요계정) -----
fins, fin_src = fetch_financials(api_key, corp["corp_code"])
audits = [d for d in briefing["groups"].get("정기·감사 보고", []) if "감사보고서" in d.get("report_nm", "")]
note = f"가장 최근 감사보고서: [{audits[0]['report_nm'].strip()} ({audits[0]['date']})]({audits[0]['url']})" if audits else ""
render_financials(fins, fin_src, note)

# ----- 2-1-1) 유상증자 상세 (12/17, 운용사 리서치 관점 피드백: 발행가·희석률을 바로 보고 싶다) -----
@st.cache_data(ttl=60 * 60 * 6, show_spinner=False)
def cached_capital_raw(key: str, corp_code: str) -> list[dict]:
    import capital
    return capital.fetch_raw(key, corp_code)


if api_key and any("유상증자" in d.get("report_nm", "") for d in briefing["groups"].get("자금조달·지분 희석", [])):
    import capital
    import checklist
    import manual_data
    try:
        incs = capital.summarize_all(cached_capital_raw(api_key, corp["corp_code"]))
    except Exception:
        incs = []   # 실시간 조회가 안 되면 표시하지 않음 (지어내지 않음)
    if incs:
        bare = checklist._bare(corp["corp_name"])
        otc = next(((f"{r['플랫폼']} {r['가격종류']}({r['확인시각'][5:10].replace('-', '/')})", int(r["가격"]))
                    for name, rows in manual_data.load_prices().items() if checklist._bare(name) == bare
                    for r in rows if r.get("가격", "").isdigit()), None)
        st.markdown("##### 💧 유상증자 상세")
        for p in incs[:3]:
            st.markdown(f"- **{p['date']}** · {capital.summary(p, otc)}" + (f" · [원문 ↗]({p['url']})" if p["url"] else ""))
        st.caption("출처: DART 주요사항보고서(유상증자 결정) API · 주당 금액과 희석률은 앱이 계산한 값이에요. "
                   "정확한 발행가액은 원문에서 확인하세요. 장외 가격은 사람이 화면을 보고 옮긴 참고값이에요.")

# ----- 2-2) 투자 전 체크리스트 (규칙 판단) -----
stock, _ = stock_context(corp["corp_code"], corp["corp_name"])
period = f"최근 {days // 365}년" if days % 365 == 0 else f"최근 {days}일"
render_checklist(stock, briefing, period, fins, corp["corp_name"])

# ----- 3) 분류별 공시 목록 -----
if briefing["groups"]:
    st.markdown("#### 🗂️ 분류별 공시 목록")
    new_cnt = sum(1 for items in briefing["groups"].values() for d in items if is_new(d.get("rcept_dt", "")))
    if new_cnt:
        st.success(f"🆕 최근 {NEW_DAYS}일 안에 올라온 새 공시가 {new_cnt}건 있어요.")
    for cat, items in briefing["groups"].items():
        with st.expander(f"{items[0]['icon']} {cat} ({len(items)}건)", expanded=cat != "기타 공시" and len(items) <= 5):
            for d in items[:30]:
                badge = "🆕 " if is_new(d.get("rcept_dt", "")) else ""
                st.markdown(f"- {badge}{d['date']} · [{d['report_nm'].strip()}]({d['url']}) · 제출: {d.get('flr_nm', '')}")
            if len(items) > 30:
                st.caption(f"외 {len(items) - 30}건은 DART에서 확인해 주세요.")

show_disclaimer()
