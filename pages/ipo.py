"""
IPO 일정
1) DART: 최근 증권신고서(지분증권) 제출 기업 (실제 API)
2) 상장 예비심사 청구·상장 준비 기업 (data/stocks.csv, 언론 보도 기준)
"""
import pandas as pd
import streamlit as st

import dart
from utils import show_source, fetch_offerings, get_secret, load_csv, show_disclaimer

st.title("📅 IPO 일정")
st.caption("상장 예비심사 청구 → 승인 → 증권신고서 제출 → 공모주 청약 → 상장 순서로 진행돼요.")

# ----- 0) 비상장 → 상장 사다리 (12/17, 대만 창구·흥구·상구 다층 시장 구조 참고) -----
with st.expander("🪜 비상장 → 상장 사다리 · 기업은 어떤 단계를 거쳐 상장할까?", expanded=False):
    STEPS = [
        ("🌱", "증권형 크라우드펀딩", "초기 스타트업이 여러 사람에게 소액 투자를 받는 단계. 되팔기가 특히 어려워요.", None),
        ("🤝", "장외 거래 플랫폼", "Npay·서울거래 비상장. 기존 주주끼리 증권사 계좌로 사고팔아요.", ("pages/market.py", "📊 시장 현황")),
        ("🏛️", "K-OTC", "금융투자협회가 운영하는 제도권 장외시장. 등록·지정 요건이 있어요.", ("pages/stock_cards.py", "🗂️ 종목 카드")),
        ("📝", "상장 예비심사 → 증권신고서", "거래소 심사를 통과하면 증권신고서를 내고 공모주 청약을 받아요.", None),
        ("🚀", "코넥스 · 코스닥 · 코스피", "증권시장에 상장. 이후엔 증권사 앱에서 일반 주식처럼 거래해요.", None),
    ]
    cols = st.columns(len(STEPS))
    for i, (col, (icon, name, desc, link)) in enumerate(zip(cols, STEPS)):
        with col:
            st.markdown(f"<div style='text-align:center;font-size:26px'>{icon}</div>"
                        f"<div style='text-align:center;font-weight:600'>{i + 1}. {name}</div>", unsafe_allow_html=True)
            st.caption(desc)
            if link:
                st.page_link(link[0], label=link[1])
    st.caption("오른쪽으로 갈수록 공시 의무가 커지고 정보가 많아져요. 이 서비스는 2~4단계의 정보를 모아 보여 줘요. "
               "기업이 반드시 모든 단계를 거치는 건 아니에요.")

# ----- 1) DART 증권신고서 -----
st.subheader("🚀 최근 증권신고서(지분증권) 제출 기업")
st.caption("증권신고서는 공모(청약) 직전에 내는 서류예요. 신규 상장 공모와 상장사 유상증자가 함께 포함돼요.")
api_key = get_secret("DART_API_KEY")
days = st.radio("기간", [30, 60, 90], horizontal=True, format_func=lambda d: f"최근 {d}일")
if not api_key:
    st.warning("DART API 키가 설정되지 않아 조회할 수 없어요.")
else:
    try:
        offerings, src = fetch_offerings(api_key, days)
        show_source(src)
    except dart.DartError as e:
        offerings = []
        st.error(str(e))
    if offerings:
        table = pd.DataFrame([{
            "제출일": dart.fmt_date(d.get("rcept_dt", "")),
            "기업": d.get("corp_name", ""),
            "구분": dart.CORP_CLS.get(d.get("corp_cls", ""), ""),
            "보고서": d.get("report_nm", "").strip(),
            "원문": dart.VIEWER_URL.format(rcept_no=d.get("rcept_no", "")),
        } for d in offerings])
        only_new = st.toggle("비상장(신규 상장 준비) 기업만 보기", value=False)
        if only_new:
            table = table[table["구분"] == dart.CORP_CLS["E"]]
        st.dataframe(table, hide_index=True, use_container_width=True,
                     column_config={"원문": st.column_config.LinkColumn("원문", display_text="DART ↗")})
        st.caption(f"출처: 금융감독원 전자공시시스템(DART) · {len(table)}건")
    else:
        st.info("이 기간에 제출된 증권신고서(지분증권)가 없어요.")

# ----- 2) 예비심사 청구·상장 준비 기업 -----
st.subheader("📝 상장 예비심사 청구 · 상장 준비 기업")
stocks = load_csv("stocks.csv").fillna("")
pipeline = stocks[stocks["그룹"].isin(["상장 절차 진행", "상장 준비(Pre-IPO)"])]
st.dataframe(
    pipeline[["기업", "섹터", "단계", "최근이슈", "출처URL"]],
    hide_index=True, use_container_width=True,
    column_config={"출처URL": st.column_config.LinkColumn("출처", display_text="기사 ↗")},
)
dates = sorted(d for d in pipeline["확인일"] if d)
st.caption(f"언론 보도 기준(확인일 {dates[0]}~{dates[-1]})이며, 일정은 회사 사정에 따라 바뀔 수 있어요." if dates
           else "언론 보도 기준이며, 일정은 회사 사정에 따라 바뀔 수 있어요.")

# ----- 3) 공모주 청약 캘린더 바로가기 (12/17) -----
# 청약일은 매일 바뀌고, 플랫폼 이용약관상 자동 수집하지 않는 원칙이라 내용을 옮기지 않고 링크만 둠
st.subheader("🗓️ 공모주 청약 캘린더 바로가기")
st.caption("청약 날짜·공모가는 매일 바뀌어서 이 서비스에 옮겨 적지 않고, 거래 플랫폼의 캘린더로 연결해요. (새 창)")
c1, c2, c3 = st.columns(3)
c1.link_button("🔵 서울거래 비상장 · IPO 일정 ↗", "https://www.seoulexchange.kr/stocks/ipo/schedule/", use_container_width=True)
c2.link_button("🟢 Npay 비상장 · 공모주 IPO 캘린더 ↗", "https://ustock.naver.com", use_container_width=True)
c3.link_button("📰 38커뮤니케이션 · 공모주 청약일정 ↗", "https://www.38.co.kr/html/fund/?o=k", use_container_width=True)
st.caption("Npay 비상장은 첫 화면 위쪽 '공모주 IPO 캘린더' 메뉴에서 볼 수 있어요. "
           "공식 청약 공고는 각 기업의 증권신고서(위 표의 DART 링크)가 기준이에요.")

show_disclaimer()
